#!/usr/bin/env python3
"""
Módulo de pruebas y emulación interactiva mediante ratón.

Permite ejecutar los juegos desacoplados del hardware físico mediante la inyección
de 'EmulatorSandInputAdapter' en lugar de la conexión OSC.
"""
from __future__ import annotations
import argparse
import os
import sys
import pygame

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.contracts import ISandInputPort
from core.layers import ContinuousSandMap
from core.network import OSCProjectionOutputAdapter
from core.procedural_seed import GenerativeSeed
from core.runtime.pygame_runner import (
    list_available_games,
    load_game_plugin,
    prompt_seed_dialog,
    windowpos_centered_display,
)


class EmulatorSandInputAdapter(ISandInputPort):
    """
    Implementación de 'ISandInputPort' controlada por el ratón para pruebas locales y desarrollo.

    Opera en dos modos sincronizados con los dos modos del motor:
      - Modo 1 (Cuadrículas): 'modify_cell' modifica celdas individuales de 'self.heights'.
      - Modo 2 (Capas Rasterizadas): 'apply_brush' esculpe continuamente sobre el
        mapa continuo 2D ('self.sand_map': ContinuousSandMap) sin emplear grillas.
    """
    def __init__(self, cols: int = 2, rows: int = 2):
        """
        Inicializa el adaptador con dimensiones de cuadrícula iniciales y alturas en cero.

        Args:
            cols (int): Número inicial de columnas.
            rows (int): Número inicial de filas.
        """
        self.cols = cols
        self.rows = rows
        self.heights = [0.0] * (cols * rows)
        self.sand_map: ContinuousSandMap | None = None

    def bind_sand_map(self, sand_map: ContinuousSandMap) -> None:
        """
        Enlaza la instancia de 'ContinuousSandMap' para permitir esculpido continuo con pincel radial.

        Args:
            sand_map (ContinuousSandMap): Objeto que gestiona el mapa continuo de arena en 2D.
        """
        self.sand_map = sand_map

    def set_grid_size(self, cols: int, rows: int) -> None:
        """
        Redimensiona el vector de alturas discretas preservando un estado nivelado inicial.

        Args:
            cols (int): Nueva cantidad de columnas (>= 1).
            rows (int): Nueva cantidad de filas (>= 1).
        """
        self.cols = max(1, int(cols))
        self.rows = max(1, int(rows))
        self.heights = [0.0] * (self.cols * self.rows)

    def get_heights(self) -> list[float]:
        """
        Retorna una copia superficial de las alturas actuales de la cuadrícula en mm.

        Returns:
            list[float]: Lista de elevaciones en milímetros (longitud cols * rows).
        """
        expected = self.cols * self.rows
        if len(self.heights) != expected:
            self.heights = [0.0] * expected
        return list(self.heights)

    def modify_cell(self, index: int, delta_mm: float) -> None:
        """
        Modifica la altura de una celda cuadrangular específica, aplicando límites de seguridad [-80, 120] mm.

        Args:
            index (int): Índice ordinal de la celda objetivo.
            delta_mm (float): Variación de altura a aplicar en milímetros.
        """
        if 0 <= index < len(self.heights):
            self.heights[index] = max(-80.0, min(120.0, self.heights[index] + delta_mm))

    def apply_brush(self, norm_x: float, norm_y: float, norm_radius: float, delta_mm: float) -> None:
        """
        Esculpe con el pincel circular directamente sobre el Mapa Continuo 2D de Arena
        ('ContinuousSandMap') para la evaluación por Capas Rasterizadas.

        Args:
            norm_x (float): Coordenada horizontal normalizada del centro del pincel [0.0..1.0].
            norm_y (float): Coordenada vertical normalizada del centro del pincel [0.0..1.0].
            norm_radius (float): Radio normalizado de influencia del pincel.
            delta_mm (float): Variación de altura en milímetros a aplicar con decaimiento cuadrático.
        """
        if self.sand_map is not None:
            self.sand_map.apply_brush(norm_x, norm_y, norm_radius, delta_mm)

    def reset(self) -> None:
        """
        Restablece a cero todas las alturas discretas y el mapa continuo de arena enlazado.
        """
        self.heights = [0.0] * (self.cols * self.rows)
        if self.sand_map is not None:
            self.sand_map.reset()


