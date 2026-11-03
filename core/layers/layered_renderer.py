"""
Segundo Modo de Renderizado del Motor en Python ('LayeredRendererMixin').

Proporciona la infraestructura base de renderizado por Capas, Máscaras y Lectura Rasterizada
('RENDER_MODE_LAYERS'), diseñada como clase Mixin para heredarse directamente junto a cualquier
videojuego del catálogo sin alterar el modo clásico de cuadrículas discretas ('RENDER_MODE_GRID').
"""
from __future__ import annotations
import pygame
from .raster_layer import ContinuousSandMap, RasterMaskLayer, LayerEvaluationResult


class LayeredRendererMixin:
    """
    Clase Mixin que implementa el Modo de Renderizado y Evaluación por Capas ('RENDER_MODE_LAYERS').

    Responsabilidades:
      1. Administrar el mapa continuo de arena ('ContinuousSandMap') y las capas rasterizadas
         activas ('RasterMaskLayer').
      2. Evaluar el cumplimiento terapéutico capa por capa sin partición en cuadrículas.
      3. Renderizar la vista de Proyección con relieve topográfico continuo, cursor de pincel
         y etiquetas de estado en tiempo real.
      4. Renderizar la consola de telemetría por capas (lienzo del sensor continuo y tarjetas
         analíticas con progreso cuantitativo).
    """

    RENDER_MODE_GRID = "GRID"
    RENDER_MODE_LAYERS = "LAYERS"

    def init_layered_engine(self, map_w: int = 160, map_h: int = 120) -> None:
        """
        Inicializa las estructuras internas requeridas para el modo por capas.

        Args:
            map_w (int): Resolución horizontal del mapa continuo de arena.
            map_h (int): Resolución vertical del mapa continuo de arena.
        """
        self.render_mode: str = self.RENDER_MODE_GRID
        self.sand_map: ContinuousSandMap = ContinuousSandMap(width=map_w, height=map_h)
        self.active_layers: list[RasterMaskLayer] = []
        self.active_composite_shape: object | None = None
        self.active_layer_archetype: str | None = None
        self.active_layer_phase: str | None = None
        self.active_overlap_margin_px: float = 0.0
        self.active_sand_tolerance_pct: float = 0.25
        self.active_sand_tolerance_mm: float = 7.0
        self.brush_cursor: tuple[float, float, float, int] | None = None  # (norm_x, norm_y, norm_r, btn)
        self.telemetry_layer_canvas_rect: pygame.Rect | None = None
        self._cached_layer_eval: tuple[list[LayerEvaluationResult], float, bool] | None = None
        self._cached_telemetry_geometry: dict[str, object] | None = None

    def evaluate_all_layers(self, force: bool = False) -> tuple[list[LayerEvaluationResult], float, bool]:
        """
        Evalúa cuantitativamente todas las capas rasterizadas activas sobre el mapa continuo.
        Aprovecha el caché de evaluación si el mapa de arena no ha cambiado de estado ('_dirty_surface').

        Returns:
            tuple[list[LayerEvaluationResult], float, bool]:
                - Lista de resultados individuales por capa.
                - Progreso global ponderado normalizado en [0.0, 1.0].
                - Booleano indicando si todas las capas cumplieron su umbral terapéutico.
        """
        if not self.active_layers:
            return [], 0.0, False
        if not force and not getattr(self.sand_map, "_dirty_surface", True) and self._cached_layer_eval is not None:
            return self._cached_layer_eval

        results = [layer.evaluate(self.sand_map) for layer in self.active_layers]
        global_prog = sum(r.progress for r in results) / len(results)
        all_reached = all(r.reached for r in results)
        self._cached_layer_eval = (results, global_prog, all_reached)
        return self._cached_layer_eval

    def render_layered_projection(
        self,
        surface: pygame.Surface,
        timer_ratio: float,
        is_prepare_flat: bool = False,
        is_round_won: bool = False,
        is_emulator: bool = True,
        flat_tolerance_mm: float = 7.0,
    ) -> None:
        """
        Renderiza la vista proyectada continua (Modo 2) sobre la arena física o simulada:
          1. Geometría de la figura compuesta o camino continuo.
          2. Capa translúcida del relieve de arena esculpido con el pincel.
          3. Efectos visuales de victoria o nivelación.
          4. Etiquetas flotantes sobre los centroides de cada capa.
          5. Cursor circular interactivo del pincel de arena (en modo emulador).

        Args:
            surface (pygame.Surface): Superficie destino de proyección.
            timer_ratio (float): Proporción de tiempo restante [0.0, 1.0].
            is_prepare_flat (bool): True si el juego está en fase de nivelación previa.
            is_round_won (bool): True si la ronda actual fue completada con éxito.
            is_emulator (bool): True si se ejecuta bajo emulación interactiva por ratón.
            flat_tolerance_mm (float): Margen de tolerancia para el relieve.
        """
        width, height = surface.get_size()

        # 1. Renderizado de las siluetas geométricas continuas
        if self.active_composite_shape is not None and hasattr(self.active_composite_shape, "render"):
            self.active_composite_shape.render(surface, progress_ratio=timer_ratio, draw_hud_bar=True)
        else:
            surface.fill((0, 184, 220))

        # 2. Superposición del relieve translúcido de deformación de arena
        relief_overlay = self.sand_map.render_relief_overlay((width, height), flat_tolerance_mm=flat_tolerance_mm)
        surface.blit(relief_overlay, (0, 0))

        # 3. Superposiciones de estado (victoria o preparación de nivelado)
        if is_round_won:
            win_ov = pygame.Surface((width, height), pygame.SRCALPHA)
            win_ov.fill((255, 235, 95, 85))
            surface.blit(win_ov, (0, 0))

        if is_prepare_flat:
            prep_ov = pygame.Surface((width, height), pygame.SRCALPHA)
            prep_ov.fill((0, 20, 35, 90))
            surface.blit(prep_ov, (0, 0))

        # 4. Indicador gráfico del cursor y radio del pincel en modo emulador
        if is_emulator and self.brush_cursor is not None:
            bx_norm, by_norm, br_norm, b_btn = self.brush_cursor
            if 0.0 <= bx_norm <= 1.0 and 0.0 <= by_norm <= 1.0:
                px = int(bx_norm * width)
                py = int(by_norm * height)
                pr = max(10, int(br_norm * min(width, height)))
                brush_layer = pygame.Surface((width, height), pygame.SRCALPHA)
                if b_btn == 1:
                    fill_c = (255, 65, 65, 80)
                    ring_c = (255, 200, 110, 240)
                elif b_btn == 3:
                    fill_c = (45, 235, 125, 80)
                    ring_c = (150, 255, 195, 240)
                else:
                    fill_c = (255, 255, 255, 30)
                    ring_c = (255, 255, 255, 175)
                pygame.draw.circle(brush_layer, fill_c, (px, py), pr)
                pygame.draw.circle(brush_layer, ring_c, (px, py), pr, 2)
                pygame.draw.circle(brush_layer, ring_c, (px, py), 3)
                surface.blit(brush_layer, (0, 0))

    def render_layered_telemetry_box(
        self,
        surface: pygame.Surface,
        grid_box: pygame.Rect,
        timer_ratio: float,
        is_emulator: bool,
        font_sec: pygame.font.Font,
        font_body: pygame.font.Font,
        font_mono: pygame.font.Font,
        flat_tolerance_mm: float = 7.0,
        time_left_sec: float | None = None,
        time_limit_sec: float | None = None,
    ) -> None:
        """
        Renderiza la sección de telemetría del sensor en Modo Capas (Modo 2) manteniendo
        exactamente el mismo estilo visual y paleta cromática que el juego de grillas convencional:
          - Lienzo completo con fondo clínico oscuro (28, 35, 48) y borde (65, 80, 105).
          - Renderizado exclusivo de la silueta de cada capa con paleta de telemetría relacionada.
          - Cintas flotantes de capa y marca temporal superpuestas directamente encima de la silueta,
            conservando el formato y deslizador de progreso del modo de cuadrículas convencional.
        """
        # Contenedor exterior idéntico a _render_telemetry_section1 del modo grillas
        pygame.draw.rect(surface, (22, 28, 38), grid_box, border_radius=8)

        canvas_rect = pygame.Rect(grid_box.x + 4, grid_box.y + 4, grid_box.width - 8, grid_box.height - 8)
        self.telemetry_layer_canvas_rect = canvas_rect
        cw, ch = canvas_rect.width, canvas_rect.height

        # Lienzo base con el mismo color de celda neutra del juego de grillas (28, 35, 48)
        canvas_surf = pygame.Surface((cw, ch))
        canvas_surf.fill((28, 35, 48))

        # Retícula sutil de referencia clínica de fondo
        for gx in range(cw // 8, cw, max(24, cw // 8)):
            pygame.draw.line(canvas_surf, (33, 41, 56), (gx, 0), (gx, ch), 1)
        for gy in range(ch // 4, ch, max(24, ch // 4)):
            pygame.draw.line(canvas_surf, (33, 41, 56), (0, gy), (cw, gy), 1)

        layer_results, global_prog, _ = self.evaluate_all_layers()

        # 1. Renderizar ÚNICAMENTE la silueta de las capas con paleta de telemetría relacionada
        # Precalcular la geometría estática de contornos y siluetas para no regenerarla 60 veces/seg
        if self._cached_telemetry_geometry is None or self._cached_telemetry_geometry.get("canvas_size") != (cw, ch):
            geom_layers = []
            for idx, layer in enumerate(self.active_layers):
                mw, mh = layer.mask.get_size()
                sx = cw / float(max(1, mw))
                sy = ch / float(max(1, mh))
                outline_pts = layer.mask.outline(every=2)
                scaled_pts = [(int(px * sx), int(py * sy)) for px, py in outline_pts] if len(outline_pts) > 2 else []
                if idx == 0 and len(self.active_layers) > 1 and scaled_pts:
                    anchor = min(scaled_pts, key=lambda p: p[0] + p[1] * 0.35)
                else:
                    cx_u, cy_u = layer.centroid_uv
                    anchor = (int(cx_u * cw), int(cy_u * ch))
                
                # Mascara escalada una sola vez
                base_sil = layer.mask.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
                scaled_mask_surf = pygame.transform.smoothscale(base_sil, (cw, ch))
                geom_layers.append({
                    "scaled_pts": scaled_pts,
                    "anchor": anchor,
                    "scaled_mask_surf": scaled_mask_surf,
                })
            self._cached_telemetry_geometry = {
                "canvas_size": (cw, ch),
                "layers": geom_layers,
            }

        cached_geom = self._cached_telemetry_geometry.get("layers", [])
        layer_anchors: list[tuple[int, int]] = []

        for idx, (layer, res) in enumerate(zip(self.active_layers, layer_results)):
            g_data = cached_geom[idx] if idx < len(cached_geom) else None
            layer_anchors.append(g_data["anchor"] if g_data else (cw // 2, ch // 2))

            if res.reached:
                sil_rgba = (115, 108, 44, 195)
                border_c = (255, 230, 90)
            elif res.action == "ELEVATE":
                r_c = int(68 + 115 * res.progress)
                g_c = int(32 + 12 * res.progress)
                b_c = int(48 + 8 * res.progress)
                sil_rgba = (r_c, g_c, b_c, 190)
                border_c = (255, 30, 39)
            else:
                r_c = int(26 - 8 * res.progress)
                g_c = int(64 + 98 * res.progress)
                b_c = int(54 + 26 * res.progress)
                sil_rgba = (r_c, g_c, b_c, 190)
                border_c = (0, 205, 85)

            if g_data and g_data["scaled_mask_surf"] is not None:
                tinted_sil = g_data["scaled_mask_surf"].copy()
                tinted_sil.fill(sil_rgba, special_flags=pygame.BLEND_RGBA_MULT)
                canvas_surf.blit(tinted_sil, (0, 0))
                if g_data["scaled_pts"]:
                    pygame.draw.lines(canvas_surf, border_c, True, g_data["scaled_pts"], 2)

        # Superposición sutil del relieve de arena esculpida sobre la silueta (acelerado con NumPy y caché dirty)
        relief_mini = self.sand_map.render_relief_overlay((cw, ch), flat_tolerance_mm=flat_tolerance_mm)
        canvas_surf.blit(relief_mini, (0, 0))

        # Cursor circular del pincel en modo emulador
        if is_emulator and self.brush_cursor is not None:
            bx_n, by_n, br_n, b_btn = self.brush_cursor
            if 0.0 <= bx_n <= 1.0 and 0.0 <= by_n <= 1.0:
                px = int(bx_n * cw)
                py = int(by_n * ch)
                pr = max(6, int(br_n * min(cw, ch)))
                ring_col = (255, 110, 110) if b_btn == 1 else ((100, 235, 140) if b_btn == 3 else (180, 220, 250))
                pygame.draw.circle(canvas_surf, ring_col, (px, py), pr, 2)
                pygame.draw.circle(canvas_surf, ring_col, (px, py), 2)

        surface.blit(canvas_surf, canvas_rect.topleft)
        pygame.draw.rect(surface, (65, 80, 105), canvas_rect, 1, border_radius=6)

        # 2. Cinta / Marca Temporal Superior encima del lienzo de la silueta
        t_rib_w = min(285, int(cw * 0.40))
        t_rib_h = 40
        t_rib_rect = pygame.Rect(canvas_rect.right - t_rib_w - 8, canvas_rect.y + 8, t_rib_w, t_rib_h)

        t_bg = pygame.Surface((t_rib_w, t_rib_h), pygame.SRCALPHA)
        pygame.draw.rect(t_bg, (38, 48, 66, 228), t_bg.get_rect(), border_radius=6)
        surface.blit(t_bg, t_rib_rect.topleft)

        t_border_c = (255, 110, 110) if timer_ratio < 0.25 else (0, 195, 235)
        pygame.draw.rect(surface, t_border_c, t_rib_rect, 1, border_radius=6)

        if time_left_sec is not None and time_limit_sec is not None:
            t_lbl = f"Tiempo: {max(0.0, time_left_sec):.1f}s / {time_limit_sec:.0f}s  |  Global: {int(global_prog * 100)}%"
        else:
            t_lbl = f"Marca Temporal: {int(timer_ratio * 100)}%  |  Global: {int(global_prog * 100)}%"
        surface.blit(font_mono.render(t_lbl, True, (180, 220, 250)), (t_rib_rect.x + 8, t_rib_rect.y + 5))

        t_bar = pygame.Rect(t_rib_rect.x + 8, t_rib_rect.bottom - 11, t_rib_rect.width - 16, 6)
        pygame.draw.rect(surface, (15, 20, 28), t_bar, border_radius=3)
        t_fill = pygame.Rect(t_bar.x, t_bar.y, int(t_bar.width * max(0.0, min(1.0, timer_ratio))), t_bar.height)
        pygame.draw.rect(surface, t_border_c, t_fill, border_radius=3)

        # 3. Cintas de Telemetría por Capa encima de la silueta (mismo estilo que las celdas del modo grillas)
        rib_w = min(275, int(cw * 0.38))
        rib_h = 74

        for idx, res in enumerate(layer_results):
            if idx == 0:
                rx = canvas_rect.x + 8
                ry = canvas_rect.y + 8 if len(layer_results) > 1 else (canvas_rect.bottom - rib_h - 8)
            else:
                rx = canvas_rect.right - rib_w - 8
                ry = canvas_rect.bottom - rib_h - 8

            rib_rect = pygame.Rect(rx, ry, rib_w, rib_h)
            border_c = (
                (255, 230, 90)
                if res.reached
                else ((255, 30, 39) if res.action == "ELEVATE" else (0, 205, 85))
            )

            # Línea guía desde la cinta hacia el punto de anclaje sobre la silueta
            if idx < len(layer_anchors):
                ax_local, ay_local = layer_anchors[idx]
                ax_screen = canvas_rect.x + max(10, min(cw - 10, ax_local))
                ay_screen = canvas_rect.y + max(10, min(ch - 10, ay_local))
                pin_start = (
                    rib_rect.right if ax_screen > rib_rect.centerx else rib_rect.left,
                    rib_rect.centery,
                )
                pygame.draw.line(surface, border_c, pin_start, (ax_screen, ay_screen), 1)
                pygame.draw.circle(surface, border_c, (ax_screen, ay_screen), 4)
                pygame.draw.circle(surface, (255, 255, 255), (ax_screen, ay_screen), 2)

            # Fondo translúcido (38, 48, 66) y borde idénticos a las celdas objetivo del modo grillas
            rib_bg = pygame.Surface((rib_w, rib_h), pygame.SRCALPHA)
            pygame.draw.rect(rib_bg, (38, 48, 66, 232), rib_bg.get_rect(), border_radius=6)
            surface.blit(rib_bg, rib_rect.topleft)
            pygame.draw.rect(surface, border_c, rib_rect, 2, border_radius=6)

            # Línea 1: Nombre de la capa + estado [OBJETIVO] / [LOGRADO]
            status_tag = "[LOGRADO]" if res.reached else "[OBJETIVO]"
            q_lbl = f"{res.name} {status_tag}"
            surface.blit(font_sec.render(q_lbl, True, (255, 255, 255)), (rib_rect.x + 8, rib_rect.y + 4))

            # Línea 2: Altura promedio en mm con la misma codificación cromática del modo grillas
            curr_h = res.mean_height_mm
            mm_str = f"Altura: {curr_h:+.1f} mm  (Cob: {int(res.coverage_ratio * 100)}%)"
            mm_col = (
                (255, 110, 110)
                if curr_h < -flat_tolerance_mm
                else ((100, 235, 140) if curr_h > flat_tolerance_mm else (180, 220, 250))
            )
            surface.blit(font_mono.render(mm_str, True, mm_col), (rib_rect.x + 8, rib_rect.y + 22))

            # Línea 3: Acción requerida, umbral y porcentaje (mismo color (255, 220, 110) del modo grillas)
            act_word = "PONER (Rojo)" if res.action == "ELEVATE" else "SACAR (Verde)"
            meta_str = f"{act_word} -> {res.threshold_mm:+.0f} mm ({int(res.progress * 100)}%)"
            surface.blit(font_body.render(meta_str, True, (255, 220, 110)), (rib_rect.x + 8, rib_rect.y + 40))

            # Línea 4: Deslizador de progreso idéntico al modo grillas
            bar_r = pygame.Rect(rib_rect.x + 8, rib_rect.bottom - 11, rib_rect.width - 16, 7)
            pygame.draw.rect(surface, (15, 20, 28), bar_r, border_radius=4)
            fill_r = pygame.Rect(bar_r.x, bar_r.y, int(bar_r.width * res.progress), bar_r.height)
            pygame.draw.rect(surface, border_c, fill_r, border_radius=4)
