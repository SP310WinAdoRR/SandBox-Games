#!/usr/bin/env python3
"""
Punto de Entrada Principal (Composition Root) del sistema SandBox Games.

Responsabilidades:
  1. Parsear los argumentos de línea de comandos (modo de juego, paciente, semilla, red OSC y geometría de ventana).
  2. Instanciar los adaptadores de transmisión y recepción de red ('core.network'):
     - 'OSCSandInputAdapter' (escucha de alturas en puerto 7000 UDP).
     - 'OSCProjectionOutputAdapter' (emisión de comandos gráficos en puerto 7001 UDP).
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

from core.network import OSCSandInputAdapter, OSCProjectionOutputAdapter
from core.procedural_seed import GenerativeSeed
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

    parser = argparse.ArgumentParser(description="SandBox Games — Lanzador modular con soporte de Cuadrículas y Capas")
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
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Dirección IP del motor Magic Sand (C++)")
    parser.add_argument("--rx-port", type=int, default=7000, help="Puerto UDP de recepción de datos de altura (por defecto: 7000)")
    parser.add_argument("--tx-port", type=int, default=7001, help="Puerto UDP de transmisión de comandos gráficos (por defecto: 7001)")
    parser.add_argument("--width", type=int, default=780, help="Ancho de la ventana de consola/telemetría")
    parser.add_argument("--height", type=int, default=720, help="Alto de la ventana de consola/telemetría")
    args = parser.parse_args()

    # 1. Ejecutar cuadro emergente de selección o generación aleatoria de semilla antes de abrir el juego
    seed = prompt_seed_dialog(args.seed)

    # 2. Crear puertos de recepción (RX) y transmisión (TX)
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

        # 3. Iniciar el runner de la aplicación
        runner = PygameApplicationRunner(
            game=game,
            insp_width=args.width,
            insp_height=args.height,
        )
        runner.run()
    finally:
        input_port.close()


if __name__ == "__main__":
    main()
