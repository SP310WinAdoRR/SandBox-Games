"""
Módulo de Ejecución y Gestión de Ventanas en Pygame ('core.runtime').

Proporciona la infraestructura del bucle principal, gestión de eventos del sistema operativo,
posicionamiento en monitores múltiples mediante SDL2 y carga dinámica de módulos de juego
implementando el contrato 'ISandboxGame'.
"""
from __future__ import annotations
import importlib
import os
import pygame
from core.contracts import ISandInputPort, IProjectionOutputPort, ISandboxGame

# Máscara de bits para la macro SDL_WINDOWPOS_CENTERED_DISPLAY(N)
SDL_WINDOWPOS_CENTERED_MASK = 0x2FFF0000


def windowpos_centered_display(display_index: int) -> tuple[int, int]:
    """
    Calcula las coordenadas de centrado de ventana para un monitor específico mediante SDL2.

    Args:
        display_index (int): Índice del monitor en el sistema (0 = pantalla principal, 1 = proyector/secundaria).

    Returns:
        tuple[int, int]: Coordenadas (x, y) codificadas con la máscara de SDL2.
    """
    pos = SDL_WINDOWPOS_CENTERED_MASK | int(display_index)
    return (pos, pos)


def list_available_games(games_root: str) -> list[str]:
    """
    Inspecciona el directorio 'games/' y lista todos los paquetes de juegos válidos.

    Args:
        games_root (str): Ruta absoluta al directorio de juegos.

    Returns:
        list[str]: Nombres de los subdirectorios que contienen un archivo '__init__.py'.
    """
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
    """
    Carga dinámicamente un módulo de videojuego e instancia su clase principal mediante
    el patrón Fábrica ('create_game'), inyectando los puertos de entrada/salida y metadatos clínicos.

    Args:
        game_name (str): Nombre del subpaquete en 'games/' (ej. 'quadrant_game').
        input_port (ISandInputPort): Adaptador de lectura de alturas de arena.
        output_port (IProjectionOutputPort): Adaptador de emisión de proyección.
        patient_id (str): Identificador clínico del paciente.
        env_file (str): Archivo .env de configuración a cargar.
        seed (object | None): Semilla generativa procedural opcional.

    Returns:
        ISandboxGame: Instancia inicializada del videojuego terapéutico.

    Raises:
        RuntimeError: Si el módulo no expone la función de fábrica 'create_game(...)'.
    """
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
    Ejecuta un cuadro emergente interactivo antes de abrir el juego para que el usuario
    ingrese una semilla personalizada o genere una aleatoriamente.

    Si se especificó una semilla por línea de comandos ('initial_seed' no es None) o si se
    ejecuta en entorno headless ('SDL_VIDEODRIVER=dummy'), retorna directamente la semilla.

    Args:
        initial_seed (str | None): Semilla opcional provista por CLI.

    Returns:
        GenerativeSeed: Instancia de semilla generativa seleccionada para la sesión.
    """
    from core.procedural_seed import GenerativeSeed

    if initial_seed is not None or os.environ.get("SDL_VIDEODRIVER") == "dummy":
        return GenerativeSeed(initial_seed)

    pygame.init()
    pygame.font.init()

    win_w, win_h = 540, 280
    dialog_win = pygame.Window(
        "Semilla Generativa — Magic Sandbox",
        size=(win_w, win_h),
        position=windowpos_centered_display(0),
        resizable=False,
    )
    clock = pygame.time.Clock()

    font_title = pygame.font.SysFont("DejaVu Sans", 19, bold=True)
    font_sub = pygame.font.SysFont("DejaVu Sans", 13)
    font_input = pygame.font.SysFont("DejaVu Sans Mono", 20, bold=True)
    font_btn = pygame.font.SysFont("DejaVu Sans", 14, bold=True)

    seed_text = GenerativeSeed().seed_str
    chosen_seed_str: str | None = None
    running = True

    input_rect = pygame.Rect(32, 102, win_w - 150, 44)
    btn_reroll_rect = pygame.Rect(input_rect.right + 10, 102, win_w - input_rect.right - 42, 44)
    btn_random_start_rect = pygame.Rect(32, 188, (win_w - 78) // 2, 48)
    btn_confirm_rect = pygame.Rect(btn_random_start_rect.right + 14, 188, (win_w - 78) // 2, 48)

    try:
        while running:
            clock.tick(60)
            for event in pygame.event.get():
                if event.type in (pygame.QUIT, pygame.WINDOWCLOSE):
                    chosen_seed_str = seed_text.strip() or None
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        chosen_seed_str = seed_text.strip() or None
                        running = False
                    elif event.key == pygame.K_ESCAPE:
                        chosen_seed_str = seed_text.strip() or None
                        running = False
                    elif event.key == pygame.K_TAB:
                        seed_text = GenerativeSeed().seed_str
                    elif event.key == pygame.K_BACKSPACE:
                        seed_text = seed_text[:-1]
                    else:
                        ch = event.unicode
                        if ch and ch.isprintable() and len(seed_text) < 28:
                            seed_text += ch
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    mx, my = event.pos
                    if btn_reroll_rect.collidepoint(mx, my):
                        seed_text = GenerativeSeed().seed_str
                    elif btn_random_start_rect.collidepoint(mx, my):
                        chosen_seed_str = GenerativeSeed().seed_str
                        running = False
                    elif btn_confirm_rect.collidepoint(mx, my):
                        chosen_seed_str = seed_text.strip() or None
                        running = False

            surf = dialog_win.get_surface()
            surf.fill((14, 20, 30))

            # Marco decorativo exterior
            pygame.draw.rect(surf, (42, 68, 102), pygame.Rect(8, 8, win_w - 16, win_h - 16), 2, border_radius=10)

            # Título y subtítulo
            t_surf = font_title.render("CONFIGURACIÓN DE SEMILLA GENERATIVA", True, (0, 215, 255))
            surf.blit(t_surf, (win_w // 2 - t_surf.get_width() // 2, 24))

            s1_surf = font_sub.render(
                "Escriba una semilla para reproducir niveles o genere una aleatoria:",
                True,
                (195, 212, 232),
            )
            surf.blit(s1_surf, (win_w // 2 - s1_surf.get_width() // 2, 56))

            # Caja de texto de la semilla
            pygame.draw.rect(surf, (24, 34, 50), input_rect, border_radius=7)
            pygame.draw.rect(surf, (0, 200, 245), input_rect, 2, border_radius=7)

            display_txt = seed_text + ("|" if (pygame.time.get_ticks() // 450) % 2 == 0 else "")
            txt_surf = font_input.render(display_txt, True, (255, 240, 150))
            surf.blit(txt_surf, (input_rect.x + 14, input_rect.centery - txt_surf.get_height() // 2))

            # Botón Sortear / Cambiar Semilla [Tab]
            pygame.draw.rect(surf, (52, 72, 105), btn_reroll_rect, border_radius=7)
            pygame.draw.rect(surf, (130, 175, 230), btn_reroll_rect, 1, border_radius=7)
            r_lbl = font_btn.render("Sortear", True, (235, 245, 255))
            surf.blit(r_lbl, (btn_reroll_rect.centerx - r_lbl.get_width() // 2, btn_reroll_rect.centery - r_lbl.get_height() // 2))

            # Nota de ayuda bajo el campo
            hint_surf = font_sub.render(
                "Tip: Si deja el campo vacío se generará una semilla aleatoria automáticamente.",
                True,
                (135, 155, 180),
            )
            surf.blit(hint_surf, (32, 154))

            # Botón 1: Generar Aleatoria e Iniciar
            pygame.draw.rect(surf, (130, 55, 155), btn_random_start_rect, border_radius=8)
            pygame.draw.rect(surf, (215, 155, 245), btn_random_start_rect, 1, border_radius=8)
            b1_lbl = font_btn.render("Semilla Aleatoria", True, (255, 255, 255))
            surf.blit(
                b1_lbl,
                (
                    btn_random_start_rect.centerx - b1_lbl.get_width() // 2,
                    btn_random_start_rect.centery - b1_lbl.get_height() // 2,
                ),
            )

            # Botón 2: Iniciar con esta Semilla [Enter]
            pygame.draw.rect(surf, (0, 145, 105), btn_confirm_rect, border_radius=8)
            pygame.draw.rect(surf, (110, 245, 195), btn_confirm_rect, 2, border_radius=8)
            b2_lbl = font_btn.render("Iniciar Juego [Enter]", True, (255, 255, 255))
            surf.blit(
                b2_lbl,
                (
                    btn_confirm_rect.centerx - b2_lbl.get_width() // 2,
                    btn_confirm_rect.centery - b2_lbl.get_height() // 2,
                ),
            )

            dialog_win.flip()
    finally:
        dialog_win.destroy()

    return GenerativeSeed(chosen_seed_str)


class PygameApplicationRunner:
    """
    Orquestador del ciclo de vida de la aplicación en Pygame.
    
    Administra la creación de la ventana de supervisión, la limitación de tasa de refresco (FPS),
    el despacho de eventos de teclado y ratón, la actualización lógica y la sincronización
    de renderizado de cualquier instancia que cumpla el contrato 'ISandboxGame'.
    """

    def __init__(
        self,
        game: ISandboxGame,
        output_port: IProjectionOutputPort | None = None,
        insp_width: int = 760,
        insp_height: int = 720,
        fps: int = 60,
        proj_size: tuple[int, int] = (800, 600),
        open_local_proj_window: bool = False,
        max_seconds: float | None = None,
    ):
        """
        Inicializa el orquestador de ejecución.

        Args:
            game (ISandboxGame): Instancia del juego a ejecutar.
            output_port (IProjectionOutputPort | None): Puerto de salida hacia el motor C++ para transmisión de frames.
            insp_width (int): Ancho en píxeles de la ventana del supervisor.
            insp_height (int): Alto en píxeles de la ventana del supervisor.
            fps (int): Tasa de cuadros por segundo máxima (por defecto 60).
            proj_size (tuple[int, int]): Dimensiones (ancho, alto) del framebuffer proyectado hacia C++.
            open_local_proj_window (bool): Si es True, abre además una segunda ventana SDL2 local de proyección.
            max_seconds (float | None): Duración máxima opcional en segundos antes de cerrar automáticamente.
        """
        self.game = game
        self.output_port = output_port
        self.insp_width = insp_width
        self.insp_height = insp_height
        self.fps = fps
        self.proj_size = (max(64, int(proj_size[0])), max(64, int(proj_size[1])))
        self.open_local_proj_window = bool(open_local_proj_window)
        self.max_seconds = max_seconds

    def run(self) -> None:
        """
        Ejecuta el bucle principal de la aplicación hasta que se señale el cierre.
        Renderiza tanto la consola clínica como el framebuffer de proyección transmitido a C++.
        """
        import time

        pygame.init()
        pygame.font.init()

        window = pygame.Window(
            f"Magic Sandbox — {self.game.title}",
            size=(self.insp_width, self.insp_height),
            position=windowpos_centered_display(0),
            resizable=True,
        )

        local_proj_win: pygame.Window | None = None
        if self.open_local_proj_window:
            displays = pygame.display.get_desktop_sizes()
            if len(displays) >= 2:
                pw, ph = displays[1]
                local_proj_win = pygame.Window(
                    "Magic Sandbox — Proyección Local",
                    size=(pw, ph),
                    position=windowpos_centered_display(1),
                    borderless=True,
                )
            else:
                local_proj_win = pygame.Window(
                    "Magic Sandbox — Proyección Local",
                    size=self.proj_size,
                    position=(40, 40),
                    resizable=True,
                )

        # Superficie offscreen dedicada para empaquetado y transmisión hacia el motor C++
        offscreen_proj = pygame.Surface(self.proj_size)

        clock = pygame.time.Clock()
        running = True
        start_ts = time.perf_counter()

        try:
            while running:
                dt = clock.tick(self.fps) / 1000.0
                if self.max_seconds is not None and (time.perf_counter() - start_ts) >= self.max_seconds:
                    running = False
                    break

                for event in pygame.event.get():
                    if event.type in (pygame.QUIT, pygame.WINDOWCLOSE):
                        running = False
                    elif event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE and self.game.can_exit_on_escape():
                            running = False
                        else:
                            self.game.handle_key_event(event)
                    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        evt_win = getattr(event, "window", None)
                        if evt_win is None or evt_win == window:
                            self.game.handle_inspector_click(event.pos[0], event.pos[1])

                # 1. Actualización lógica del frame
                self.game.update(dt)

                # 2. Renderizado y transmisión del framebuffer proyectado hacia C++ (Modo 1 y Modo 2)
                if self.output_port is not None:
                    self.game.render_projection(offscreen_proj)
                    self.output_port.send_projection_frame(offscreen_proj)

                if local_proj_win is not None:
                    p_surf = local_proj_win.get_surface()
                    if p_surf.get_size() == self.proj_size and self.output_port is not None:
                        p_surf.blit(offscreen_proj, (0, 0))
                    else:
                        self.game.render_projection(p_surf)
                    local_proj_win.flip()

                # 3. Renderizado de la consola de supervisión clínica
                surf = window.get_surface()
                self.game.render_inspector(surf, is_emulator=False)
                window.flip()
        finally:
            self.game.shutdown()
            if local_proj_win is not None:
                local_proj_win.destroy()
            window.destroy()
            pygame.quit()
