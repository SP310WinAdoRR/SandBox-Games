#!/usr/bin/env python3
"""
Punto de Entrada Principal (Composition Root) del sistema SandBox Games.

Características:
  - Arranca directamente en el Menú de Inicio Real sin popups bloqueantes previos.
  - Ejecuta por defecto una semilla aleatoria silenciosa en segundo plano (personalizable
    en Ajustes con confirmación de reinicio si ya hay una partida iniciada).
  - Abre por defecto la vista de proyección del juego en el segundo monitor (Monitor 1)
    además de sincronizar con el puente TCP HAL ':7000' cuando está activo.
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
    EmulatorSandInputAdapter,
    PygameApplicationRunner,
    list_available_games,
    load_game_plugin,
)


def main() -> None:
    games_root = os.path.join(ROOT_DIR, "games")
    available = list_available_games(games_root)

    parser = argparse.ArgumentParser(description="SandBox Games — Plataforma de Rehabilitación Psicomotriz AR")
    parser.add_argument(
        "--game",
        type=str,
        default="quadrant_game",
        choices=available if available else ["quadrant_game"],
        help="Nombre del paquete de juego dentro de games/",
    )
    parser.add_argument("--patient", type=str, default="PACIENTE_01", help="Identificador clínico inicial del paciente")
    parser.add_argument("--env", type=str, default="default.env", help="Archivo .env inicial de configuración")
    parser.add_argument("--seed", type=str, default=None, help="Semilla personalizada opcional (por defecto aleatoria silenciosa)")
    parser.add_argument("--special", type=str, default=None, choices=["BOSS_SHAPE", "WINDING_PATH"], help="Iniciar directamente en ronda especial")
    parser.add_argument(
        "--protocol",
        type=str,
        default="tcp",
        choices=["tcp", "osc", "emulator"],
        help="Modo de comunicación inicial: 'tcp' (por defecto), 'emulator' (ratón) u 'osc'",
    )
    parser.add_argument("--emulator", action="store_true", help="Iniciar inicialmente en modo Emulador de Ratón")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Dirección IP del motor Magic Sand (C++)")
    parser.add_argument("--port", type=int, default=7000, help="Puerto TCP del servidor HAL en C++ (por defecto: 7000)")
    parser.add_argument("--rx-port", type=int, default=7000, help="Puerto UDP RX (solo modo legacy --protocol osc)")
    parser.add_argument("--tx-port", type=int, default=7001, help="Puerto UDP TX (solo modo legacy --protocol osc)")
    parser.add_argument("--proj-width", type=int, default=800, help="Ancho del framebuffer de proyección")
    parser.add_argument("--proj-height", type=int, default=600, help="Alto del framebuffer de proyección")
    parser.add_argument("--proj-fps", type=int, default=30, help="Tasa máxima TX hacia C++ (por defecto: 30 FPS)")
    parser.add_argument(
        "--local-proj-window",
        action="store_true",
        default=True,
        help="Abrir la proyección en el segundo monitor por defecto (activo por defecto)",
    )
    parser.add_argument(
        "--no-local-proj-window",
        action="store_true",
        help="Desactivar la apertura inicial de la ventana local de proyección",
    )
    parser.add_argument("--max-seconds", type=float, default=None, help="Tiempo límite opcional de ejecución")
    parser.add_argument("--width", type=int, default=900, help="Ancho de la ventana del Menú Principal")
    parser.add_argument("--height", type=int, default=740, help="Alto de la ventana del Menú Principal")
    args = parser.parse_args()

    start_in_emulator = args.emulator or (args.protocol == "emulator")
    open_proj_win = False if args.no_local_proj_window else bool(args.local_proj_window)

    tcp_holder: list[SandboxTCPBridge] = []

    def build_tcp_bridge() -> SandboxTCPBridge:
        if not tcp_holder:
            tcp_holder.append(
                SandboxTCPBridge(
                    host=args.host,
                    port=args.port,
                    max_tx_fps=args.proj_fps,
                    preserve_endpoint_on_env_load=True,
                )
            )
        return tcp_holder[0]

    if start_in_emulator:
        input_port = EmulatorSandInputAdapter()
        output_port = OSCProjectionOutputAdapter(host=args.host, port=args.tx_port)
        initial_mode = "EMULATOR"
    elif args.protocol == "tcp":
        bridge = build_tcp_bridge()
        input_port = bridge
        output_port = bridge
        initial_mode = "TCP"
    else:
        input_port = OSCSandInputAdapter(ip=args.host, port=args.rx_port)
        output_port = OSCProjectionOutputAdapter(host=args.host, port=args.tx_port)
        initial_mode = "OSC"

    try:
        # Sin popup de semilla: si args.seed es None, usa semilla aleatoria automática silenciosa
        game = load_game_plugin(
            game_name=args.game,
            input_port=input_port,
            output_port=output_port,
            patient_id=args.patient,
            env_file=args.env,
            seed=args.seed,
        )

        if args.special and hasattr(game, "trigger_special_round"):
            game.trigger_special_round(args.special)

        runner = PygameApplicationRunner(
            game=game,
            output_port=output_port,
            hardware_input_factory=build_tcp_bridge,
            insp_width=args.width,
            insp_height=args.height,
            proj_size=(args.proj_width, args.proj_height),
            open_local_proj_window=open_proj_win,
            initial_input_mode=initial_mode,
            max_seconds=args.max_seconds,
        )
        runner.run()
    finally:
        if hasattr(input_port, "close"):
            input_port.close()
        if output_port is not input_port and hasattr(output_port, "close"):
            output_port.close()
        for tb in tcp_holder:
            if tb is not input_port:
                tb.close()


if __name__ == "__main__":
    main()
