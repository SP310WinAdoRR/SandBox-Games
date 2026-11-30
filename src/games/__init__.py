"""Metadata for the games that ship with SandBox Games."""
from dataclasses import dataclass


@dataclass(frozen=True)
class GameEntry:
    key: str
    title: str
    description: str


GAME_CATALOG = (
    GameEntry(
        "quadrant_game",
        "Rehabilitación por cuadrantes",
        "Ejercicios con cuadrículas, figuras y caminos sobre la arena.",
    ),
)
