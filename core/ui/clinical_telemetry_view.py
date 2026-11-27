"""
Renderizador del Panel de Telemetría Clínica ('core.ui.clinical_telemetry_view').

Diseñado bajo principios de exergaming clínico (SRRR / COSMIN / Pirovano et al., 2016):
  - Zona 1: Visor Topográfico 2D en Tiempo Real (Cuadrículas o Capas Continuas 160x120)
            y controles rápidos de intervención terapéutica.
  - Zona 2: Matriz de 4 Tarjetas KPI orientadas a dominios neuromotores:
            1. Iniciación y Ritmo Motor (Latencia RT, Tiempo Motor MT, Sostenimiento).
            2. Graduación Propioceptiva de Fuerza (Sesgo CE Under/Overshoot, Contención).
            3. Simetría Hemisférica y Praxis Bimanual (Balance Izq/Der, Línea Media).
            4. Desempeño Visomotor Fitts y Dosimetría (Throughput TP, Tendencia Fatiga).
            * Nota de alcance: muestra las estadísticas básicas existentes y presenta la
              estructura visual orientada a los nuevos biomarcadores sin implementar aún
              su cálculo backend real ('Pendiente captura v2').
  - Zona 3: Registro cronológico clínico por ronda y exportación CSV/JSON.

Soporta renderizado tanto integrado dentro del Menú Principal como desacoplado en una
ventana Pop-up independiente ('is_popup=True').
"""
from __future__ import annotations
from typing import Any
import pygame


