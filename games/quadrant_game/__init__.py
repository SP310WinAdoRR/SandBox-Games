"""
Módulo del juego de rehabilitación por cuadrantes ('quadrant_game').

Recibe sus dependencias de entrada y salida a través de la función de fábrica 'create_game(...)'.
"""
from __future__ import annotations
import os
from typing import Any
from core.contracts import ISandInputPort, IProjectionOutputPort, ISandboxGame
from core.procedural_seed import GenerativeSeed
from .config_manager import ConfigManager
from .game import QuadrantTherapyGame
from .layered_game import LayeredQuadrantTherapyGame
from .procedural_generator import ProceduralShapeGenerator
from .shape_factory import (
    CompositeTherapeuticShape,
    TherapeuticShapeFactory,
    TherapeuticPathFactory,
)


def create_game(
    input_port: ISandInputPort,
    output_port: IProjectionOutputPort,
    patient_id: str = "PACIENTE_01",
    env_file: str = "default.env",
    seed: GenerativeSeed | str | int | None = None,
    **kwargs: Any,
) -> ISandboxGame:
    """
    Fábrica del juego terapéutico.
    Retorna una instancia de 'LayeredQuadrantTherapyGame' que hereda directamente
    los dos modos del motor:
      - Modo 1: Cuadrículas ('QuadrantTherapyGame' aislado)
      - Modo 2: Capas Rasterizadas ('LayeredRendererMixin')
    """
    game_dir = os.path.dirname(os.path.abspath(__file__))
    configs_dir = os.environ.get("SANDBOX_GAMES_CONFIGS_DIR") or os.path.join(game_dir, "configs")
    config_mgr = ConfigManager(configs_dir=configs_dir)
    config_mgr.load_env(env_file)
    cfg = config_mgr.config

    output_port.reconfigure_endpoint(cfg.OSC_HOST, cfg.OSC_TX_PORT)

    return LayeredQuadrantTherapyGame(
        input_port=input_port,
        output_port=output_port,
        config_mgr=config_mgr,
        patient_id=patient_id,
        session_seed=seed,
    )


__all__ = [
    "QuadrantTherapyGame",
    "LayeredQuadrantTherapyGame",
    "ConfigManager",
    "ProceduralShapeGenerator",
    "CompositeTherapeuticShape",
    "TherapeuticShapeFactory",
    "TherapeuticPathFactory",
    "create_game",
]
