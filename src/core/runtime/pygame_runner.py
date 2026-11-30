"""
Módulo de Ejecución y Gestión Multi-Ventana en Pygame ('core.runtime').

Proporciona:
  1. Posicionamiento determinista en monitores múltiples mediante SDL2 (incluyendo X11/XWayland).
  2. 'EmulatorSandInputAdapter': adaptador interactivo de ratón para Modo 1 (cuadrículas) y
     Modo 2 (mapa continuo 160x120 con pincel radial).
  3. 'PygameApplicationRunner': orquestador unificado con:
     - Ventana Principal (Menú de Inicio Real + Ajustes + Telemetría acoplada) en Monitor 0.
     - Ventana de Proyección del Juego abierta en el **Segundo Monitor por defecto** (Monitor 1
       fullscreen sin bordes cuando hay >= 2 pantallas, o ventana secundaria en 1 pantalla),
       conmutable en vivo ('[P]').
     - Ventana Pop-up independiente y redimensionable para el **Panel de Telemetría Clínica**
       ('[T]' o botón '[⧉ Pop-up]'), acoplable y desacoplable sin reiniciar la sesión.
     - Conmutación en vivo entre Hardware Kinect TCP (':7000') y Emulador de Ratón.
"""
from __future__ import annotations
import importlib
import os
import sys
import time
from typing import Callable
import pygame

from core.contracts import ISandInputPort, IProjectionOutputPort, ISandboxGame
from core.layers import ContinuousSandMap

# Máscara de bits para la macro SDL_WINDOWPOS_CENTERED_DISPLAY(N)
SDL_WINDOWPOS_CENTERED_MASK = 0x2FFF0000


def windowpos_centered_display(display_index: int) -> tuple[int, int]:
    """Calcula coordenadas codificadas SDL2 para centrar una ventana en el monitor 'display_index'."""
    pos = SDL_WINDOWPOS_CENTERED_MASK | int(display_index)
    return (pos, pos)


def init_pygame_multi_monitor_safe() -> None:
    """
    Inicializa Pygame asegurando posicionamiento multi-monitor determinista en Linux.

    En sesiones Linux con servidor X11/XWayland disponible ('DISPLAY' definido) y sin
    'SDL_VIDEODRIVER' forzado explícitamente (p. ej. 'dummy' en tests headless), prioriza el
    backend 'x11' para garantizar que SDL posicione correctamente la proyección en el Monitor 2,
    con fallback inmediato al backend por defecto si X11 no está disponible.
    """
    if (
        sys.platform.startswith("linux")
        and "SDL_VIDEODRIVER" not in os.environ
        and os.environ.get("DISPLAY")
    ):
        os.environ["SDL_VIDEODRIVER"] = "x11"
        try:
            pygame.display.init()
        except pygame.error:
            os.environ.pop("SDL_VIDEODRIVER", None)
            pygame.display.init()
    pygame.init()
    pygame.font.init()


def list_available_games(games_root: str) -> list[str]:
    """Lista todos los subpaquetes válidos dentro de 'games/'."""
    if not os.path.isdir(games_root):
        return []
    result = []
    for entry in sorted(os.listdir(games_root)):
        full = os.path.join(games_root, entry)
        if os.path.isdir(full) and os.path.isfile(os.path.join(full, "__init__.py")):
            result.append(entry)
    return result


def load_game_plugin(
    game_name: str,
    input_port: ISandInputPort,
    output_port: IProjectionOutputPort,
    patient_id: str = "PACIENTE_01",
    env_file: str = "default.env",
    seed: object | None = None,
) -> ISandboxGame:
    """Carga dinámicamente un paquete de juego e invoca su fábrica 'create_game(...)'."""
    module = importlib.import_module(f"games.{game_name}")
    if not hasattr(module, "create_game"):
        raise RuntimeError(
            f"El paquete 'games.{game_name}' debe definir una función fábrica "
            f"'create_game(input_port, output_port, patient_id, env_file, seed) -> ISandboxGame'."
        )
    return module.create_game(
        input_port=input_port,
        output_port=output_port,
        patient_id=patient_id,
        env_file=env_file,
        seed=seed,
    )


def prompt_seed_dialog(initial_seed: str | None = None) -> object:
    """
    Retorna directamente una instancia 'GenerativeSeed' sin mostrar ventanas emergentes bloqueantes.
    Conservada por compatibilidad de API: si 'initial_seed' es None, genera una semilla aleatoria silenciosa.
    """
    from core.procedural_seed import GenerativeSeed
    return GenerativeSeed(initial_seed)