class ClinicalTelemetryRenderer:
    """Renderiza el Panel de Telemetría Clínica en vista acoplada o ventana Pop-up."""

    BG_DARK = (13, 18, 26)
    CARD_BG = (21, 28, 40)
    CARD_ALT = (26, 35, 50)
    BORDER = (52, 70, 96)
    ACCENT_CYAN = (0, 200, 240)
    ACCENT_EMERALD = (40, 205, 130)
    ACCENT_AMBER = (245, 185, 65)
    ACCENT_CORAL = (245, 85, 95)
    TEXT_MAIN = (238, 244, 252)
    TEXT_SUB = (158, 176, 202)
    TEXT_MUTED = (112, 130, 156)

    def render(
        self,
        surface: pygame.Surface,
        game: Any,
        hitboxes: list[tuple[pygame.Rect, str, object]],
        get_font: Any,
        is_emulator: bool = False,
        is_popup: bool = False,
        y_start: int = 12,
        tcp_connected: bool | None = None,
    ) -> pygame.Rect | None:
        """
        Dibuja el panel completo sobre 'surface' y registra botones interactivos en 'hitboxes'.

        Returns:
            pygame.Rect | None: Rectángulo interactivo del lienzo topográfico para emulación con ratón.
        """
        w, h = surface.get_size()
        pad = 14
        y_cursor = y_start

        f_hdr = get_font("DejaVu Sans", 14, True)
        f_sec = get_font("DejaVu Sans", 12, True)
        f_body = get_font("DejaVu Sans", 11, False)
        f_small = get_font("DejaVu Sans", 10, False)
        f_mono = get_font("DejaVu Sans Mono", 11, True)
        f_kpi = get_font("DejaVu Sans Mono", 14, True)

        if is_popup:
            surface.fill(self.BG_DARK)

        # ------------------------------------------------------------------
        # CABECERA DEL PANEL DE TELEMETRÍA + BOTÓN POP-UP / ACOPLAR
        # ------------------------------------------------------------------
        hdr_rect = pygame.Rect(pad, y_cursor, w - pad * 2, 36)
        pygame.draw.rect(surface, self.CARD_BG, hdr_rect, border_radius=8)
        pygame.draw.rect(surface, self.BORDER, hdr_rect, 1, border_radius=8)

        title_txt = "PANEL DE TELEMETRÍA CLÍNICA" + ("  [VENTANA POP-UP]" if is_popup else "")
        t_surf = f_hdr.render(title_txt, True, self.ACCENT_CYAN)
        surface.blit(t_surf, (hdr_rect.x + 12, hdr_rect.centery - t_surf.get_height() // 2))

        # Botón derecho: Abrir en Pop-up / Acoplar al Menú
        pop_lbl = "↙ Acoplar al Menú" if is_popup else "↗ Abrir en Pop-up"
        pop_col = (52, 92, 138) if not is_popup else (38, 118, 96)
        pop_s = f_sec.render(pop_lbl, True, (255, 255, 255))
        pop_w = pop_s.get_width() + 20
        pop_rect = pygame.Rect(hdr_rect.right - pop_w - 8, hdr_rect.y + 5, pop_w, hdr_rect.height - 10)
        pygame.draw.rect(surface, pop_col, pop_rect, border_radius=6)
        pygame.draw.rect(surface, (140, 215, 255), pop_rect, 1, border_radius=6)
        surface.blit(pop_s, (pop_rect.centerx - pop_s.get_width() // 2, pop_rect.centery - pop_s.get_height() // 2))
        hitboxes.append((pop_rect, "TOGGLE_TELEMETRY_POPUP", None))

        # Insignia de estado del enlace HAL / Paciente
        patient_id = getattr(game.metrics, "patient_id", "PACIENTE_01")
        if is_emulator:
            link_txt = f"Paciente: {patient_id}  |  Entrada: Emulador Ratón"
            link_col = (185, 205, 255)
        elif tcp_connected:
            link_txt = f"Paciente: {patient_id}  |  HAL TCP :7000 ● Activo"
            link_col = self.ACCENT_EMERALD
        else:
            link_txt = f"Paciente: {patient_id}  |  HAL TCP :7000 ◌ Esperando motor C++"
            link_col = self.ACCENT_AMBER

        l_surf = f_body.render(link_txt, True, link_col)
        max_lx = pop_rect.left - l_surf.get_width() - 14
        if max_lx > hdr_rect.x + t_surf.get_width() + 20:
            surface.blit(l_surf, (max_lx, hdr_rect.centery - l_surf.get_height() // 2))

        y_cursor += 44

        # ------------------------------------------------------------------
        # ZONA 1: VISOR TOPOGRÁFICO 2D EN VIVO + CONTROLES RÁPIDOS DE RONDA
        # ------------------------------------------------------------------
        render_mode = getattr(game, "render_mode", "GRID")
        if render_mode == "LAYERS":
            arch = getattr(game, "active_layer_archetype", None) or "CAPAS"
            z1_lbl = f"1. SENSOR TOPOGRÁFICO CONTINUO 160x120 ({arch})"
        else:
            z1_lbl = f"1. SENSOR TOPOGRÁFICO POR CUADRANTES ({game.cols}x{game.rows})"

        surface.blit(f_sec.render(z1_lbl, True, self.TEXT_MAIN), (pad, y_cursor + 2))

        # Píldoras rápidas de modo y nivelación
        quick_btns = [
            ("Figura [F]", "TRIGGER_SPECIAL", "BOSS_SHAPE", (132, 52, 148)),
            ("Camino [C]", "TRIGGER_SPECIAL", "WINDING_PATH", (18, 118, 162)),
            ("Grilla [N]", "TRIGGER_SPECIAL", "NONE", (48, 66, 92)),
            ("Aplanar [R]", "RESET_SAND", None, (38, 118, 82)),
        ]
        bx = w - pad
        for b_txt, b_act, b_pay, b_col in reversed(quick_btns):
            bs = f_small.render(b_txt, True, (255, 255, 255))
            bw = bs.get_width() + 14
            bx -= bw
            br = pygame.Rect(bx, y_cursor - 1, bw, 21)
            pygame.draw.rect(surface, b_col, br, border_radius=5)
            pygame.draw.rect(surface, (165, 215, 245), br, 1, border_radius=5)
            surface.blit(bs, (br.centerx - bs.get_width() // 2, br.centery - bs.get_height() // 2))
            hitboxes.append((br, b_act, b_pay))
            bx -= 5

        y_cursor += 24
        avail_h = max(320, h - y_cursor - 28)
        topo_h = max(145, min(250, int(avail_h * 0.38)))
        topo_rect = pygame.Rect(pad, y_cursor, w - pad * 2, topo_h)

        canvas_rect: pygame.Rect | None = topo_rect
        cfg = game.config_mgr.config
        if render_mode == "LAYERS" and hasattr(game, "render_layered_telemetry_box"):
            timer_ratio = max(0.0, min(1.0, game.time_left / max(0.1, game.time_limit)))
            game.render_layered_telemetry_box(
                surface=surface,
                grid_box=topo_rect,
                timer_ratio=timer_ratio,
                is_emulator=is_emulator,
                font_sec=f_sec,
                font_body=f_body,
                font_mono=f_mono,
                flat_tolerance_mm=cfg.FLAT_TOLERANCE_MM,
                time_left_sec=game.time_left,
                time_limit_sec=game.time_limit,
            )
            canvas_rect = getattr(game, "telemetry_layer_canvas_rect", topo_rect)
        else:
            self._render_grid_topography(surface, game, topo_rect, f_sec, f_body, f_mono)
            canvas_rect = topo_rect

        y_cursor += topo_h + 10

        # ------------------------------------------------------------------
        # ZONA 2: MATRIZ DE 4 TARJETAS KPI BIOMÉDICAS (ORIENTACIÓN CLÍNICA)
        # ------------------------------------------------------------------
        z2_hdr = f_sec.render("2. DOMINIOS CLÍNICOS DE DESEMPEÑO NEUROMOTOR", True, self.TEXT_MAIN)
        surface.blit(z2_hdr, (pad, y_cursor))
        note_s = f_small.render("Vista orientada a protocolo clínico (biomarcadores v2 en previsualización)", True, self.TEXT_MUTED)
        if w - pad - note_s.get_width() > pad + z2_hdr.get_width() + 12:
            surface.blit(note_s, (w - pad - note_s.get_width(), y_cursor + 2))
        y_cursor += 20

        kpi_grid_h = max(132, min(168, int(avail_h * 0.31)))
        gap = 8
        card_w = (w - pad * 2 - gap) // 2
        card_h = (kpi_grid_h - gap) // 2

        rounds = game.metrics.session.rounds
        won_rounds = [r for r in rounds if r.success]
        distinct_total = len({r.round_number for r in rounds})
        distinct_won = game.metrics.session.rounds_completed
        avg_time = (sum(r.time_taken_sec for r in won_rounds) / len(won_rounds)) if won_rounds else 0.0

        bilat_won = [r for r in won_rounds if getattr(r, "is_bilateral_cell", True)]
        left_times = [r.time_taken_sec for r in bilat_won if (r.target_quadrant % max(1, game.cols)) < (game.cols / 2.0)]
        right_times = [r.time_taken_sec for r in bilat_won if (r.target_quadrant % max(1, game.cols)) >= (game.cols / 2.0)]

        # Tarjeta 1: Iniciación y Ritmo Motor
        c1 = pygame.Rect(pad, y_cursor, card_w, card_h)
        self._draw_kpi_card_base(surface, c1, "INICIACIÓN Y RITMO MOTOR", self.ACCENT_CYAN, f_small)
        mt_str = f"T. Medio Activo: {avg_time:.2f} s" if won_rounds else "T. Medio Activo: — s"
        hold_req = max(0.1, float(cfg.HOLD_TIME_SEC))
        hold_str = f"Sostén Meta: {game.hold_elapsed:.1f}/{hold_req:.1f}s"
        surface.blit(f_kpi.render(mt_str, True, self.TEXT_MAIN), (c1.x + 10, c1.y + 22))
        surface.blit(f_small.render(hold_str, True, self.ACCENT_EMERALD if game.hold_elapsed > 0 else self.TEXT_SUB), (c1.right - 132, c1.y + 25))
        self._draw_pending_metric_row(surface, c1.x + 10, c1.bottom - 20, c1.width - 20, "Latencia RT · Rupturas Sostén", "Pendiente v2", f_small)

        # Tarjeta 2: Graduación Propioceptiva de Fuerza
        c2 = pygame.Rect(pad + card_w + gap, y_cursor, card_w, card_h)
        self._draw_kpi_card_base(surface, c2, "GRADUACIÓN DE FUERZA (CE · VE)", self.ACCENT_AMBER, f_small)
        # Barra divergente visual centrada [- Undershoot | 0 mm | + Overshoot]
        gauge_r = pygame.Rect(c2.x + 10, c2.y + 25, c2.width - 20, 12)
        pygame.draw.rect(surface, (14, 19, 28), gauge_r, border_radius=5)
        pygame.draw.rect(surface, (62, 80, 108), gauge_r, 1, border_radius=5)
        pygame.draw.line(surface, self.ACCENT_AMBER, (gauge_r.centerx, gauge_r.y - 2), (gauge_r.centerx, gauge_r.bottom + 2), 2)
        u_lbl = f_small.render("Hipometría (-)", True, self.TEXT_MUTED)
        o_lbl = f_small.render("Hipermetría (+)", True, self.TEXT_MUTED)
        surface.blit(u_lbl, (gauge_r.x + 4, gauge_r.bottom + 2))
        surface.blit(o_lbl, (gauge_r.right - o_lbl.get_width() - 4, gauge_r.bottom + 2))
        self._draw_pending_metric_row(surface, c2.x + 10, c2.bottom - 18, c2.width - 20, "Sesgo CE (mm) · Contención CCR/EBI", "Pendiente v2", f_small)

        # Tarjeta 3: Simetría Hemisférica y Praxis Bimanual
        c3 = pygame.Rect(pad, y_cursor + card_h + gap, card_w, card_h)
        self._draw_kpi_card_base(surface, c3, "SIMETRÍA Y PRAXIS BIMANUAL", self.ACCENT_EMERALD, f_small)
        if left_times and right_times:
            l_avg = sum(left_times) / len(left_times)
            r_avg = sum(right_times) / len(right_times)
            sym_str = f"Izq: {l_avg:.1f}s  |  Der: {r_avg:.1f}s"
            ratio_l = max(0.15, min(0.85, r_avg / max(0.05, l_avg + r_avg)))
        else:
            sym_str = "Hemicampo Izq / Der: esperando muestras"
            ratio_l = 0.5
        surface.blit(f_body.render(sym_str, True, self.TEXT_MAIN), (c3.x + 10, c3.y + 21))
        bar_r = pygame.Rect(c3.x + 10, c3.y + 39, c3.width - 20, 7)
        pygame.draw.rect(surface, (36, 96, 155), bar_r, border_radius=3)
        lw = int(bar_r.width * ratio_l)
        pygame.draw.rect(surface, (40, 185, 130), pygame.Rect(bar_r.x, bar_r.y, lw, bar_r.height), border_radius=3)
        self._draw_pending_metric_row(surface, c3.x + 10, c3.bottom - 18, c3.width - 20, "Ángulo Simetría BSI · Cruce Línea Media", "Pendiente v2", f_small)

        # Tarjeta 4: Desempeño Fitts y Dosimetría Intrasesión
        c4 = pygame.Rect(pad + card_w + gap, y_cursor + card_h + gap, card_w, card_h)
        self._draw_kpi_card_base(surface, c4, "DESEMPEÑO FITTS Y DOSIMETRÍA", (185, 125, 255), f_small)
        score_str = f"Rondas: {distinct_won}/{distinct_total}  ·  {game.score} pts"
        surface.blit(f_kpi.render(score_str, True, self.TEXT_MAIN), (c4.x + 10, c4.y + 22))
        self._draw_pending_metric_row(surface, c4.x + 10, c4.bottom - 20, c4.width - 20, "Throughput TP (bits/s) · Fatiga FR", "Pendiente v2", f_small)

        y_cursor += kpi_grid_h + 10

        # ------------------------------------------------------------------
        # ZONA 3: REGISTRO CRONOLÓGICO CLÍNICO + BOTÓN EXPORTAR CSV/JSON
        # ------------------------------------------------------------------
        surface.blit(f_sec.render("3. HISTORIAL CRONOLÓGICO DE RONDAS", True, self.TEXT_MAIN), (pad, y_cursor + 2))
        exp_s = f_small.render("Exportar CSV/JSON [G]", True, (255, 255, 255))
        exp_r = pygame.Rect(w - pad - exp_s.get_width() - 16, y_cursor - 1, exp_s.get_width() + 16, 21)
        pygame.draw.rect(surface, (32, 108, 138), exp_r, border_radius=5)
        pygame.draw.rect(surface, (130, 215, 245), exp_r, 1, border_radius=5)
        surface.blit(exp_s, (exp_r.centerx - exp_s.get_width() // 2, exp_r.centery - exp_s.get_height() // 2))
        hitboxes.append((exp_r, "EXPORT_METRICS", None))

        y_cursor += 23
        table_h = max(72, h - y_cursor - 12)
        table_rect = pygame.Rect(pad, y_cursor, w - pad * 2, table_h)
        pygame.draw.rect(surface, self.CARD_BG, table_rect, border_radius=8)
        pygame.draw.rect(surface, self.BORDER, table_rect, 1, border_radius=8)

        hdr_cols = "RONDA    ZONA / CAPA    GESTO       META        COTA FINAL    TIEMPO     ESTADO"
        surface.blit(f_mono.render(hdr_cols, True, self.TEXT_SUB), (table_rect.x + 10, table_rect.y + 6))
        pygame.draw.line(
            surface,
            (45, 58, 80),
            (table_rect.x + 8, table_rect.y + 23),
            (table_rect.right - 8, table_rect.y + 23),
            1,
        )

        max_rows = max(1, (table_h - 30) // 19)
        recent = rounds[-max_rows:]
        if not recent:
            empty_s = f_body.render(
                "Aún no hay rondas registradas en esta sesión. Inicie una partida desde el Menú de Juego.",
                True,
                self.TEXT_MUTED,
            )
            surface.blit(empty_s, (table_rect.x + 12, table_rect.y + 30))
        else:
            ry = table_rect.y + 27
            for idx_row, rm in enumerate(reversed(recent)):
                if idx_row % 2 == 1:
                    row_bg = pygame.Rect(table_rect.x + 4, ry - 1, table_rect.width - 8, 18)
                    pygame.draw.rect(surface, self.CARD_ALT, row_bg, border_radius=4)
                gesto = "PONER (+)" if rm.target_action == "ELEVATE" else "SACAR (-)"
                zone_lbl = f"Z{rm.target_quadrant + 1:<2d}" if getattr(rm, "is_bilateral_cell", True) else f"Capa {rm.target_quadrant + 1}"
                st_txt = "SUPERADA" if rm.success else "AGOTADO"
                st_col = self.ACCENT_EMERALD if rm.success else self.ACCENT_CORAL
                line_txt = (
                    f"#{rm.round_number:<7d} {zone_lbl:<14s} {gesto:<11s} "
                    f"{rm.target_threshold_mm:+6.1f} mm   {rm.final_height_mm:+7.1f} mm    "
                    f"{rm.time_taken_sec:5.2f} s    "
                )
                ls = f_mono.render(line_txt, True, self.TEXT_MAIN)
                surface.blit(ls, (table_rect.x + 10, ry))
                surface.blit(f_mono.render(st_txt, True, st_col), (table_rect.x + 10 + ls.get_width(), ry))
                ry += 19

        return canvas_rect

    def _render_grid_topography(
        self,
        surface: pygame.Surface,
        game: Any,
        grid_box: pygame.Rect,
        f_sec: Any,
        f_body: Any,
        f_mono: Any,
    ) -> None:
        """Renderiza la matriz topográfica discreta (Modo 1) dentro del contenedor 'grid_box'."""
        pygame.draw.rect(surface, self.CARD_BG, grid_box, border_radius=8)
        pygame.draw.rect(surface, self.BORDER, grid_box, 1, border_radius=8)

        heights = game.provider.get_heights()
        cols = max(1, int(game.cols))
        rows = max(1, int(game.rows))
        cw = grid_box.width // cols
        ch = grid_box.height // rows
        cfg = game.config_mgr.config

        for r in range(rows):
            for c in range(cols):
                idx = r * cols + c
                cell_r = pygame.Rect(grid_box.x + c * cw + 4, grid_box.y + r * ch + 4, cw - 8, ch - 8)
                curr_h = heights[idx] if idx < len(heights) else 0.0
                is_target = (game.state in (game.STATE_ROUND_ACTIVE, game.STATE_ROUND_WON)) and (idx in game.active_targets)

                act, th_mm = game.active_targets.get(idx, (game.target_action, game.target_threshold))
                bg_c = (34, 46, 66) if is_target else (25, 33, 46)
                border_c = (
                    game.palette["target_elevate"]
                    if (is_target and act == "ELEVATE")
                    else (game.palette["target_dig"] if is_target else (58, 74, 98))
                )
                pygame.draw.rect(surface, bg_c, cell_r, border_radius=6)
                pygame.draw.rect(surface, border_c, cell_r, 2 if is_target else 1, border_radius=6)

                if cell_r.height >= 44 and cell_r.width >= 85:
                    q_lbl = f"Q{idx + 1}" + (" · META" if is_target else "")
                    surface.blit(f_sec.render(q_lbl, True, self.TEXT_MAIN if is_target else self.TEXT_SUB), (cell_r.x + 7, cell_r.y + 4))
                    mm_col = (
                        self.ACCENT_CORAL
                        if curr_h < -cfg.FLAT_TOLERANCE_MM
                        else (self.ACCENT_EMERALD if curr_h > cfg.FLAT_TOLERANCE_MM else (185, 220, 250))
                    )
                    surface.blit(f_mono.render(f"{curr_h:+.1f} mm", True, mm_col), (cell_r.x + 7, cell_r.y + 21))

                    if is_target and cell_r.height >= 58:
                        prog = game._get_target_progress(curr_h, th_mm)
                        bar_r = pygame.Rect(cell_r.x + 7, cell_r.bottom - 10, cell_r.width - 14, 6)
                        pygame.draw.rect(surface, (14, 18, 26), bar_r, border_radius=3)
                        pygame.draw.rect(
                            surface,
                            border_c,
                            pygame.Rect(bar_r.x, bar_r.y, int(bar_r.width * prog), bar_r.height),
                            border_radius=3,
                        )
                else:
                    surface.blit(f_mono.render(f"{curr_h:+.0f}", True, self.TEXT_MAIN), (cell_r.x + 4, cell_r.y + 4))

    def _draw_kpi_card_base(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        title: str,
        accent: tuple[int, int, int],
        f_small: Any,
    ) -> None:
        pygame.draw.rect(surface, self.CARD_BG, rect, border_radius=8)
        pygame.draw.rect(surface, self.BORDER, rect, 1, border_radius=8)
        strip = pygame.Rect(rect.x, rect.y, 4, rect.height)
        pygame.draw.rect(surface, accent, strip, border_radius=2)
        surface.blit(f_small.render(title, True, accent), (rect.x + 10, rect.y + 6))

    def _draw_pending_metric_row(
        self,
        surface: pygame.Surface,
        x: int,
        y: int,
        width: int,
        label: str,
        badge: str,
        f_small: Any,
    ) -> None:
        lbl_s = f_small.render(label, True, self.TEXT_MUTED)
        surface.blit(lbl_s, (x, y))
        bdg_s = f_small.render(badge, True, (180, 200, 228))
        bw = bdg_s.get_width() + 10
        br = pygame.Rect(x + width - bw, y - 1, bw, 15)
        pygame.draw.rect(surface, (34, 45, 64), br, border_radius=4)
        surface.blit(bdg_s, (br.centerx - bdg_s.get_width() // 2, br.centery - bdg_s.get_height() // 2))
