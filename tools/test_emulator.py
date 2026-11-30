#!/usr/bin/env python3
"""
Lanzador directo en Modo Emulador Interactivo ('test_emulator.py').

Comparte exactamente el mismo Menú de Inicio Real, Panel de Telemetría Clínica
(acoplado y Pop-up), Ajustes con Semilla Personalizada y proyección por defecto
en el segundo monitor a través de 'PygameApplicationRunner'.
"""
from __future__ import annotations
import argparse
import os
import sys

ROOT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.network import OSCProjectionOutputAdapter, SandboxTCPBridge
from core.runtime.pygame_runner import (
    EmulatorSandInputAdapter,
    PygameApplicationRunner,
    list_available_games,
    load_game_plugin,
    windowpos_centered_display,
)


def main() -> None:
    games_root = os.path.join(ROOT_DIR, "games")
    available = list_available_games(games_root)

    parser = argparse.ArgumentParser(description="Emulador interactivo unificado de SandBox Games")
    parser.add_argument("--game", type=str, default="quadrant_game", choices=available if available else ["quadrant_game"])
    parser.add_argument("--patient", type=str, default="TEST_EMULADOR")
    parser.add_argument("--env", type=str, default="default.env")
    parser.add_argument("--seed", type=str, default=None, help="Semilla opcional (por defecto aleatoria silenciosa)")
    parser.add_argument("--special", type=str, default=None, choices=["BOSS_SHAPE", "WINDING_PATH"])
    parser.add_argument("--insp-width", type=int, default=900)
    parser.add_argument("--insp-height", type=int, default=740)
    parser.add_argument("--proj-width", type=int, default=960)
    parser.add_argument("--proj-height", type=int, default=720)
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7000)
    parser.add_argument("--max-seconds", type=float, default=None)
    args = parser.parse_args()

    input_port = EmulatorSandInputAdapter()
    output_port = OSCProjectionOutputAdapter()
    tcp_holder: list[SandboxTCPBridge] = []

    def build_tcp_bridge() -> SandboxTCPBridge:
        if not tcp_holder:
            tcp_holder.append(SandboxTCPBridge(host=args.host, port=args.port, preserve_endpoint_on_env_load=True))
        return tcp_holder[0]

    try:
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
            insp_width=args.insp_width,
            insp_height=args.insp_height,
            proj_size=(args.proj_width, args.proj_height),
            open_local_proj_window=True,
            initial_input_mode="EMULATOR",
            max_seconds=args.max_seconds,
        )
        runner.run()
    finally:
        if hasattr(input_port, "close"):
            input_port.close()
        if output_port is not input_port and hasattr(output_port, "close"):
            output_port.close()
        for tb in tcp_holder:
            tb.close()


if __name__ == "__main__":
    main()