class EmulatorSandInputAdapter(ISandInputPort):
    """
    Adaptador interactivo controlado por ratón para pruebas sin hardware físico:
      - Modo 1 (Cuadrículas): 'modify_cell' altera la elevación de una celda discreta.
      - Modo 2 (Capas Continuas): 'apply_brush' esculpe sobre 'ContinuousSandMap' con perfil radial.
    """

    def __init__(self, cols: int = 2, rows: int = 2):
        self.cols = max(1, int(cols))
        self.rows = max(1, int(rows))
        self.heights = [0.0] * (self.cols * self.rows)
        self.sand_map: ContinuousSandMap | None = None

    def bind_sand_map(self, sand_map: ContinuousSandMap) -> None:
        self.sand_map = sand_map

    def set_grid_size(self, cols: int, rows: int) -> None:
        self.cols = max(1, int(cols))
        self.rows = max(1, int(rows))
        self.heights = [0.0] * (self.cols * self.rows)

    def get_heights(self) -> list[float]:
        expected = self.cols * self.rows
        if len(self.heights) != expected:
            self.heights = [0.0] * expected
        return list(self.heights)

    def modify_cell(self, index: int, delta_mm: float) -> None:
        if 0 <= index < len(self.heights):
            self.heights[index] = max(-80.0, min(120.0, self.heights[index] + delta_mm))

    def apply_brush(self, norm_x: float, norm_y: float, norm_radius: float, delta_mm: float) -> None:
        if self.sand_map is not None:
            self.sand_map.apply_brush(norm_x, norm_y, norm_radius, delta_mm)

    def reset(self) -> None:
        self.heights = [0.0] * (self.cols * self.rows)
        if self.sand_map is not None:
            self.sand_map.reset()

    def close(self) -> None:
        """Cierre sin operación para compatibilidad uniforme con adaptadores de red."""
        pass


