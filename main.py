#!/usr/bin/env python3
"""
Punto de Entrada Principal (Composition Root) del sistema SandBox Games.

Responsabilidades:
  1. Parsear los argumentos de línea de comandos (modo de juego, paciente, semilla, protocolo TCP/OSC y geometría).
  2. Instanciar los adaptadores de transmisión y recepción de red ('core.network'):
     - Por defecto ('--protocol tcp'): 'SandboxTCPBridge' bidireccional sobre puerto 7000 TCP
       (matriz continua de alturas 160x120 de entrada + imagen RGBA proyectada comprimida con zlib de salida).
     - Fallback legacy ('--protocol osc'): 'OSCSandInputAdapter' + 'OSCProjectionOutputAdapter' UDP.
  3. Cargar dinámicamente el plugin del juego mediante 'load_game_plugin', inyectando los puertos,
     la configuración de entorno y la semilla generativa procedural ('GenerativeSeed').
  4. Iniciar el bucle de ejecución desacoplado mediante 'PygameApplicationRunner' ('core.runtime').
  5. Garantizar el cierre ordenado de sockets y recursos de red al finalizar la ejecución.
"""
from __future__ import annotations
import argparse
import os
import sys

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.network import OSCSandInputAdapter, OSCProjectionOutputAdapter, SandboxTCPBridge
from core.runtime.pygame_runner import (
    PygameApplicationRunner,
    list_available_games,
    load_game_plugin,
    prompt_seed_dialog,
)


def main() -> None:
    """
    Función de arranque principal que inicializa subsistemas y gestiona el ciclo de vida del juego.
    """
    games_root = os.path.join(ROOT_DIR, "games")
    available = list_available_games(games_root)

    parser = argparse.ArgumentParser(description="SandBox Games — Lanzador modular con puente TCP de Caja Negra")
    parser.add_argument(
        "--game",
        type=str,
        default="quadrant_game",
        choices=available if available else ["quadrant_game"],
        help="Nombre del paquete de juego dentro de la carpeta games/",
    )
    parser.add_argument("--patient", type=str, default="PACIENTE_01", help="Identificador del paciente para el registro clínico")
    parser.add_argument("--env", type=str, default="default.env", help="Archivo .env inicial del juego")
    parser.add_argument("--seed", type=str, default=None, help="Semilla generativa procedural para niveles reproducibles (ej. 777, 'TERAPIA_A')")
    parser.add_argument("--special", type=str, default=None, choices=["BOSS_SHAPE", "WINDING_PATH"], help="Iniciar directamente en un nivel especial por capas")
    parser.add_argument(
        "--protocol",
        type=str,
        default="tcp",
        choices=["tcp", "osc"],
        help="Protocolo de comunicación con el motor C++ (por defecto: 'tcp' de caja negra)",
    )
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Dirección IP del motor Magic Sand (C++)")
    parser.add_argument("--port", type=int, default=7000, help="Puerto TCP del servidor HAL en C++ (por defecto: 7000)")
    parser.add_argument("--rx-port", type=int, default=7000, help="Puerto UDP RX (solo en modo legacy --protocol osc)")
    parser.add_argument("--tx-port", type=int, default=7001, help="Puerto UDP TX (solo en modo legacy --protocol osc)")
    parser.add_argument("--proj-width", type=int, default=800, help="Ancho del framebuffer proyectado hacia C++ (por defecto: 800)")
    parser.add_argument("--proj-height", type=int, default=600, help="Alto del framebuffer proyectado hacia C++ (por defecto: 600)")
    parser.add_argument("--proj-fps", type=int, default=30, help="Tasa máxima de transmisión de imagen hacia C++ (por defecto: 30 FPS)")
    parser.add_argument("--local-proj-window", action="store_true", help="Abrir también una ventana local de proyección SDL2 además del stream TCP")
    parser.add_argument("--max-seconds", type=float, default=None, help="Tiempo límite opcional de ejecución (útil para pruebas automatizadas)")
    parser.add_argument("--width", type=int, default=780, help="Ancho de la ventana de consola/telemetría")
    parser.add_argument("--height", type=int, default=720, help="Alto de la ventana de consola/telemetría")
    args = parser.parse_args()

    # 1. Ejecutar cuadro emergente de selección o generación aleatoria de semilla antes de abrir el juego
    seed = prompt_seed_dialog(args.seed)

    # 2. Crear puertos de recepción (RX) y transmisión (TX)
    if args.protocol == "tcp":
        tcp_bridge = SandboxTCPBridge(
            host=args.host,
            port=args.port,
            max_tx_fps=args.proj_fps,
            preserve_endpoint_on_env_load=True,
        )
        input_port = tcp_bridge
        output_port = tcp_bridge
    else:
        input_port = OSCSandInputAdapter(ip=args.host, port=args.rx_port)
        output_port = OSCProjectionOutputAdapter(host=args.host, port=args.tx_port)

    try:
        # 3. Instanciar el juego con herencia directa de los 2 modos (Cuadrículas + Capas Rasterizadas)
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

        # 4. Iniciar el runner de la aplicación
        runner = PygameApplicationRunner(
            game=game,
            output_port=output_port,
            insp_width=args.width,
            insp_height=args.height,
            proj_size=(args.proj_width, args.proj_height),
            open_local_proj_window=args.local_proj_window,
            max_seconds=args.max_seconds,
        )
        runner.run()
    finally:
        input_port.close()


if __name__ == "__main__":
    main()
