"""
Núcleo de infraestructura de SandBox-Games:
Contratos de Inyección de Dependencias, Adaptadores de Red (UDP/OSC), Runtime de Pygame
y Módulo de Semillas Procedurales y Wrappers.
"""
from core.contracts import ISandInputPort, IProjectionOutputPort, ISandboxGame
from core.procedural_seed import (
    GenerativeSeed,
    RoundLevelSpec,
    ProceduralGameWrapper,
    wrap_with_procedural_seed,
)

__all__ = [
    "ISandInputPort",
    "IProjectionOutputPort",
    "ISandboxGame",
    "GenerativeSeed",
    "RoundLevelSpec",
    "ProceduralGameWrapper",
    "wrap_with_procedural_seed",
]