class PygameApplicationRunner:
    """
    Orquestador multi-ventana de SandBox Games:
      - Ventana Principal (Menú de Juego + Ajustes + Telemetría integrada).
      - Ventana de Proyección en Monitor 2 por defecto ('open_local_proj_window=True').
      - Ventana Pop-up desacoplable para el Panel de Telemetría Clínica.
    """

    def __init__(
        self,
        game: ISandboxGame,
        output_port: IProjectionOutputPort | None = None,
        hardware_input_factory: Callable[[], ISandInputPort] | None = None,
        insp_width: int = 900,
        insp_height: int = 740,
        fps: int = 60,
        proj_size: tuple[int, int] = (800, 600),
        open_local_proj_window: bool = True,
        initial_input_mode: str = "TCP",
        max_seconds: float | None = None,
        allow_return_to_catalog: bool = False,
    ):
        self.game = game
        self.output_port = output_port
        self.hardware_input_factory = hardware_input_factory
        self.insp_width = max(760, int(insp_width))
        self.insp_height = max(680, int(insp_height))
        self.fps = fps
        self.proj_size = (max(64, int(proj_size[0])), max(64, int(proj_size[1])))
        self.open_local_proj_window = bool(open_local_proj_window)
        self.input_mode = initial_input_mode.upper()
        self.max_seconds = max_seconds
        self.allow_return_to_catalog = allow_return_to_catalog
        self.return_to_catalog = False

        self._hardware_port: ISandInputPort | None = (
            getattr(game, "provider", None) if self.input_mode != "EMULATOR" else None
        )
        self._emulator_port: EmulatorSandInputAdapter | None = (
            getattr(game, "provider", None)
            if isinstance(getattr(game, "provider", None), EmulatorSandInputAdapter)
            else None
        )

        self.main_win: pygame.Window | None = None
        self.local_proj_win: pygame.Window | None = None
        self.telemetry_popup_win: pygame.Window | None = None
        self.brush_radius_norm: float = 0.095

    # ------------------------------------------------------------------
    # GESTIÓN DINÁMICA DE VENTANAS SECUNDARIAS Y FUENTES DE ENTRADA
    # ------------------------------------------------------------------
    def _create_proj_window(self) -> pygame.Window:
        displays = pygame.display.get_desktop_sizes()
        if len(displays) >= 2:
            pw, ph = displays[1]
            return pygame.Window(
                "Magic Sandbox — Proyección en Caja de Arena",
                size=(pw, ph),
                position=windowpos_centered_display(1),
                borderless=True,
            )
        return pygame.Window(
            "Magic Sandbox — Vista de Proyección",
            size=self.proj_size,
            position=(40 + self.insp_width, 50),
            resizable=True,
        )

    def toggle_local_proj_window(self) -> None:
        if self.local_proj_win is not None:
            self.local_proj_win.destroy()
            self.local_proj_win = None
            self.open_local_proj_window = False
            if hasattr(self.game, "show_toast"):
                self.game.show_toast("Ventana de proyección local oculta (libre para calibrar C++)")
        else:
            self.local_proj_win = self._create_proj_window()
            self.open_local_proj_window = True
            if hasattr(self.game, "show_toast"):
                self.game.show_toast("Ventana de proyección abierta en Monitor 2")
        self._sync_shell_flags()

    def toggle_telemetry_popup_window(self) -> None:
        if self.telemetry_popup_win is not None:
            self.telemetry_popup_win.destroy()
            self.telemetry_popup_win = None
            if hasattr(self.game, "show_toast"):
                self.game.show_toast("Panel de Telemetría acoplado al Menú Principal")
        else:
            self.telemetry_popup_win = pygame.Window(
                "Magic Sandbox — Panel de Telemetría Clínica [Pop-up]",
                size=(860, 680),
                position=windowpos_centered_display(0),
                resizable=True,
            )
            if hasattr(self.game, "show_toast"):
                self.game.show_toast("Panel de Telemetría abierto en ventana Pop-up")
        self._sync_shell_flags()

    def switch_input_mode(self, target_mode: str) -> None:
        target = target_mode.upper()
        if target == self.input_mode:
            return

        cols, rows = getattr(self.game, "cols", 2), getattr(self.game, "rows", 2)
        if target == "EMULATOR":
            if self._emulator_port is None:
                self._emulator_port = EmulatorSandInputAdapter(cols=cols, rows=rows)
            else:
                self._emulator_port.set_grid_size(cols, rows)
            if hasattr(self.game, "sand_map"):
                self._emulator_port.bind_sand_map(self.game.sand_map)
            self.game.provider = self._emulator_port
            self.input_mode = "EMULATOR"
            if hasattr(self.game, "show_toast"):
                self.game.show_toast("Entrada cambiada a: Emulador de Ratón")
        else:
            if self._hardware_port is None and self.hardware_input_factory is not None:
                self._hardware_port = self.hardware_input_factory()
            if self._hardware_port is not None:
                self._hardware_port.set_grid_size(cols, rows)
                self.game.provider = self._hardware_port
                self.input_mode = "TCP"
                if hasattr(self.game, "show_toast"):
                    self.game.show_toast("Entrada cambiada a: Hardware Kinect TCP :7000")
        self._sync_shell_flags()

    def _sync_shell_flags(self) -> None:
        shell = getattr(self.game, "ui_shell", None)
        if shell is None:
            return
        shell.telemetry_popup_open = (self.telemetry_popup_win is not None)
        shell.local_proj_window_open = (self.local_proj_win is not None)
        shell.input_mode_name = self.input_mode

        hw = self._hardware_port
        if hw is not None and hasattr(hw, "is_connected"):
            shell.tcp_connected = bool(hw.is_connected)
            shell.tcp_stats = hw.stats if hasattr(hw, "stats") else {}
        elif self.output_port is not None and hasattr(self.output_port, "is_connected"):
            shell.tcp_connected = bool(self.output_port.is_connected)
            shell.tcp_stats = self.output_port.stats if hasattr(self.output_port, "stats") else {}
        else:
            shell.tcp_connected = False
            shell.tcp_stats = {}

    def _resolve_emulator_coords(
        self,
        target_win: pygame.Window | None,
        mx: int,
        my: int,
    ) -> tuple[float, float] | None:
        if target_win is None:
            return None
        if self.local_proj_win is not None and target_win == self.local_proj_win:
            pw, ph = self.local_proj_win.size
            if pw > 0 and ph > 0 and 0 <= mx < pw and 0 <= my < ph:
                return (mx / float(pw), my / float(ph))
        elif self.telemetry_popup_win is not None and target_win == self.telemetry_popup_win:
            shell = getattr(self.game, "ui_shell", None)
            t_rect = getattr(shell, "popup_telemetry_map_rect", None)
            if t_rect is not None and t_rect.width > 0 and t_rect.height > 0 and t_rect.collidepoint(mx, my):
                return ((mx - t_rect.x) / float(t_rect.width), (my - t_rect.y) / float(t_rect.height))
        elif self.main_win is not None and target_win == self.main_win:
            t_rect = getattr(self.game, "telemetry_map_rect", None)
            if t_rect is not None and t_rect.width > 0 and t_rect.height > 0 and t_rect.collidepoint(mx, my):
                return ((mx - t_rect.x) / float(t_rect.width), (my - t_rect.y) / float(t_rect.height))
        return None

    def _draw_emulator_brush_cursor(self, target_win: pygame.Window | None, mx: int, my: int, left_down: bool, right_down: bool) -> None:
        if self.input_mode != "EMULATOR" or getattr(self.game, "render_mode", "GRID") != "LAYERS":
            return
        if target_win is None:
            return
        norm = self._resolve_emulator_coords(target_win, mx, my)
        if norm is None:
            return

        surf = target_win.get_surface()
        if target_win == self.local_proj_win:
            ref_dim = min(surf.get_width(), surf.get_height())
        elif target_win == self.telemetry_popup_win:
            r = getattr(self.game.ui_shell, "popup_telemetry_map_rect", None)
            ref_dim = min(r.width, r.height) if r else 200
        else:
            r = getattr(self.game, "telemetry_map_rect", None)
            ref_dim = min(r.width, r.height) if r else 200

        rad_px = max(6, int(self.brush_radius_norm * ref_dim))
        col = (255, 95, 95) if left_down else ((85, 235, 130) if right_down else (255, 255, 255))
        pygame.draw.circle(surf, col, (mx, my), rad_px, 2)

    # ------------------------------------------------------------------
    # BUCLE PRINCIPAL DE APLICACIÓN
    # ------------------------------------------------------------------
    def _request_catalog(self) -> None:
        self.return_to_catalog = True

    def run(self) -> None:
        init_pygame_multi_monitor_safe()

        self.main_win = pygame.Window(
            f"Magic Sandbox — {self.game.title}",
            size=(self.insp_width, self.insp_height),
            position=windowpos_centered_display(0),
            resizable=True,
        )

        if hasattr(self.main_win, "minimum_size"):
            self.main_win.minimum_size = (760, 680)
        if self.open_local_proj_window:
            self.local_proj_win = self._create_proj_window()

        shell = getattr(self.game, "ui_shell", None)
        if shell is not None:
            shell.on_toggle_telemetry_popup = self.toggle_telemetry_popup_window
            shell.on_toggle_proj_window = self.toggle_local_proj_window
            shell.on_switch_input_mode = self.switch_input_mode
            if self.allow_return_to_catalog:
                shell.on_return_to_catalog = self._request_catalog

        offscreen_proj = pygame.Surface(self.proj_size)
        clock = pygame.time.Clock()
        running = True
        start_ts = time.perf_counter()

        left_down = False
        right_down = False
        mouse_pos = (0, 0)
        active_window: pygame.Window | None = self.main_win

        try:
            while running and not self.return_to_catalog:
                dt = clock.tick(self.fps) / 1000.0
                if self.max_seconds is not None and (time.perf_counter() - start_ts) >= self.max_seconds:
                    running = False
                    break

                self._sync_shell_flags()

                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        running = False
                    elif event.type == pygame.WINDOWCLOSE:
                        evt_win = getattr(event, "window", None)
                        if self.telemetry_popup_win is not None and evt_win == self.telemetry_popup_win:
                            self.toggle_telemetry_popup_window()
                        elif self.local_proj_win is not None and evt_win == self.local_proj_win:
                            self.toggle_local_proj_window()
                        else:
                            running = False
                    elif event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE and self.game.can_exit_on_escape():
                            running = False
                        elif event.key == pygame.K_LEFTBRACKET:
                            self.brush_radius_norm = max(0.035, self.brush_radius_norm - 0.015)
                        elif event.key == pygame.K_RIGHTBRACKET:
                            self.brush_radius_norm = min(0.25, self.brush_radius_norm + 0.015)
                        else:
                            self.game.handle_key_event(event)
                    elif event.type == pygame.MOUSEWHEEL:
                        self.brush_radius_norm = max(0.035, min(0.25, self.brush_radius_norm + event.y * 0.012))
                    elif event.type == pygame.MOUSEBUTTONDOWN:
                        evt_win = getattr(event, "window", None) or self.main_win
                        active_window = evt_win
                        mouse_pos = event.pos

                        if event.button == 1:
                            if evt_win == self.main_win and self.game.handle_inspector_click(event.pos[0], event.pos[1]):
                                continue
                            if (
                                self.telemetry_popup_win is not None
                                and evt_win == self.telemetry_popup_win
                                and hasattr(self.game, "handle_telemetry_popup_click")
                                and self.game.handle_telemetry_popup_click(event.pos[0], event.pos[1])
                            ):
                                continue
                            left_down = True
                        elif event.button == 3:
                            right_down = True
                    elif event.type == pygame.MOUSEBUTTONUP:
                        mouse_pos = event.pos
                        if event.button == 1:
                            left_down = False
                        elif event.button == 3:
                            right_down = False
                    elif event.type == pygame.MOUSEMOTION:
                        if getattr(event, "window", None) is not None:
                            active_window = event.window
                        mouse_pos = event.pos

                # Emulación interactiva por ratón cuando está activo el modo Emulador
                if self.input_mode == "EMULATOR" and (left_down or right_down) and isinstance(self.game.provider, EmulatorSandInputAdapter):
                    norm = self._resolve_emulator_coords(active_window, mouse_pos[0], mouse_pos[1])
                    if norm is not None:
                        rate = self.game.config_mgr.config.EMULATOR_RATE_MM_S
                        delta = (rate * dt if left_down else 0.0) - (rate * dt if right_down else 0.0)
                        if getattr(self.game, "render_mode", "GRID") == "LAYERS":
                            self.game.provider.apply_brush(norm[0], norm[1], self.brush_radius_norm, delta)
                        else:
                            cols, rows = self.game.grid_shape
                            col = min(cols - 1, max(0, int(norm[0] * cols)))
                            row = min(rows - 1, max(0, int(norm[1] * rows)))
                            self.game.provider.modify_cell(row * cols + col, delta)

                # 1. Actualización lógica del juego
                self.game.update(dt)

                # 2. Renderizado y transmisión del framebuffer proyectado hacia C++ (TCP :7000)
                is_emul_flag = (self.input_mode == "EMULATOR")
                if self.output_port is not None:
                    self.game.render_projection(offscreen_proj)
                    self.output_port.send_projection_frame(offscreen_proj)

                # 3. Ventana de Proyección en Monitor 2 (por defecto activa)
                if self.local_proj_win is not None:
                    p_surf = self.local_proj_win.get_surface()
                    if p_surf.get_size() == self.proj_size and self.output_port is not None:
                        p_surf.blit(offscreen_proj, (0, 0))
                    else:
                        self.game.render_projection(p_surf)
                    if active_window == self.local_proj_win:
                        self._draw_emulator_brush_cursor(self.local_proj_win, mouse_pos[0], mouse_pos[1], left_down, right_down)
                    self.local_proj_win.flip()

                # 4. Ventana Principal (Menú de Juego / Telemetría acoplada / Ajustes)
                m_surf = self.main_win.get_surface()
                self.game.render_inspector(m_surf, is_emulator=is_emul_flag)
                if active_window == self.main_win:
                    self._draw_emulator_brush_cursor(self.main_win, mouse_pos[0], mouse_pos[1], left_down, right_down)
                self.main_win.flip()

                # 5. Ventana Pop-up independiente de Telemetría Clínica (si está abierta)
                if self.telemetry_popup_win is not None and hasattr(self.game, "render_telemetry_popup"):
                    t_surf = self.telemetry_popup_win.get_surface()
                    self.game.render_telemetry_popup(t_surf, is_emulator=is_emul_flag)
                    if active_window == self.telemetry_popup_win:
                        self._draw_emulator_brush_cursor(self.telemetry_popup_win, mouse_pos[0], mouse_pos[1], left_down, right_down)
                    self.telemetry_popup_win.flip()

        finally:
            self.game.shutdown()
            if self.telemetry_popup_win is not None:
                self.telemetry_popup_win.destroy()
            if self.local_proj_win is not None:
                self.local_proj_win.destroy()
            if self.main_win is not None:
                self.main_win.destroy()
            if self._hardware_port is not None and self._hardware_port is not getattr(self.game, "provider", None):
                try:
                    self._hardware_port.close()
                except Exception:
                    pass
            pygame.quit()