def _resolve_normalized_coords(
    active_window: pygame.Window,
    proj_window: pygame.Window,
    insp_window: pygame.Window,
    game: object,
    mx: int,
    my: int,
) -> tuple[float, float] | None:
    """
    Convierte la posición del cursor (mx, my) en coordenadas normalizadas (0..1, 0..1)
    tanto si el usuario interactúa sobre la ventana de Proyección como sobre el lienzo
    del Sensor de Telemetría en la ventana del Inspector.

    Args:
        active_window (pygame.Window): Ventana de Pygame donde ocurrió el evento del ratón.
        proj_window (pygame.Window): Instancia de la ventana de proyección.
        insp_window (pygame.Window): Instancia de la ventana del inspector/telemetría.
        game (object): Instancia del juego en ejecución para verificar pestaña y rectángulos de interfaz.
        mx (int): Posición horizontal del cursor en píxeles de ventana.
        my (int): Posición vertical del cursor en píxeles de ventana.

    Returns:
        tuple[float, float] | None: Tupla (norm_x, norm_y) con valores normalizados [0.0..1.0],
        o None si las coordenadas caen fuera de las superficies interactivas válidas.
    """
    if active_window == proj_window:
        pw, ph = proj_window.size
        if pw > 0 and ph > 0 and 0 <= mx < pw and 0 <= my < ph:
            return (mx / float(pw), my / float(ph))
    elif active_window == insp_window:
        if getattr(game, "inspector_tab", "MONITOR") == "MONITOR":
            t_rect = getattr(game, "telemetry_map_rect", None)
            if t_rect is not None and t_rect.width > 0 and t_rect.height > 0 and t_rect.collidepoint(mx, my):
                return (
                    (mx - t_rect.x) / float(t_rect.width),
                    (my - t_rect.y) / float(t_rect.height),
                )
    return None


