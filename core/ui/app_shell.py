"""
Menú de Inicio Real, Navegación Unificada y Gestión de Ajustes / Semilla ('core.ui.app_shell').

Unifica toda la experiencia del usuario en un único caparazón de interfaz:
  1. Menú de Inicio Real ('MENU'): arranque de partida sin popups previos, selección de
     modalidad terapéutica, edición de ID de paciente, conmutación Hardware Kinect TCP vs.
     Emulador de Ratón y control de ventana de proyección en Monitor 2.
  2. Panel de Telemetría Clínica ('TELEMETRY'): visualizable integrado dentro del menú o
     desacoplado en una ventana Pop-up independiente ('pygame.Window').
  3. Ajustes ('SETTINGS'): dificultad rápida, parámetros físicos avanzados, perfiles '.env'
     y configuración manual de Semilla Generativa con Modal de Confirmación de Reinicio
     cuando ya existe una partida en curso.
"""
from __future__ import annotations
import time
from typing import Any, Callable
import pygame

from core.procedural_seed import GenerativeSeed
from .clinical_telemetry_view import ClinicalTelemetryRenderer


class SandboxAppShell:
    """Controlador de interfaz gráfica unificada para SandBox Games."""

    VIEW_MENU = "MENU"
    VIEW_TELEMETRY = "TELEMETRY"
    VIEW_SETTINGS = "SETTINGS"

    SETTINGS_EASY = "EASY"
    SETTINGS_ADVANCED = "ADVANCED"
    SETTINGS_SEED = "SEED_SYSTEM"

    BG_ROOT = (11, 16, 24)
    BG_TOPBAR = (16, 23, 35)
    CARD_BG = (20, 28, 41)
    CARD_ELEV = (26, 36, 52)
    BORDER = (50, 68, 94)
    ACCENT_CYAN = (0, 200, 242)
    ACCENT_BLUE = (36, 128, 215)
    ACCENT_EMERALD = (34, 195, 122)
    ACCENT_AMBER = (245, 180, 58)
    ACCENT_CORAL = (238, 76, 88)
    TEXT_MAIN = (240, 245, 252)
    TEXT_SUB = (162, 180, 206)
    TEXT_MUTED = (112, 130, 156)

    def __init__(self, game: Any, get_font: Callable[[str, int, bool], pygame.font.Font]):
        self.game = game
        self.get_font = get_font
        self.telemetry_renderer = ClinicalTelemetryRenderer()

        self.active_view: str = self.VIEW_MENU
        self.settings_subtab: str = self.SETTINGS_EASY

        self.main_hitboxes: list[tuple[pygame.Rect, str, object]] = []
        self.popup_hitboxes: list[tuple[pygame.Rect, str, object]] = []
        self.popup_telemetry_map_rect: pygame.Rect | None = None

        # Edición interactiva de texto (Paciente / Semilla)
        self.editing_patient: bool = False
        self.patient_buffer: str = getattr(game.metrics, "patient_id", "PACIENTE_01")

        self.editing_seed: bool = False
        self.seed_buffer: str = getattr(game, "seed", GenerativeSeed()).seed_str if getattr(game, "is_custom_seed", False) else ""

        # Modal de confirmación de cambio de semilla cuando ya hay una partida iniciada:
        # Tupla (candidate_seed_str_or_None, is_custom_bool) o None si está cerrado.
        self.pending_seed_modal: tuple[str | None, bool] | None = None

        # Estado y callbacks inyectados por el Runner (Pop-up Telemetría, Monitor 2, Fuente Entrada)
        self.telemetry_popup_open: bool = False
        self.local_proj_window_open: bool = True
        self.input_mode_name: str = "EMULATOR"  # 'TCP' | 'OSC' | 'EMULATOR'
        self.tcp_connected: bool = False
        self.tcp_stats: dict[str, int] = {}

        self.on_toggle_telemetry_popup: Callable[[], None] | None = None
        self.on_toggle_proj_window: Callable[[], None] | None = None
        self.on_switch_input_mode: Callable[[str], None] | None = None

    def blocks_escape(self) -> bool:
        """Indica si algún modal o cuadro de edición consume la tecla ESC."""
        return (
            self.pending_seed_modal is not None
            or self.editing_seed
            or self.editing_patient
            or self.game.saving_new_env
            or self.game.editing_field is not None
        )

    # =========================================================================
    # GESTIÓN DE SEMILLA PERSONALIZADA Y MODAL DE CONFIRMACIÓN DE REINICIO
    # =========================================================================
    def request_seed_change(self, raw_seed: str | None, is_custom: bool = True) -> None:
        """
        Solicita aplicar una nueva semilla generativa:
          - Si NO hay partida iniciada ('STATE_WELCOME' y ronda 0), la aplica directamente.
          - Si YA hay una partida iniciada, abre el Modal de Confirmación antes de reiniciar.
        """
        cleaned = (raw_seed or "").strip()
        target_seed: str | None = cleaned if (is_custom and cleaned) else None
        effective_custom = bool(target_seed is not None)

        if self.game.is_match_started:
            self.pending_seed_modal = (target_seed, effective_custom)
        else:
            applied = self.game.set_session_seed(
                target_seed,
                restart_match=False,
                is_custom=effective_custom,
            )
            self.seed_buffer = applied.seed_str if effective_custom else ""
            if not effective_custom:
                self.game.show_toast("Modo de semilla aleatoria automática activado")

    def confirm_pending_seed_change(self) -> None:
        """Confirma el modal y reinicia la partida desde la Ronda 1 con la nueva semilla."""
        if self.pending_seed_modal is None:
            return
        target_seed, effective_custom = self.pending_seed_modal
        self.pending_seed_modal = None
        applied = self.game.set_session_seed(
            target_seed,
            restart_match=True,
            is_custom=effective_custom,
        )
        self.seed_buffer = applied.seed_str if effective_custom else ""

    def cancel_pending_seed_change(self) -> None:
        """Cancela el cambio de semilla manteniendo intacta la partida actual."""
        self.pending_seed_modal = None
        self.game.show_toast("Cambio de semilla cancelado — la partida continúa")

    # =========================================================================
    # RENDERIZADO DE LA VENTANA PRINCIPAL UNIFICADA
    # =========================================================================
    def render_main(self, surface: pygame.Surface, is_emulator: bool = False) -> None:
        w, h = surface.get_size()
        self.main_hitboxes.clear()
        surface.fill(self.BG_ROOT)

        y_body = self._render_top_navbar(surface, w, is_emulator)

        if self.active_view == self.VIEW_MENU:
            self.game.telemetry_map_rect = None
            self._render_start_menu_view(surface, w, h, y_body, is_emulator)
        elif self.active_view == self.VIEW_TELEMETRY:
            if self.telemetry_popup_open:
                self.game.telemetry_map_rect = None
                self._render_telemetry_popped_out_placeholder(surface, w, h, y_body)
            else:
                self.game.telemetry_map_rect = self.telemetry_renderer.render(
                    surface=surface,
                    game=self.game,
                    hitboxes=self.main_hitboxes,
                    get_font=self.get_font,
                    is_emulator=is_emulator,
                    is_popup=False,
                    y_start=y_body + 6,
                    tcp_connected=self.tcp_connected,
                )
        else:
            self.game.telemetry_map_rect = None
            self._render_settings_view(surface, w, h, y_body)

        self._render_footer_and_toast(surface, w, h)

        if self.pending_seed_modal is not None:
            self._render_seed_confirmation_modal(surface, w, h)

    def render_telemetry_popup(self, surface: pygame.Surface, is_emulator: bool = False) -> None:
        """Renderiza el Panel de Telemetría Clínica en su propia ventana Pop-up."""
        self.popup_hitboxes.clear()
        self.popup_telemetry_map_rect = self.telemetry_renderer.render(
            surface=surface,
            game=self.game,
            hitboxes=self.popup_hitboxes,
            get_font=self.get_font,
            is_emulator=is_emulator,
            is_popup=True,
            y_start=12,
            tcp_connected=self.tcp_connected,
        )

    # =========================================================================
    # BARRA SUPERIOR DE NAVEGACIÓN UNIFICADA
    # =========================================================================
    def _render_top_navbar(self, surface: pygame.Surface, w: int, is_emulator: bool) -> int:
        bar_h = 52
        pygame.draw.rect(surface, self.BG_TOPBAR, pygame.Rect(0, 0, w, bar_h))
        pygame.draw.line(surface, self.BORDER, (0, bar_h - 1), (w, bar_h - 1), 1)

        f_brand = self.get_font("DejaVu Sans", 15, True)
        f_sub = self.get_font("DejaVu Sans", 10, False)
        f_nav = self.get_font("DejaVu Sans", 12, True)
        f_badge = self.get_font("DejaVu Sans", 11, True)

        # Marca izquierda
        b1 = f_brand.render("AR SANDBOX", True, self.ACCENT_CYAN)
        b2 = f_sub.render("Rehabilitación Motriz", True, self.TEXT_SUB)
        surface.blit(b1, (14, 8))
        surface.blit(b2, (14, 28))

        # Botones centrales de navegación: Menú | Telemetría + [⧉] | Ajustes
        nx = 158
        nav_items = [
            ("Menú de Juego", self.VIEW_MENU),
            ("Telemetría", self.VIEW_TELEMETRY),
            ("Ajustes", self.VIEW_SETTINGS),
        ]
        for lbl, view_id in nav_items:
            active = (self.active_view == view_id)
            ts = f_nav.render(lbl, True, (255, 255, 255) if active else self.TEXT_SUB)
            bw = ts.get_width() + 24
            br = pygame.Rect(nx, 9, bw, 34)
            pygame.draw.rect(surface, self.ACCENT_BLUE if active else (26, 36, 52), br, border_radius=7)
            pygame.draw.rect(
                surface,
                (130, 215, 255) if active else self.BORDER,
                br,
                2 if active else 1,
                border_radius=7,
            )
            surface.blit(ts, (br.centerx - ts.get_width() // 2, br.centery - ts.get_height() // 2))
            self.main_hitboxes.append((br, "NAV_VIEW", view_id))
            nx += bw + 6

            # Botón directo de ventana Pop-up justo al lado de Telemetría
            if view_id == self.VIEW_TELEMETRY:
                pop_txt = "↙" if self.telemetry_popup_open else "↗"
                ps = f_nav.render(pop_txt, True, (255, 255, 255))
                pr = pygame.Rect(nx - 2, 9, 32, 34)
                pcol = self.ACCENT_EMERALD if self.telemetry_popup_open else (42, 68, 98)
                pygame.draw.rect(surface, pcol, pr, border_radius=7)
                pygame.draw.rect(surface, (145, 225, 255), pr, 1, border_radius=7)
                surface.blit(ps, (pr.centerx - ps.get_width() // 2, pr.centery - ps.get_height() // 2))
                self.main_hitboxes.append((pr, "TOGGLE_TELEMETRY_POPUP", None))
                nx += 38

        # Píldora derecha de estado de conexión / hardware
        if is_emulator or self.input_mode_name == "EMULATOR":
            st_txt = "● EMULADOR RATÓN"
            st_bg, st_fg = (42, 46, 82), (195, 210, 255)
        elif self.tcp_connected:
            st_txt = "● KINECT TCP :7000"
            st_bg, st_fg = (18, 68, 50), (110, 245, 175)
        else:
            st_txt = "◌ ESPERANDO HAL :7000"
            st_bg, st_fg = (68, 52, 20), self.ACCENT_AMBER

        st_s = f_badge.render(st_txt, True, st_fg)
        st_w = st_s.get_width() + 20
        if w - st_w - 14 > nx + 6:
            st_r = pygame.Rect(w - st_w - 14, 11, st_w, 30)
            pygame.draw.rect(surface, st_bg, st_r, border_radius=15)
            pygame.draw.rect(surface, st_fg, st_r, 1, border_radius=15)
            surface.blit(st_s, (st_r.centerx - st_s.get_width() // 2, st_r.centery - st_s.get_height() // 2))

        return bar_h + 10

    # =========================================================================
    # VISTA 1: MENÚ DE INICIO DE JUEGO Y CONTROL DE SESIÓN
    # =========================================================================
    def _render_start_menu_view(
        self,
        surface: pygame.Surface,
        w: int,
        h: int,
        y_start: int,
        is_emulator: bool,
    ) -> None:
        pad = 16
        y = y_start

        f_hero = self.get_font("DejaVu Sans", 20, True)
        f_sec = self.get_font("DejaVu Sans", 13, True)
        f_body = self.get_font("DejaVu Sans", 12, False)
        f_small = self.get_font("DejaVu Sans", 11, False)
        f_btn = self.get_font("DejaVu Sans", 14, True)
        f_mono = self.get_font("DejaVu Sans Mono", 12, True)

        # 1. Tarjeta Hero Principal (Estado de Partida + Acción Principal)
        hero_h = 132
        hero_r = pygame.Rect(pad, y, w - pad * 2, hero_h)
        pygame.draw.rect(surface, self.CARD_BG, hero_r, border_radius=12)
        pygame.draw.rect(surface, (68, 112, 158), hero_r, 1, border_radius=12)

        state_map = {
            self.game.STATE_WELCOME: ("LISTO PARA INICIAR SESIÓN", self.ACCENT_CYAN),
            self.game.STATE_PREPARE_FLAT: (f"RONDA {self.game.round_number} · NIVELANDO ARENA", self.ACCENT_AMBER),
            self.game.STATE_ROUND_ACTIVE: (f"RONDA {self.game.round_number} EN CURSO ({self.game.time_left:.1f}s)", self.ACCENT_EMERALD),
            self.game.STATE_ROUND_WON: (f"¡RONDA {self.game.round_number} SUPERADA!", (255, 225, 95)),
            self.game.STATE_GAME_OVER: (f"SESIÓN FINALIZADA · {self.game.score} PTS", self.ACCENT_CORAL),
        }
        st_label, st_color = state_map.get(self.game.state, (self.game.state, self.TEXT_MAIN))

        surface.blit(f_small.render(st_label, True, st_color), (hero_r.x + 18, hero_r.y + 14))
        surface.blit(
            f_hero.render("Rehabilitación Psicomotriz en Caja de Arena AR", True, self.TEXT_MAIN),
            (hero_r.x + 18, hero_r.y + 34),
        )

        sub_info = (
            f"Perfil clínico: configs/{self.game.config_mgr.active_file}   ·   "
            f"Puntaje actual: {self.game.score} pts   ·   "
            f"Rondas completadas: {self.game.metrics.session.rounds_completed}"
        )
        surface.blit(f_body.render(sub_info, True, self.TEXT_SUB), (hero_r.x + 18, hero_r.y + 64))

        # Botones de acción primaria de partida
        by = hero_r.bottom - 44
        bx = hero_r.x + 18
        if not self.game.is_match_started or self.game.state == self.game.STATE_GAME_OVER:
            lbl = "▶  INICIAR PARTIDA" if not self.game.is_match_started else "▶  NUEVA PARTIDA"
            b_start = pygame.Rect(bx, by, 215, 34)
            pygame.draw.rect(surface, (18, 152, 98), b_start, border_radius=8)
            pygame.draw.rect(surface, (125, 248, 192), b_start, 2, border_radius=8)
            bs = f_btn.render(lbl, True, (255, 255, 255))
            surface.blit(bs, (b_start.centerx - bs.get_width() // 2, b_start.centery - bs.get_height() // 2))
            self.main_hitboxes.append((b_start, "START_MATCH", None))
            bx += 225
        else:
            b_restart = pygame.Rect(bx, by, 185, 34)
            pygame.draw.rect(surface, (34, 118, 175), b_restart, border_radius=8)
            pygame.draw.rect(surface, (135, 215, 255), b_restart, 1, border_radius=8)
            rs = f_sec.render("↻ Reiniciar Partida", True, (255, 255, 255))
            surface.blit(rs, (b_restart.centerx - rs.get_width() // 2, b_restart.centery - rs.get_height() // 2))
            self.main_hitboxes.append((b_restart, "START_MATCH", None))
            bx += 195

            if self.game.state == self.game.STATE_PREPARE_FLAT:
                b_skip = pygame.Rect(bx, by, 185, 34)
                pygame.draw.rect(surface, (175, 118, 24), b_skip, border_radius=8)
                pygame.draw.rect(surface, (255, 220, 130), b_skip, 1, border_radius=8)
                ss = f_sec.render("⏭ Saltar Nivelación", True, (255, 255, 255))
                surface.blit(ss, (b_skip.centerx - ss.get_width() // 2, b_skip.centery - ss.get_height() // 2))
                self.main_hitboxes.append((b_skip, "SKIP_FLATTEN", None))
                bx += 195

            b_stop = pygame.Rect(bx, by, 185, 34)
            pygame.draw.rect(surface, (132, 44, 58), b_stop, border_radius=8)
            pygame.draw.rect(surface, (245, 140, 155), b_stop, 1, border_radius=8)
            es = f_sec.render("⏹ Terminar Sesión", True, (255, 255, 255))
            surface.blit(es, (b_stop.centerx - es.get_width() // 2, b_stop.centery - es.get_height() // 2))
            self.main_hitboxes.append((b_stop, "END_SESSION", None))

        y += hero_h + 12

        # 2. Dos columnas centrales: Izquierda (Modalidad + Paciente) | Derecha (Hardware/Pantalla + Accesos)
        col_gap = 12
        col_w = (w - pad * 2 - col_gap) // 2
        cards_h = max(250, h - y - 92)

        left_r = pygame.Rect(pad, y, col_w, cards_h)
        right_r = pygame.Rect(pad + col_w + col_gap, y, col_w, cards_h)
        pygame.draw.rect(surface, self.CARD_BG, left_r, border_radius=10)
        pygame.draw.rect(surface, self.BORDER, left_r, 1, border_radius=10)
        pygame.draw.rect(surface, self.CARD_BG, right_r, border_radius=10)
        pygame.draw.rect(surface, self.BORDER, right_r, 1, border_radius=10)

        # --- Columna Izquierda: Modalidad de Juego e Identificador de Paciente ---
        ly = left_r.y + 12
        surface.blit(f_sec.render("MODALIDAD DE LA SESIÓN", True, self.ACCENT_CYAN), (left_r.x + 14, ly))
        ly += 24

        curr_mode = getattr(self.game, "session_mode", "PROGRESSIVE")
        modes = [
            ("PROGRESSIVE", "Progresión Completa", "Alterna cuadrículas, figuras concéntricas y caminos"),
            ("GRID_ONLY", "Cuadrículas Discretas", "Alcance unimanual/bimanual en grillas 2x2 a 4x4"),
            ("BOSS_SHAPE", "Figuras Concéntricas", "Control fino agonista/antagonista en bordes"),
            ("WINDING_PATH", "Caminos Libres", "Trazado continuo y cruce de línea media"),
        ]
        for m_code, m_title, m_desc in modes:
            is_sel = (curr_mode == m_code)
            mr = pygame.Rect(left_r.x + 12, ly, left_r.width - 24, 40)
            pygame.draw.rect(surface, (28, 56, 86) if is_sel else self.CARD_ELEV, mr, border_radius=7)
            pygame.draw.rect(surface, self.ACCENT_CYAN if is_sel else (56, 72, 96), mr, 2 if is_sel else 1, border_radius=7)
            surface.blit(f_sec.render(m_title, True, (255, 255, 255) if is_sel else self.TEXT_MAIN), (mr.x + 10, mr.y + 5))
            surface.blit(f_small.render(m_desc, True, self.TEXT_SUB), (mr.x + 10, mr.y + 22))
            self.main_hitboxes.append((mr, "SET_SESSION_MODE", m_code))
            ly += 45

        ly += 6
        surface.blit(f_sec.render("IDENTIFICADOR DEL PACIENTE", True, self.ACCENT_CYAN), (left_r.x + 14, ly))
        ly += 20
        pat_box = pygame.Rect(left_r.x + 12, ly, left_r.width - 134, 30)
        pygame.draw.rect(surface, (12, 17, 26), pat_box, border_radius=6)
        pygame.draw.rect(surface, self.ACCENT_CYAN if self.editing_patient else self.BORDER, pat_box, 2 if self.editing_patient else 1, border_radius=6)
        p_disp = (self.patient_buffer + "|") if self.editing_patient else getattr(self.game.metrics, "patient_id", "PACIENTE_01")
        surface.blit(f_mono.render(p_disp, True, (255, 240, 130) if self.editing_patient else self.TEXT_MAIN), (pat_box.x + 10, pat_box.y + 7))
        self.main_hitboxes.append((pat_box, "EDIT_PATIENT", None))

        exp_btn = pygame.Rect(pat_box.right + 8, ly, 102, 30)
        pygame.draw.rect(surface, (36, 98, 128), exp_btn, border_radius=6)
        pygame.draw.rect(surface, (130, 210, 245), exp_btn, 1, border_radius=6)
        es = f_small.render("Exportar Datos", True, (255, 255, 255))
        surface.blit(es, (exp_btn.centerx - es.get_width() // 2, exp_btn.centery - es.get_height() // 2))
        self.main_hitboxes.append((exp_btn, "EXPORT_METRICS", None))

        # --- Columna Derecha: Fuente de Entrada, Monitor 2 y Paneles ---
        ry = right_r.y + 12
        surface.blit(f_sec.render("ENTRADA Y PROYECCIÓN EN MONITOR 2", True, self.ACCENT_CYAN), (right_r.x + 14, ry))
        ry += 24

        # Selector Hardware Kinect TCP vs Emulador
        src_w = (right_r.width - 32) // 2
        is_tcp_src = (self.input_mode_name != "EMULATOR")
        b_hw = pygame.Rect(right_r.x + 12, ry, src_w, 36)
        b_em = pygame.Rect(b_hw.right + 8, ry, src_w, 36)

        pygame.draw.rect(surface, (22, 108, 86) if is_tcp_src else self.CARD_ELEV, b_hw, border_radius=7)
        pygame.draw.rect(surface, (115, 240, 185) if is_tcp_src else self.BORDER, b_hw, 2 if is_tcp_src else 1, border_radius=7)
        hws = f_small.render("Kinect Hardware (TCP)", True, (255, 255, 255) if is_tcp_src else self.TEXT_SUB)
        surface.blit(hws, (b_hw.centerx - hws.get_width() // 2, b_hw.centery - hws.get_height() // 2))
        self.main_hitboxes.append((b_hw, "SWITCH_INPUT_MODE", "TCP"))

        pygame.draw.rect(surface, (78, 56, 138) if not is_tcp_src else self.CARD_ELEV, b_em, border_radius=7)
        pygame.draw.rect(surface, (195, 175, 255) if not is_tcp_src else self.BORDER, b_em, 2 if not is_tcp_src else 1, border_radius=7)
        ems = f_small.render("Emulador Ratón", True, (255, 255, 255) if not is_tcp_src else self.TEXT_SUB)
        surface.blit(ems, (b_em.centerx - ems.get_width() // 2, b_em.centery - ems.get_height() // 2))
        self.main_hitboxes.append((b_em, "SWITCH_INPUT_MODE", "EMULATOR"))
        ry += 46

        # Interruptor de Ventana de Proyección en Monitor 2
        proj_r = pygame.Rect(right_r.x + 12, ry, right_r.width - 24, 40)
        proj_col = (26, 86, 128) if self.local_proj_window_open else (58, 48, 36)
        pygame.draw.rect(surface, proj_col, proj_r, border_radius=7)
        pygame.draw.rect(surface, self.ACCENT_CYAN if self.local_proj_window_open else self.ACCENT_AMBER, proj_r, 1, border_radius=7)
        proj_lbl = (
            "Proyección en Monitor 2: ACTIVA [P] (Clic para ocultar al calibrar C++)"
            if self.local_proj_window_open
            else "Proyección Local: OCULTA [P] (Delegada al proyector calibrado de C++)"
        )
        ps = f_small.render(proj_lbl, True, (255, 255, 255))
        surface.blit(ps, (proj_r.centerx - ps.get_width() // 2, proj_r.centery - ps.get_height() // 2))
        self.main_hitboxes.append((proj_r, "TOGGLE_PROJ_WINDOW", None))
        ry += 50

        # Accesos directos a Telemetría (Integrada vs Pop-up) y Ajustes
        surface.blit(f_sec.render("GESTIÓN DE TELEMETRÍA Y CONFIGURACIÓN", True, self.ACCENT_CYAN), (right_r.x + 14, ry))
        ry += 22

        t_dock = pygame.Rect(right_r.x + 12, ry, src_w, 36)
        t_pop = pygame.Rect(t_dock.right + 8, ry, src_w, 36)
        pygame.draw.rect(surface, (30, 74, 118), t_dock, border_radius=7)
        pygame.draw.rect(surface, (125, 205, 255), t_dock, 1, border_radius=7)
        tds = f_small.render("Ver Telemetría en Menú", True, (255, 255, 255))
        surface.blit(tds, (t_dock.centerx - tds.get_width() // 2, t_dock.centery - tds.get_height() // 2))
        self.main_hitboxes.append((t_dock, "NAV_VIEW", self.VIEW_TELEMETRY))

        pygame.draw.rect(surface, (28, 108, 92) if self.telemetry_popup_open else (42, 82, 128), t_pop, border_radius=7)
        pygame.draw.rect(surface, (135, 235, 210), t_pop, 1, border_radius=7)
        tps = f_small.render("↙ Cerrar Pop-up" if self.telemetry_popup_open else "↗ Telemetría Pop-up", True, (255, 255, 255))
        surface.blit(tps, (t_pop.centerx - tps.get_width() // 2, t_pop.centery - tps.get_height() // 2))
        self.main_hitboxes.append((t_pop, "TOGGLE_TELEMETRY_POPUP", None))
        ry += 44

        cfg_btn = pygame.Rect(right_r.x + 12, ry, right_r.width - 24, 36)
        pygame.draw.rect(surface, self.CARD_ELEV, cfg_btn, border_radius=7)
        pygame.draw.rect(surface, self.BORDER, cfg_btn, 1, border_radius=7)
        cs = f_small.render("⚙ Abrir Ajustes de Dificultad, Perfiles .env y Semilla Personalizada", True, self.TEXT_MAIN)
        surface.blit(cs, (cfg_btn.centerx - cs.get_width() // 2, cfg_btn.centery - cs.get_height() // 2))
        self.main_hitboxes.append((cfg_btn, "NAV_VIEW", self.VIEW_SETTINGS))

        # 3. Franja inferior de acciones terapéuticas directas
        strip_y = left_r.bottom + 10
        strip_r = pygame.Rect(pad, strip_y, w - pad * 2, 42)
        pygame.draw.rect(surface, self.CARD_BG, strip_r, border_radius=8)
        pygame.draw.rect(surface, self.BORDER, strip_r, 1, border_radius=8)

        surface.blit(f_small.render("CONTROL RÁPIDO:", True, self.TEXT_SUB), (strip_r.x + 14, strip_r.centery - 7))
        q_actions = [
            ("Aplanar Arena [R]", "RESET_SAND", None, (36, 115, 80)),
            ("Forzar Grilla [N]", "TRIGGER_SPECIAL", "NONE", (48, 66, 94)),
            ("Forzar Figura [F]", "TRIGGER_SPECIAL", "BOSS_SHAPE", (128, 52, 145)),
            ("Forzar Camino [C]", "TRIGGER_SPECIAL", "WINDING_PATH", (20, 115, 158)),
        ]
        qx = strip_r.x + 140
        qw = max(110, (strip_r.width - 156 - 24) // 4)
        for q_lbl, q_act, q_pay, q_col in q_actions:
            qr = pygame.Rect(qx, strip_r.y + 7, qw, 28)
            pygame.draw.rect(surface, q_col, qr, border_radius=6)
            pygame.draw.rect(surface, (160, 210, 245), qr, 1, border_radius=6)
            qs = f_small.render(q_lbl, True, (255, 255, 255))
            surface.blit(qs, (qr.centerx - qs.get_width() // 2, qr.centery - qs.get_height() // 2))
            self.main_hitboxes.append((qr, q_act, q_pay))
            qx += qw + 8

    def _render_telemetry_popped_out_placeholder(self, surface: pygame.Surface, w: int, h: int, y_start: int) -> None:
        card = pygame.Rect(40, y_start + 50, w - 80, 190)
        pygame.draw.rect(surface, self.CARD_BG, card, border_radius=12)
        pygame.draw.rect(surface, self.ACCENT_CYAN, card, 1, border_radius=12)

        f_hdr = self.get_font("DejaVu Sans", 16, True)
        f_body = self.get_font("DejaVu Sans", 12, False)
        f_btn = self.get_font("DejaVu Sans", 13, True)

        t1 = f_hdr.render("El Panel de Telemetría Clínica está activo en su ventana Pop-up", True, self.ACCENT_CYAN)
        t2 = f_body.render(
            "Puede supervisar la telemetría en la ventana emergente mientras navega por el Menú o Ajustes,",
            True,
            self.TEXT_SUB,
        )
        t3 = f_body.render("o volver a acoplarlo dentro de esta ventana principal cuando lo desee.", True, self.TEXT_SUB)
        surface.blit(t1, (card.centerx - t1.get_width() // 2, card.y + 28))
        surface.blit(t2, (card.centerx - t2.get_width() // 2, card.y + 64))
        surface.blit(t3, (card.centerx - t3.get_width() // 2, card.y + 84))

        dock_btn = pygame.Rect(card.centerx - 125, card.bottom - 56, 250, 38)
        pygame.draw.rect(surface, (34, 128, 102), dock_btn, border_radius=8)
        pygame.draw.rect(surface, (140, 245, 210), dock_btn, 1, border_radius=8)
        ds = f_btn.render("↙ Acoplar Telemetría Aquí", True, (255, 255, 255))
        surface.blit(ds, (dock_btn.centerx - ds.get_width() // 2, dock_btn.centery - ds.get_height() // 2))
        self.main_hitboxes.append((dock_btn, "TOGGLE_TELEMETRY_POPUP", None))

    # =========================================================================
    # VISTA 3: AJUSTES (DIFICULTAD, AVANZADO, PERFILES .ENV Y SEMILLA)
    # =========================================================================
    def _render_settings_view(self, surface: pygame.Surface, w: int, h: int, y_start: int) -> None:
        pad = 14
        y = y_start

        f_sec = self.get_font("DejaVu Sans", 12, True)
        f_body = self.get_font("DejaVu Sans", 11, False)
        f_mono = self.get_font("DejaVu Sans Mono", 11, True)

        # Barra de sub-secciones de Ajustes
        sub_tabs = [
            ("1. Dificultad Rápida", self.SETTINGS_EASY),
            ("2. Parámetros Físicos (.env)", self.SETTINGS_ADVANCED),
            ("3. Semilla Generativa y Pantalla", self.SETTINGS_SEED),
        ]
        sw = (w - pad * 2 - 16) // 3
        for idx, (slbl, sid) in enumerate(sub_tabs):
            sr = pygame.Rect(pad + idx * (sw + 8), y, sw, 32)
            active = (self.settings_subtab == sid)
            pygame.draw.rect(surface, (0, 138, 178) if active else self.CARD_BG, sr, border_radius=7)
            pygame.draw.rect(surface, (125, 225, 255) if active else self.BORDER, sr, 2 if active else 1, border_radius=7)
            ss = f_sec.render(slbl, True, (255, 255, 255) if active else self.TEXT_SUB)
            surface.blit(ss, (sr.centerx - ss.get_width() // 2, sr.centery - ss.get_height() // 2))
            self.main_hitboxes.append((sr, "SET_SETTINGS_SUBTAB", sid))

        y += 40

        if self.settings_subtab in (self.SETTINGS_EASY, self.SETTINGS_ADVANCED):
            # Reutiliza los controles de perfiles .env + Fácil / Avanzado registrando sus hitboxes
            self.game.config_mode = (
                self.game.CFG_MODE_EASY if self.settings_subtab == self.SETTINGS_EASY else self.game.CFG_MODE_ADVANCED
            )
            self.game.ui_hitboxes = self.main_hitboxes
            self._render_env_profile_bar(surface, w, pad, y, f_sec, f_body, f_mono)
            y += 48
            if self.game.saving_new_env:
                self._render_save_new_env_bar(surface, w, pad, y, f_sec, f_body, f_mono)
                y += 40
            body_rect = pygame.Rect(pad, y, w - pad * 2, max(180, h - y - 36))
            pygame.draw.rect(surface, self.CARD_BG, body_rect, border_radius=8)
            pygame.draw.rect(surface, self.BORDER, body_rect, 1, border_radius=8)
            if self.settings_subtab == self.SETTINGS_EASY:
                self.game._render_easy_config_body(surface, body_rect, f_sec, f_body, f_mono)
            else:
                self.game._render_advanced_config_body(surface, body_rect, f_sec, f_body, f_mono)
        else:
            self._render_seed_and_system_settings(surface, w, h, pad, y, f_sec, f_body, f_mono)

    def _render_env_profile_bar(self, surface, w, pad, y, f_sec, f_body, f_mono) -> None:
        bar = pygame.Rect(pad, y, w - pad * 2, 40)
        pygame.draw.rect(surface, self.CARD_BG, bar, border_radius=8)
        pygame.draw.rect(surface, self.BORDER, bar, 1, border_radius=8)

        surface.blit(f_sec.render("Perfil .env:", True, self.ACCENT_CYAN), (bar.x + 12, bar.centery - 8))
        b_prev = pygame.Rect(bar.x + 98, bar.y + 6, 28, 28)
        f_box = pygame.Rect(b_prev.right + 5, bar.y + 6, 185, 28)
        b_next = pygame.Rect(f_box.right + 5, bar.y + 6, 28, 28)

        for br, txt, step in ((b_prev, "◀", -1), (b_next, "▶", +1)):
            pygame.draw.rect(surface, self.CARD_ELEV, br, border_radius=5)
            ts = f_sec.render(txt, True, self.TEXT_MAIN)
            surface.blit(ts, (br.centerx - ts.get_width() // 2, br.centery - ts.get_height() // 2))
            self.main_hitboxes.append((br, "CYCLE_ENV", step))

        pygame.draw.rect(surface, (12, 16, 24), f_box, border_radius=5)
        pygame.draw.rect(surface, self.BORDER, f_box, 1, border_radius=5)
        fs = f_mono.render(self.game.config_mgr.active_file, True, (255, 228, 120))
        surface.blit(fs, (f_box.centerx - fs.get_width() // 2, f_box.centery - fs.get_height() // 2))

        actions = [
            ("Guardar", "SAVE_CURRENT_ENV", (26, 128, 86)),
            ("Guardar Como...", "OPEN_SAVE_NEW", (34, 98, 152)),
            ("Default", "RESET_DEFAULT_ENV", (112, 56, 56)),
        ]
        rx = bar.right - 10
        for albl, aact, acol in reversed(actions):
            asurf = f_body.render(albl, True, (255, 255, 255))
            aw = asurf.get_width() + 18
            rx -= aw
            ar = pygame.Rect(rx, bar.y + 6, aw, 28)
            pygame.draw.rect(surface, acol, ar, border_radius=5)
            surface.blit(asurf, (ar.centerx - asurf.get_width() // 2, ar.centery - asurf.get_height() // 2))
            self.main_hitboxes.append((ar, aact, None))
            rx -= 6

    def _render_save_new_env_bar(self, surface, w, pad, y, f_sec, f_body, f_mono) -> None:
        bar = pygame.Rect(pad, y, w - pad * 2, 34)
        pygame.draw.rect(surface, (28, 42, 62), bar, border_radius=6)
        pygame.draw.rect(surface, self.ACCENT_CYAN, bar, 1, border_radius=6)
        surface.blit(f_body.render("Nuevo perfil (.env):", True, self.TEXT_MAIN), (bar.x + 10, bar.y + 9))
        in_r = pygame.Rect(bar.x + 145, bar.y + 5, 240, 24)
        pygame.draw.rect(surface, (12, 16, 24), in_r, border_radius=4)
        surface.blit(f_mono.render(f"{self.game.new_env_buffer}|", True, (255, 240, 130)), (in_r.x + 8, in_r.y + 4))
        ok_r = pygame.Rect(in_r.right + 10, bar.y + 5, 110, 24)
        pygame.draw.rect(surface, (28, 142, 92), ok_r, border_radius=5)
        oks = f_sec.render("Crear [Enter]", True, (255, 255, 255))
        surface.blit(oks, (ok_r.centerx - oks.get_width() // 2, ok_r.centery - oks.get_height() // 2))
        self.main_hitboxes.append((ok_r, "CONFIRM_SAVE_NEW", None))

    def _render_seed_and_system_settings(self, surface, w, h, pad, y, f_sec, f_body, f_mono) -> None:
        f_title = self.get_font("DejaVu Sans", 14, True)
        f_input = self.get_font("DejaVu Sans Mono", 15, True)

        # Tarjeta 1: Semilla Generativa Personalizada
        seed_card = pygame.Rect(pad, y, w - pad * 2, 205)
        pygame.draw.rect(surface, self.CARD_BG, seed_card, border_radius=10)
        pygame.draw.rect(surface, (68, 108, 152), seed_card, 1, border_radius=10)

        surface.blit(
            f_title.render("SEMILLA GENERATIVA PROCEDURAL (NIVELES REPRODUCIBLES)", True, self.ACCENT_CYAN),
            (seed_card.x + 16, seed_card.y + 14),
        )
        surface.blit(
            f_body.render(
                "Por defecto el juego ejecuta una semilla aleatoria automática en segundo plano.",
                True,
                self.TEXT_SUB,
            ),
            (seed_card.x + 16, seed_card.y + 38),
        )
        surface.blit(
            f_body.render(
                "Defina aquí una semilla manual para reproducir exactamente una sesión clínica (reinicia la partida).",
                True,
                self.TEXT_SUB,
            ),
            (seed_card.x + 16, seed_card.y + 55),
        )

        curr_seed_obj = getattr(self.game, "seed", self.game.generative_seed)
        is_cust = getattr(self.game, "is_custom_seed", False)
        curr_mode_str = (
            f"Estado actual: PERSONALIZADA («{curr_seed_obj.seed_str}»)"
            if is_cust
            else f"Estado actual: ALEATORIA AUTOMÁTICA (interna: {curr_seed_obj.seed_str})"
        )
        surface.blit(
            f_mono.render(curr_mode_str, True, self.ACCENT_EMERALD if is_cust else self.ACCENT_AMBER),
            (seed_card.x + 16, seed_card.y + 80),
        )

        # Caja de entrada de semilla personalizada
        in_rect = pygame.Rect(seed_card.x + 16, seed_card.y + 108, seed_card.width - 270, 38)
        pygame.draw.rect(surface, (12, 17, 26), in_rect, border_radius=7)
        pygame.draw.rect(
            surface,
            self.ACCENT_CYAN if self.editing_seed else self.BORDER,
            in_rect,
            2 if self.editing_seed else 1,
            border_radius=7,
        )
        if self.editing_seed:
            disp_s = self.seed_buffer + ("|" if (pygame.time.get_ticks() // 450) % 2 == 0 else "")
            disp_c = (255, 240, 140)
        elif self.seed_buffer:
            disp_s = self.seed_buffer
            disp_c = self.TEXT_MAIN
        else:
            disp_s = "Clic aquí para escribir semilla personalizada (ej. TERAPIA_01)..."
            disp_c = self.TEXT_MUTED

        in_Font = f_input if (self.editing_seed or self.seed_buffer) else f_body
        ts = in_Font.render(disp_s, True, disp_c)
        surface.blit(ts, (in_rect.x + 12, in_rect.centery - ts.get_height() // 2))
        self.main_hitboxes.append((in_rect, "EDIT_SEED_INPUT", None))

        # Botón Sortear candidata
        b_roll = pygame.Rect(in_rect.right + 8, in_rect.y, 110, 38)
        pygame.draw.rect(surface, self.CARD_ELEV, b_roll, border_radius=7)
        pygame.draw.rect(surface, self.BORDER, b_roll, 1, border_radius=7)
        rs = f_sec.render("Sortear", True, self.TEXT_MAIN)
        surface.blit(rs, (b_roll.centerx - rs.get_width() // 2, b_roll.centery - rs.get_height() // 2))
        self.main_hitboxes.append((b_roll, "REROLL_SEED_BUFFER", None))

        # Botón Aplicar Semilla Personalizada
        b_apply = pygame.Rect(b_roll.right + 8, in_rect.y, seed_card.right - b_roll.right - 24, 38)
        pygame.draw.rect(surface, (18, 142, 95), b_apply, border_radius=7)
        pygame.draw.rect(surface, (125, 245, 195), b_apply, 2, border_radius=7)
        aps = f_sec.render("Aplicar Semilla", True, (255, 255, 255))
        surface.blit(aps, (b_apply.centerx - aps.get_width() // 2, b_apply.centery - aps.get_height() // 2))
        self.main_hitboxes.append((b_apply, "APPLY_CUSTOM_SEED", None))

        # Botón Volver a Semilla Aleatoria Automática
        b_auto = pygame.Rect(seed_card.x + 16, seed_card.bottom - 44, 290, 30)
        pygame.draw.rect(surface, (52, 66, 92), b_auto, border_radius=6)
        pygame.draw.rect(surface, (130, 165, 215), b_auto, 1, border_radius=6)
        aus = f_body.render("Restaurar Semilla Aleatoria Automática", True, (255, 255, 255))
        surface.blit(aus, (b_auto.centerx - aus.get_width() // 2, b_auto.centery - aus.get_height() // 2))
        self.main_hitboxes.append((b_auto, "APPLY_AUTO_RANDOM_SEED", None))

        warn_txt = (
            "Nota: Hay una partida activa — al aplicar otra semilla se pedirá confirmación antes de reiniciar."
            if self.game.is_match_started
            else "Nota: Aún no se ha iniciado partida — el cambio se aplicará sin interrupciones."
        )
        surface.blit(f_body.render(warn_txt, True, self.TEXT_MUTED), (b_auto.right + 14, b_auto.y + 8))

        y += seed_card.height + 14

        # Tarjeta 2: Pantalla de Proyección y Diagnóstico HAL
        sys_card = pygame.Rect(pad, y, w - pad * 2, max(120, h - y - 42))
        pygame.draw.rect(surface, self.CARD_BG, sys_card, border_radius=10)
        pygame.draw.rect(surface, self.BORDER, sys_card, 1, border_radius=10)

        surface.blit(
            f_title.render("PROYECCIÓN EN SEGUNDO MONITOR Y PUENTE TCP HAL", True, self.ACCENT_CYAN),
            (sys_card.x + 16, sys_card.y + 14),
        )

        p_btn = pygame.Rect(sys_card.x + 16, sys_card.y + 44, 340, 34)
        pygame.draw.rect(surface, (26, 92, 136) if self.local_proj_window_open else (72, 56, 32), p_btn, border_radius=7)
        pygame.draw.rect(surface, self.ACCENT_CYAN if self.local_proj_window_open else self.ACCENT_AMBER, p_btn, 1, border_radius=7)
        pl = "Ventana en Monitor 2: ACTIVA [P]" if self.local_proj_window_open else "Ventana en Monitor 2: OCULTA [P]"
        ps = f_sec.render(pl, True, (255, 255, 255))
        surface.blit(ps, (p_btn.centerx - ps.get_width() // 2, p_btn.centery - ps.get_height() // 2))
        self.main_hitboxes.append((p_btn, "TOGGLE_PROJ_WINDOW", None))

        rx_cnt = self.tcp_stats.get("rx_elev_packets", 0)
        tx_cnt = self.tcp_stats.get("tx_video_frames", 0)
        diag_str = (
            f"Modo Entrada: {self.input_mode_name}   |   "
            f"Enlace TCP :7000: {'CONECTADO' if self.tcp_connected else 'DESCONECTADO'}   |   "
            f"Matrices RX: {rx_cnt}   |   Frames TX: {tx_cnt}"
        )
        surface.blit(f_mono.render(diag_str, True, self.TEXT_SUB), (sys_card.x + 16, sys_card.y + 90))

    # =========================================================================
    # MODAL DE CONFIRMACIÓN DE REINICIO AL CAMBIAR LA SEMILLA
    # =========================================================================
    def _render_seed_confirmation_modal(self, surface: pygame.Surface, w: int, h: int) -> None:
        overlay = pygame.Surface((w, h), pygame.SRCALPHA)
        overlay.fill((5, 8, 14, 195))
        surface.blit(overlay, (0, 0))

        mw, mh = min(560, w - 48), 220
        modal = pygame.Rect((w - mw) // 2, (h - mh) // 2, mw, mh)
        pygame.draw.rect(surface, (18, 25, 38), modal, border_radius=12)
        pygame.draw.rect(surface, self.ACCENT_AMBER, modal, 2, border_radius=12)

        f_hdr = self.get_font("DejaVu Sans", 16, True)
        f_body = self.get_font("DejaVu Sans", 12, False)
        f_btn = self.get_font("DejaVu Sans", 13, True)

        cand_seed, is_cust = self.pending_seed_modal or (None, False)
        seed_desc = f"«{cand_seed}»" if (is_cust and cand_seed) else "Aleatoria Automática"

        t1 = f_hdr.render("¿CAMBIAR SEMILLA Y REINICIAR LA PARTIDA?", True, self.ACCENT_AMBER)
        t2 = f_body.render(
            f"Ya hay una partida iniciada (Ronda {max(1, self.game.round_number)} · {self.game.score} pts).",
            True,
            self.TEXT_MAIN,
        )
        t3 = f_body.render(
            f"Aplicar la semilla {seed_desc} reiniciará el juego desde la Ronda 1.",
            True,
            self.TEXT_SUB,
        )
        surface.blit(t1, (modal.centerx - t1.get_width() // 2, modal.y + 24))
        surface.blit(t2, (modal.centerx - t2.get_width() // 2, modal.y + 66))
        surface.blit(t3, (modal.centerx - t3.get_width() // 2, modal.y + 92))

        bw = (mw - 56) // 2
        b_cancel = pygame.Rect(modal.x + 20, modal.bottom - 60, bw, 40)
        b_confirm = pygame.Rect(b_cancel.right + 16, modal.bottom - 60, bw, 40)

        pygame.draw.rect(surface, (52, 64, 84), b_cancel, border_radius=8)
        pygame.draw.rect(surface, (140, 160, 190), b_cancel, 1, border_radius=8)
        cs = f_btn.render("Cancelar [Esc]", True, (255, 255, 255))
        surface.blit(cs, (b_cancel.centerx - cs.get_width() // 2, b_cancel.centery - cs.get_height() // 2))

        pygame.draw.rect(surface, (192, 62, 68), b_confirm, border_radius=8)
        pygame.draw.rect(surface, (255, 175, 180), b_confirm, 2, border_radius=8)
        oks = f_btn.render("Confirmar y Reiniciar [Enter]", True, (255, 255, 255))
        surface.blit(oks, (b_confirm.centerx - oks.get_width() // 2, b_confirm.centery - oks.get_height() // 2))

        # Cuando el modal está activo, solo sus botones son clickeables
        self.main_hitboxes.clear()
        self.main_hitboxes.append((b_cancel, "CANCEL_SEED_RESET", None))
        self.main_hitboxes.append((b_confirm, "CONFIRM_SEED_RESET", None))

    def _render_footer_and_toast(self, surface: pygame.Surface, w: int, h: int) -> None:
        f_sec = self.get_font("DejaVu Sans", 12, True)
        f_small = self.get_font("DejaVu Sans", 10, False)

        if time.time() < self.game.status_toast_until and self.game.status_toast_msg:
            ts = f_sec.render(self.game.status_toast_msg, True, (255, 255, 255))
            tw = ts.get_width() + 28
            tr = pygame.Rect((w - tw) // 2, h - 56, tw, 28)
            pygame.draw.rect(surface, (18, 145, 92), tr, border_radius=6)
            pygame.draw.rect(surface, (175, 255, 210), tr, 1, border_radius=6)
            surface.blit(ts, (tr.centerx - ts.get_width() // 2, tr.centery - ts.get_height() // 2))

        foot = "[Espacio]: Iniciar/Saltar  ·  [T]: Pop-up Telemetría  ·  [P]: Proyector Monitor 2  ·  [R]: Aplanar  ·  [F/C/N]: Modos"
        fs = f_small.render(foot, True, self.TEXT_MUTED)
        surface.blit(fs, (w // 2 - fs.get_width() // 2, h - 20))

    # =========================================================================
    # MANEJO DE CLICS Y TECLADO (VENTANA PRINCIPAL + VENTANA POP-UP)
    # =========================================================================
    def handle_click(self, mx: int, my: int, is_popup: bool = False) -> bool:
        boxes = self.popup_hitboxes if is_popup else self.main_hitboxes

        for rect, action, payload in list(boxes):
            if rect.collidepoint(mx, my):
                if not is_popup:
                    if self.editing_patient and action != "EDIT_PATIENT":
                        self._commit_patient_edit()
                    if self.editing_seed and action not in ("EDIT_SEED_INPUT", "APPLY_CUSTOM_SEED", "REROLL_SEED_BUFFER"):
                        self.editing_seed = False
                    if self.game.editing_field and action != "EDIT_FIELD":
                        self.game._commit_active_edit()

                return self._dispatch_action(action, payload)

        if not is_popup:
            if self.editing_patient:
                self._commit_patient_edit()
            if self.editing_seed:
                self.editing_seed = False
            if self.game.editing_field:
                self.game._commit_active_edit()
        return False

    def _dispatch_action(self, action: str, payload: object) -> bool:
        if action == "CONFIRM_SEED_RESET":
            self.confirm_pending_seed_change()
            return True
        if action == "CANCEL_SEED_RESET":
            self.cancel_pending_seed_change()
            return True
        if action == "NAV_VIEW":
            self.active_view = str(payload)
            self.game.saving_new_env = False
            return True
        if action == "SET_SETTINGS_SUBTAB":
            self.settings_subtab = str(payload)
            self.game.saving_new_env = False
            return True
        if action == "TOGGLE_TELEMETRY_POPUP":
            if self.on_toggle_telemetry_popup is not None:
                self.on_toggle_telemetry_popup()
            else:
                self.telemetry_popup_open = not self.telemetry_popup_open
            return True
        if action == "TOGGLE_PROJ_WINDOW":
            if self.on_toggle_proj_window is not None:
                self.on_toggle_proj_window()
            else:
                self.local_proj_window_open = not self.local_proj_window_open
            return True
        if action == "SWITCH_INPUT_MODE":
            if self.on_switch_input_mode is not None:
                self.on_switch_input_mode(str(payload))
            return True
        if action == "START_MATCH":
            self.game.start_new_game()
            return True
        if action == "SKIP_FLATTEN":
            if self.game.state == self.game.STATE_PREPARE_FLAT:
                self.game._start_active_phase()
            return True
        if action == "END_SESSION":
            self.game.reset_to_welcome()
            self.game.show_toast("Sesión finalizada y exportada")
            return True
        if action == "SET_SESSION_MODE":
            if hasattr(self.game, "set_session_mode"):
                self.game.set_session_mode(str(payload))
            return True
        if action == "EDIT_PATIENT":
            self.editing_patient = True
            self.patient_buffer = getattr(self.game.metrics, "patient_id", "PACIENTE_01")
            return True
        if action == "EXPORT_METRICS":
            if self.game.metrics.session.rounds:
                self.game.metrics.export_session()
                self.game.show_toast("Reporte clínico exportado en records/")
            else:
                self.game.show_toast("Aún no hay rondas para exportar")
            return True
        if action == "EDIT_SEED_INPUT":
            self.editing_seed = True
            return True
        if action == "REROLL_SEED_BUFFER":
            self.seed_buffer = GenerativeSeed().seed_str
            self.editing_seed = True
            return True
        if action == "APPLY_CUSTOM_SEED":
            self.editing_seed = False
            cand = self.seed_buffer.strip()
            if not cand:
                self.game.show_toast("Escriba una semilla o pulse 'Sortear' primero")
                return True
            self.request_seed_change(cand, is_custom=True)
            return True
        if action == "APPLY_AUTO_RANDOM_SEED":
            self.editing_seed = False
            self.request_seed_change(None, is_custom=False)
            return True
        if action == "TRIGGER_SPECIAL":
            if payload == "NONE" and hasattr(self.game, "trigger_normal_round"):
                self.game.trigger_normal_round()
            elif hasattr(self.game, "trigger_special_round"):
                self.game.trigger_special_round(str(payload), cycle_variation=True)
            return True
        if action == "RESET_SAND":
            self.game.provider.reset()
            if hasattr(self.game, "sand_map"):
                self.game.sand_map.reset()
            self.game.show_toast("Arena nivelada a 0.0 mm")
            return True

        # Acciones delegadas a ConfigManager (.env / Fácil / Avanzado)
        if action == "CYCLE_ENV":
            files = self.game.config_mgr.list_env_files()
            if files:
                curr_idx = files.index(self.game.config_mgr.active_file) if self.game.config_mgr.active_file in files else 0
                target_env = files[(curr_idx + int(payload)) % len(files)]
                self.game.config_mgr.load_env(target_env)
                self.game.apply_live_config()
                self.game.show_toast(f"Cargado: configs/{target_env}")
            return True
        if action == "SET_CATEGORY":
            cat_key, cat_val = payload
            self.game.config_mgr.apply_easy_category(cat_key, cat_val)
            self.game.apply_live_config()
            self.game.show_toast(f"{cat_key} -> {cat_val}")
            return True
        if action == "STEP_FIELD":
            fname, step_dir = payload
            self.game.config_mgr.step_numeric_field(fname, int(step_dir))
            self.game.apply_live_config()
            return True
        if action == "EDIT_FIELD":
            fname = str(payload)
            self.game.editing_field = fname
            self.game.editing_buffer = str(getattr(self.game.config_mgr.config, fname))
            return True
        if action == "SAVE_CURRENT_ENV":
            saved = self.game.config_mgr.save_env(self.game.config_mgr.active_file)
            self.game.show_toast(f"Guardado en configs/{saved}")
            return True
        if action == "OPEN_SAVE_NEW":
            self.game.saving_new_env = not self.game.saving_new_env
            return True
        if action == "CONFIRM_SAVE_NEW":
            fname = self.game.new_env_buffer.strip() or "personalizado"
            saved = self.game.config_mgr.save_env(fname)
            self.game.saving_new_env = False
            self.game.show_toast(f"Creado: configs/{saved}")
            return True
        if action == "RESET_DEFAULT_ENV":
            self.game.config_mgr.reset_to_default()
            self.game.apply_live_config()
            self.game.show_toast("Restablecido a configs/default.env")
            return True

        return False

    def _commit_patient_edit(self) -> None:
        self.editing_patient = False
        self.game.set_patient_id(self.patient_buffer)
        self.patient_buffer = self.game.metrics.patient_id
        self.game.show_toast(f"Paciente activo: {self.patient_buffer}")

    def handle_key_event(self, event: pygame.event.Event) -> bool:
        """
        Procesa eventos de teclado de modales, campos de texto y atajos globales de UI.
        Retorna True si el evento fue consumido por la capa de UI.
        """
        if event.type != pygame.KEYDOWN:
            return False

        # 1. Modal de confirmación de cambio de semilla tiene prioridad absoluta
        if self.pending_seed_modal is not None:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.confirm_pending_seed_change()
            elif event.key == pygame.K_ESCAPE:
                self.cancel_pending_seed_change()
            return True

        # 2. Edición de semilla personalizada
        if self.editing_seed:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.editing_seed = False
                if self.seed_buffer.strip():
                    self.request_seed_change(self.seed_buffer.strip(), is_custom=True)
            elif event.key == pygame.K_ESCAPE:
                self.editing_seed = False
            elif event.key == pygame.K_BACKSPACE:
                self.seed_buffer = self.seed_buffer[:-1]
            else:
                ch = event.unicode
                if ch and ch.isprintable() and len(self.seed_buffer) < 32:
                    self.seed_buffer += ch
            return True

        # 3. Edición de ID del paciente
        if self.editing_patient:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._commit_patient_edit()
            elif event.key == pygame.K_ESCAPE:
                self.editing_patient = False
                self.patient_buffer = self.game.metrics.patient_id
            elif event.key == pygame.K_BACKSPACE:
                self.patient_buffer = self.patient_buffer[:-1]
            else:
                ch = event.unicode
                if ch and (ch.isalnum() or ch in ("_", "-")) and len(self.patient_buffer) < 24:
                    self.patient_buffer += ch
            return True

        # 4. Atajos globales cuando no hay campos de texto activos
        if not self.game.saving_new_env and self.game.editing_field is None:
            if event.key == pygame.K_t:
                self._dispatch_action("TOGGLE_TELEMETRY_POPUP", None)
                return True
            if event.key == pygame.K_p:
                self._dispatch_action("TOGGLE_PROJ_WINDOW", None)
                return True

        return False
