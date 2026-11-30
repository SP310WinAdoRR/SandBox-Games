"""Navegación, controles de sesión y configuración del juego de cuadrantes."""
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
    SETTINGS_SAND = "SAND_REFERENCE"

    BG_ROOT = (15, 22, 25)
    BG_TOPBAR = (20, 30, 33)
    CARD_BG = (25, 36, 39)
    CARD_ELEV = (36, 50, 53)
    BORDER = (65, 87, 86)
    ACCENT_CYAN = (143, 229, 190)
    ACCENT_BLUE = (39, 90, 81)
    ACCENT_EMERALD = (34, 195, 122)
    ACCENT_AMBER = (245, 180, 58)
    ACCENT_CORAL = (238, 76, 88)
    TEXT_MAIN = (236, 242, 238)
    TEXT_SUB = (170, 190, 183)
    TEXT_MUTED = (137, 159, 151)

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

        self.on_return_to_catalog: Callable[[], None] | None = None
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


    # GESTIÓN DE SEMILLA PERSONALIZADA Y MODAL DE CONFIRMACIÓN DE REINICIO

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


    # RENDERIZADO DE LA VENTANA PRINCIPAL UNIFICADA

    def render_main(self, surface: pygame.Surface, is_emulator: bool = False) -> None:
        w, h = surface.get_size()
        self.main_hitboxes.clear()
        surface.fill(self.BG_ROOT)

        y_body = self._render_top_navbar(surface, w, is_emulator)

        if self.active_view == self.VIEW_MENU:
            self.game.telemetry_map_rect = None
            self._render_start_menu_view(surface, w, y_body)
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


    # BARRA SUPERIOR DE NAVEGACIÓN UNIFICADA

    def _render_top_navbar(self, surface: pygame.Surface, w: int, is_emulator: bool) -> int:
        bar_h = 52
        pygame.draw.rect(surface, self.BG_TOPBAR, pygame.Rect(0, 0, w, bar_h))
        pygame.draw.line(surface, self.BORDER, (0, bar_h - 1), (w, bar_h - 1), 1)

        f_brand = self.get_font("DejaVu Sans", 15, True)
        f_nav = self.get_font("DejaVu Sans", 12, True)
        f_badge = self.get_font("DejaVu Sans", 11, True)

        if self.on_return_to_catalog is not None:
            library = pygame.Rect(16, 9, 112, 34)
            pygame.draw.rect(surface, self.BORDER, library, 1, border_radius=7)
            label = f_nav.render("‹  Biblioteca", True, self.TEXT_MAIN)
            surface.blit(label, label.get_rect(center=library.center))
            self.main_hitboxes.append((library, "RETURN_TO_CATALOG", None))
        else:
            label = f_brand.render("SandBox Games", True, self.ACCENT_CYAN)
            surface.blit(label, (16, 16))

        # Botones centrales de navegación: Menú | Telemetría + [⧉] | Ajustes
        nx = 158
        nav_items = [
            ("Sesión", self.VIEW_MENU),
            ("Telemetría", self.VIEW_TELEMETRY),
            ("Ajustes", self.VIEW_SETTINGS),
        ]
        for lbl, view_id in nav_items:
            active = (self.active_view == view_id)
            ts = f_nav.render(lbl, True, (255, 255, 255) if active else self.TEXT_SUB)
            bw = ts.get_width() + 24
            br = pygame.Rect(nx, 9, bw, 34)
            pygame.draw.rect(surface, self.ACCENT_BLUE if active else self.CARD_BG, br, border_radius=7)
            pygame.draw.rect(
                surface,
                self.ACCENT_CYAN if active else self.BORDER,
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
            st_txt = "● TCP conectado"
            st_bg, st_fg = (18, 68, 50), (110, 245, 175)
        else:
            st_txt = "◌ TCP sin conexión"
            st_bg, st_fg = (68, 52, 20), self.ACCENT_AMBER

        st_s = f_badge.render(st_txt, True, st_fg)
        st_w = st_s.get_width() + 20
        if w - st_w - 14 > nx + 6:
            st_r = pygame.Rect(w - st_w - 14, 11, st_w, 30)
            pygame.draw.rect(surface, st_bg, st_r, border_radius=15)
            pygame.draw.rect(surface, st_fg, st_r, 1, border_radius=15)
            surface.blit(st_s, (st_r.centerx - st_s.get_width() // 2, st_r.centery - st_s.get_height() // 2))

        return bar_h + 10


    # VISTA 1: MENÚ DE INICIO DE JUEGO Y CONTROL DE SESIÓN

    def _render_start_menu_view(
        self, surface: pygame.Surface, w: int, y_start: int
    ) -> None:
        pad = 24
        title = self.get_font("DejaVu Sans", 26, True)
        heading = self.get_font("DejaVu Sans", 15, True)
        body = self.get_font("DejaVu Sans", 13, False)
        small = self.get_font("DejaVu Sans", 11, False)
        mono = self.get_font("DejaVu Sans Mono", 13, True)

        def write(label, point, font=body, color=self.TEXT_SUB):
            surface.blit(font.render(label, True, color), point)

        def panel(rect):
            pygame.draw.rect(surface, self.CARD_BG, rect, border_radius=10)
            pygame.draw.rect(surface, self.BORDER, rect, 1, border_radius=10)

        def button(label, rect, action, payload=None, *, primary=False, selected=False):
            if primary:
                fill, ink = self.ACCENT_CYAN, self.BG_ROOT
            elif selected:
                fill, ink = self.CARD_ELEV, self.ACCENT_CYAN
            else:
                fill, ink = self.CARD_BG, self.TEXT_MAIN
            pygame.draw.rect(surface, fill, rect, border_radius=7)
            if not primary:
                pygame.draw.rect(surface, self.ACCENT_CYAN if selected else self.BORDER, rect, 1, border_radius=7)
            label_image = body.render(label, True, ink)
            surface.blit(label_image, label_image.get_rect(center=rect.center))
            self.main_hitboxes.append((rect, action, payload))

        game = self.game
        states = {
            game.STATE_WELCOME: ("Lista para iniciar", self.TEXT_SUB),
            game.STATE_PREPARE_FLAT: (f"Ronda {game.round_number} · Nivelando arena", self.ACCENT_AMBER),
            game.STATE_ROUND_ACTIVE: (f"Ronda {game.round_number} en curso", self.ACCENT_EMERALD),
            game.STATE_ROUND_WON: (f"Ronda {game.round_number} superada", self.ACCENT_EMERALD),
            game.STATE_GAME_OVER: ("Sesión finalizada", self.TEXT_SUB),
        }
        state_label, state_color = states.get(game.state, (game.state, self.TEXT_SUB))
        write("Rehabilitación por cuadrantes", (pad, y_start + 12), title, self.TEXT_MAIN)
        write(state_label, (pad, y_start + 49), body, state_color)
        profile = game.config_mgr.active_file
        if game.is_match_started:
            details = f"{game.score} pts · {game.metrics.session.rounds_completed} rondas superadas"
        else:
            details = f"Perfil {profile}"
        d_image = body.render(details, True, self.TEXT_SUB)
        surface.blit(d_image, (w - pad - d_image.get_width(), y_start + 49))

        y = y_start + 86
        content_width = w - 2 * pad - 16
        left_width = int(content_width * 0.57)
        left = pygame.Rect(pad, y, left_width, 294)
        right = pygame.Rect(left.right + 16, y, content_width - left_width, 294)
        panel(left)
        panel(right)

        lx, rx = left.x + 16, right.x + 16
        write("Actividad", (lx, y + 15), heading, self.TEXT_MAIN)
        modes = (
            ("PROGRESSIVE", "Progresión completa"),
            ("GRID_ONLY", "Cuadrículas"),
            ("BOSS_SHAPE", "Figuras concéntricas"),
            ("WINDING_PATH", "Caminos libres"),
        )
        current = getattr(game, "session_mode", "PROGRESSIVE")
        cell = (left.width - 40) // 2
        for index, (mode, label) in enumerate(modes):
            row, col = divmod(index, 2)
            rect = pygame.Rect(lx + col * (cell + 8), y + 42 + row * 42, cell, 34)
            button(label, rect, "SET_SESSION_MODE", mode, selected=current == mode)

        write("ID del paciente", (lx, y + 139), body, self.TEXT_MAIN)
        field = pygame.Rect(lx, y + 162, left.width - 133, 36)
        pygame.draw.rect(surface, self.BG_ROOT, field, border_radius=7)
        pygame.draw.rect(surface, self.ACCENT_CYAN if self.editing_patient else self.BORDER, field, 1, border_radius=7)
        patient = self.patient_buffer + "|" if self.editing_patient else game.metrics.patient_id
        prior_clip = surface.get_clip()
        surface.set_clip(field.inflate(-14, -4))
        write(patient, (field.x + 8, field.y + 9), mono, self.TEXT_MAIN)
        surface.set_clip(prior_clip)
        self.main_hitboxes.append((field, "EDIT_PATIENT", None))
        button("Exportar", pygame.Rect(field.right + 8, field.y, 93, field.height), "EXPORT_METRICS")

        idle = not game.is_match_started or game.state == game.STATE_GAME_OVER
        cta = "Iniciar sesión" if idle else "Reiniciar"
        button(cta, pygame.Rect(lx, y + 228, 127, 39), "START_MATCH", primary=True)
        if not idle:
            button("Finalizar", pygame.Rect(lx + 135, y + 228, 90, 39), "END_SESSION")
            if game.state == game.STATE_PREPARE_FLAT:
                button("Omitir nivelación", pygame.Rect(lx + 233, y + 228, 125, 39), "SKIP_FLATTEN")

        write("Conexión y pantalla", (rx, y + 15), heading, self.TEXT_MAIN)
        col_width = (right.width - 40) // 2
        emulated = self.input_mode_name == "EMULATOR"
        button("Kinect", pygame.Rect(rx, y + 42, col_width, 34), "SWITCH_INPUT_MODE", "TCP", selected=not emulated)
        button("Ratón", pygame.Rect(rx + col_width + 8, y + 42, col_width, 34), "SWITCH_INPUT_MODE", "EMULATOR", selected=emulated)
        connection = "Entrada con ratón" if emulated else ("Motor TCP conectado" if self.tcp_connected else "Esperando conexión TCP")
        color = self.TEXT_SUB if emulated else self.ACCENT_EMERALD if self.tcp_connected else self.ACCENT_AMBER
        write(connection, (rx, y + 85), small, color)

        local = self.local_proj_window_open
        write("Vista de proyección local", (rx, y + 126), body, self.TEXT_MAIN)
        button(
            "Ocultar vista local" if local else "Mostrar vista local",
            pygame.Rect(rx, y + 151, right.width - 32, 35),
            "TOGGLE_PROJ_WINDOW",
        )
        write("Para pruebas; el proyector físico usa Magic Sand.", (rx, y + 194), small)
        pygame.draw.line(surface, self.BORDER, (rx, y + 221), (right.right - 16, y + 221))
        if self.input_mode_name == "TCP":
            button("Nuevo cero de arena", pygame.Rect(rx, y + 232, right.width - 32, 35), "CAPTURE_SAND_ZERO")
        else:
            button("Aplanar arena", pygame.Rect(rx, y + 232, right.width - 32, 35), "RESET_SAND")

        qy = left.bottom + 22
        write("Probar actividad", (pad, qy), heading, self.TEXT_MAIN)
        for index, (label, mode) in enumerate((("Cuadrícula", "NONE"), ("Figura", "BOSS_SHAPE"), ("Camino", "WINDING_PATH"))):
            button(label, pygame.Rect(pad + index * 119, qy + 28, 111, 33), "TRIGGER_SPECIAL", mode)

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


    # VISTA 3: AJUSTES (DIFICULTAD, AVANZADO, PERFILES .ENV Y SEMILLA)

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
            ("3. Semilla y pantalla", self.SETTINGS_SEED),
            ("4. Calibración de arena", self.SETTINGS_SAND),
        ]
        sw = (w - pad * 2 - 8 * (len(sub_tabs) - 1)) // len(sub_tabs)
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
        elif self.settings_subtab == self.SETTINGS_SAND:
            self._render_sand_reference(surface, w, pad, y, f_sec, f_body, f_mono)
        else:
            self._render_seed_and_system_settings(surface, w, h, pad, y, f_sec, f_body, f_mono)

    def _render_sand_reference(self, surface, w, pad, y, f_sec, f_body, f_mono) -> None:
        card = pygame.Rect(pad, y, w - 2 * pad, 190)
        pygame.draw.rect(surface, self.CARD_BG, card, border_radius=8)
        pygame.draw.rect(surface, self.BORDER, card, 1, border_radius=8)
        x = card.x + 14
        surface.blit(f_sec.render("Altura cero del juego", True, self.ACCENT_CYAN), (x, y + 14))
        provider = self.game.provider
        if self.input_mode_name != "TCP" or not hasattr(provider, "reference_mm"):
            surface.blit(f_body.render("Disponible al usar el sensor por TCP.", True, self.TEXT_SUB),
                         (x, y + 42))
            return

        surface.blit(f_mono.render(f"Referencia TCP: {provider.reference_mm:+.1f} mm", True, self.TEXT_MAIN),
                     (x, y + 42))
        surface.blit(f_body.render("Nivela la arena y marca su altura actual como 0 mm.", True, self.TEXT_SUB),
                     (x, y + 68))

        def button(label, left, top, width, action, value=None, active=True):
            rect = pygame.Rect(left, top, width, 30)
            pygame.draw.rect(surface, self.CARD_ELEV if active else self.CARD_BG, rect, border_radius=5)
            pygame.draw.rect(surface, self.BORDER, rect, 1, border_radius=5)
            text = f_body.render(label, True, self.TEXT_MAIN if active else self.TEXT_MUTED)
            surface.blit(text, text.get_rect(center=rect.center))
            if active:
                self.main_hitboxes.append((rect, action, value))

        button("Nuevo cero", x, y + 96, 112, "CAPTURE_SAND_ZERO", active=self.tcp_connected)
        button("Usar cero de C++", x + 120, y + 96, 132, "RESET_SAND_ZERO")
        for index, step in enumerate((-10, -1, 1, 10)):
            button(f"{step:+d} mm", x + index * 64, y + 138, 58, "STEP_SAND_ZERO", step)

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


    # MODAL DE CONFIRMACIÓN DE REINICIO AL CAMBIAR LA SEMILLA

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

        if self.active_view != self.VIEW_MENU:
            return
        foot = "Espacio  Iniciar / nivelar     T  Telemetría     P  Vista local     R  Aplanar"
        fs = f_small.render(foot, True, self.TEXT_MUTED)
        surface.blit(fs, (w // 2 - fs.get_width() // 2, h - 20))


    # MANEJO DE CLICS Y TECLADO (VENTANA PRINCIPAL + VENTANA POP-UP)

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
        if action == "RETURN_TO_CATALOG" and self.on_return_to_catalog is not None:
            self.on_return_to_catalog()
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
        if action in ("CAPTURE_SAND_ZERO", "RESET_SAND_ZERO", "STEP_SAND_ZERO"):
            provider = self.game.provider
            try:
                if action == "CAPTURE_SAND_ZERO":
                    reference = provider.capture_reference_mm()
                else:
                    reference = 0.0 if action == "RESET_SAND_ZERO" else provider.reference_mm + float(payload)
                    provider.set_reference_mm(reference)
                    reference = provider.reference_mm
                self.game.hold_elapsed = 0.0
                self.game.show_toast(f"Referencia de arena: {reference:+.1f} mm")
            except ValueError as error:
                self.game.show_toast(str(error))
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

        # Modal de confirmación de cambio de semilla tiene prioridad absoluta
        if self.pending_seed_modal is not None:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.confirm_pending_seed_change()
            elif event.key == pygame.K_ESCAPE:
                self.cancel_pending_seed_change()
            return True

        # Edición de semilla personalizada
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

        # Edición de ID del paciente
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

        # Atajos globales cuando no hay campos de texto activos
        if not self.game.saving_new_env and self.game.editing_field is None:
            if event.key == pygame.K_t:
                self._dispatch_action("TOGGLE_TELEMETRY_POPUP", None)
                return True
            if event.key == pygame.K_p:
                self._dispatch_action("TOGGLE_PROJ_WINDOW", None)
                return True

        return False