def main() -> None:
    """
    Función de arranque del emulador gráfico interactivo.

    Configura el entorno de doble ventana (Inspector y Proyección simulada), gestiona eventos de
    ratón (clic izquierdo para elevar, derecho para excavar, rueda o corchetes para tamaño de pincel)
    y ejecuta el bucle a 60 FPS sin requerir hardware físico de captura ni proyección real.
    """
    games_root = os.path.join(ROOT_DIR, "games")
    available = list_available_games(games_root)

    parser = argparse.ArgumentParser(description="Emulador interactivo con Modo Cuadrículas (clic) y Modo Capas (pincel)")
    parser.add_argument("--game", type=str, default="quadrant_game", choices=available if available else ["quadrant_game"])
    parser.add_argument("--patient", type=str, default="TEST_EMULADOR")
    parser.add_argument("--env", type=str, default="default.env")
    parser.add_argument("--seed", type=str, default=None, help="Semilla generativa procedural para niveles reproducibles")
    parser.add_argument("--special", type=str, default=None, choices=["BOSS_SHAPE", "WINDING_PATH"], help="Iniciar directamente en un nivel especial en Modo Capas")
    parser.add_argument("--insp-width", type=int, default=780)
    parser.add_argument("--insp-height", type=int, default=720)
    parser.add_argument("--proj-width", type=int, default=960)
    parser.add_argument("--proj-height", type=int, default=720)
    args = parser.parse_args()

    # Ejecutar cuadro emergente de selección o generación aleatoria de semilla antes de abrir el juego
    seed = prompt_seed_dialog(args.seed)

    input_port = EmulatorSandInputAdapter()
    output_port = OSCProjectionOutputAdapter()

    game = load_game_plugin(
        game_name=args.game,
        input_port=input_port,
        output_port=output_port,
        patient_id=args.patient,
        env_file=args.env,
        seed=seed,
    )

    if args.special and hasattr(game, "trigger_special_round"):
        game.trigger_special_round(args.special)

    pygame.init()
    pygame.font.init()

    desktop_sizes = pygame.display.get_desktop_sizes()
    if len(desktop_sizes) >= 2:
        insp_window = pygame.Window(
            f"[EMULADOR] {game.title}",
            size=(args.insp_width, args.insp_height),
            position=windowpos_centered_display(0),
            resizable=True,
        )
        proj_w, proj_h = desktop_sizes[1]
        proj_window = pygame.Window(
            f"[EMULADOR] Proyección Simulada — {args.game} [Semilla: {seed.seed_str}]",
            size=(proj_w, proj_h),
            position=windowpos_centered_display(1),
            borderless=True,
        )
    else:
        insp_window = pygame.Window(
            f"[EMULADOR] {game.title}",
            size=(args.insp_width, args.insp_height),
            position=(20, 50),
            resizable=True,
        )
        proj_window = pygame.Window(
            f"[EMULADOR] Proyección Simulada — {args.game} [Semilla: {seed.seed_str}]",
            size=(args.proj_width, args.proj_height),
            position=(20 + args.insp_width + 20, 50),
            resizable=True,
        )

    clock = pygame.time.Clock()
    left_down = False
    right_down = False
    mouse_pos = (0, 0)
    active_window = proj_window
    brush_radius_norm = 0.095  # Radio normalizado del pincel de arena en Modo Capas

    running = True
    try:
        while running:
            dt = clock.tick(60) / 1000.0

            for event in pygame.event.get():
                if event.type in (pygame.QUIT, pygame.WINDOWCLOSE):
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE and game.can_exit_on_escape():
                        running = False
                    elif event.key == pygame.K_LEFTBRACKET:
                        brush_radius_norm = max(0.035, brush_radius_norm - 0.015)
                    elif event.key == pygame.K_RIGHTBRACKET:
                        brush_radius_norm = min(0.25, brush_radius_norm + 0.015)
                    else:
                        game.handle_key_event(event)
                elif event.type == pygame.MOUSEWHEEL:
                    brush_radius_norm = max(0.035, min(0.25, brush_radius_norm + event.y * 0.012))
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    if getattr(event, "window", None) is not None:
                        active_window = event.window
                    mouse_pos = event.pos

                    if active_window == insp_window and event.button == 1:
                        if game.handle_inspector_click(event.pos[0], event.pos[1]):
                            continue

                    if event.button == 1:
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

            norm_coords = _resolve_normalized_coords(active_window, proj_window, insp_window, game, mouse_pos[0], mouse_pos[1])
            is_layers_mode = getattr(game, "render_mode", "GRID") == "LAYERS"
            active_btn = 1 if left_down else (3 if right_down else 0)

            if norm_coords is not None:
                nx, ny = norm_coords
                base_rate = float(getattr(getattr(game, "config_mgr", None), "config", None).EMULATOR_RATE_MM_S if hasattr(game, "config_mgr") else 55.0)
                if is_layers_mode:
                    # En Modo 2 (Capas): mostrar el cursor del pincel y esculpir en el mapa continuo
                    game.brush_cursor = (nx, ny, brush_radius_norm, active_btn)
                    if left_down or right_down:
                        delta_mm = (base_rate * 1.35) * dt
                        input_port.apply_brush(nx, ny, brush_radius_norm, +delta_mm if left_down else -delta_mm)
                else:
                    # En Modo 1 (Cuadrículas): funcionamiento clásico aislado por cuadrante
                    game.brush_cursor = None
                    cols, rows = game.grid_shape
                    if (left_down or right_down) and cols > 0 and rows > 0:
                        c = min(cols - 1, max(0, int(nx * cols)))
                        r = min(rows - 1, max(0, int(ny * rows)))
                        target_idx = int(r * cols + c)
                        delta_mm = base_rate * dt
                        input_port.modify_cell(target_idx, +delta_mm if left_down else -delta_mm)
            else:
                if hasattr(game, "brush_cursor"):
                    game.brush_cursor = None

            game.update(dt)

            insp_surf = insp_window.get_surface()
            game.render_inspector(insp_surf, is_emulator=True)
            insp_window.flip()

            proj_surf = proj_window.get_surface()
            game.render_projection(proj_surf)
            proj_window.flip()
    finally:
        game.shutdown()
        pygame.quit()


if __name__ == "__main__":
    main()
