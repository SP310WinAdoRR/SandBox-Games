"""
Orquestador de Generación Procedural de Niveles Especiales ('games.quadrant_game.procedural_generator').

Conecta la semilla generativa determinista con las fábricas de figuras ('TherapeuticShapeFactory')
y caminos sinuosos ('TherapeuticPathFactory') para la producción y renderizado de desafíos
avanzados sobre superficies Pygame.
"""
from __future__ import annotations
import random
from typing import Any
import pygame

from .shape_factory import (
    CompositeTherapeuticShape,
    TherapeuticShapeFactory,
    TherapeuticPathFactory,
    CirclePrimitive,
    StarPrimitive,
    SplinePathPrimitive,
)


class ProceduralShapeGenerator:
    """
    Fachada y orquestador para la generación y renderizado rápido de niveles especiales.
    """

    def __init__(self, width: int = 800, height: int = 600, seed: Any = None):
        """
        Inicializa el generador procedural y sus fábricas dependientes.

        Args:
            width (int): Ancho de resolución del lienzo virtual.
            height (int): Alto de resolución del lienzo virtual.
            seed (Any): Semilla generativa inicial o generador determinista.
        """
        self.width = width
        self.height = height
        self.shape_factory = TherapeuticShapeFactory(screen_w=width, screen_h=height, seed=seed)
        self.path_factory = TherapeuticPathFactory(screen_w=width, screen_h=height, seed=seed)
        self.set_seed(seed)

    def set_seed(self, seed: Any) -> None:
        """
        Actualiza la semilla estocástica en el generador y en las factorías delegadas.

        Args:
            seed (Any): Instancia de 'GenerativeSeed', valor entero, cadena o None.
        """
        if hasattr(seed, "get_rng"):
            self.seed = getattr(seed, "numeric_seed", None)
            self.rng = seed.get_rng()
        elif seed is not None:
            self.seed = seed
            self.rng = random.Random(seed)
        else:
            self.seed = None
            self.rng = random.Random()

        self.shape_factory.set_seed(seed)
        self.path_factory.set_seed(seed)

    def create_special_figure(self, archetype: str = "RANDOM") -> CompositeTherapeuticShape:
        """
        Delega la creación de una figura terapéutica compuesta en 'TherapeuticShapeFactory'.

        Args:
            archetype (str): Arquetipo geométrico a generar ('CONCENTRIC_BOSS', 'ISLAND_CRATER', etc.).

        Returns:
            CompositeTherapeuticShape: Instancia con geometrías y calibración física.
        """
        return self.shape_factory.create_figure(archetype=archetype)

    def create_special_path(self, archetype: str = "WINDING_PATH") -> CompositeTherapeuticShape:
        """
        Delega la creación de un camino sinuoso continuo en 'TherapeuticPathFactory'.

        Args:
            archetype (str): Arquetipo de trayectoria continua.

        Returns:
            CompositeTherapeuticShape: Trayectoria sinuosa con calibración física.
        """
        return self.path_factory.create_path(archetype=archetype)

    def generate_boss_shape(
        self,
        center: tuple[int, int] | None = None,
        radius: float | None = None,
        star_points: int | None = None,
        star_inner_ratio: float = 0.45,
        rotation_deg: float | None = None,
        invert_actions: bool = False,
        archetype: str | None = None,
    ) -> pygame.Surface:
        """
        Genera y renderiza directamente sobre una superficie Pygame una figura geométrica compuesta.

        Args:
            center (tuple[int, int] | None): Coordenadas (cx, cy) del centro de la figura.
            radius (float | None): Radio envolvente exterior.
            star_points (int | None): Número de puntas para la estrella interior (3 a 8).
            star_inner_ratio (float): Proporción del radio interior de la estrella.
            rotation_deg (float | None): Rotación angular en grados.
            invert_actions (bool): Invierte las acciones de acumular y excavar entre capas.
            archetype (str | None): Si se especifica, delega al arquetipo correspondiente de la factoría.

        Returns:
            pygame.Surface: Superficie de (width x height) con la figura proyectada.
        """
        surf = pygame.Surface((self.width, self.height))
        if archetype is not None:
            comp = self.shape_factory.create_figure(archetype=archetype)
            comp.render(surf, progress_ratio=0.68, draw_hud_bar=True)
            return surf

        cx = center[0] if center else self.rng.randint(int(self.width * 0.38), int(self.width * 0.62))
        cy = center[1] if center else self.rng.randint(int(self.height * 0.38), int(self.height * 0.62))
        r = radius if radius else self.rng.uniform(self.height * 0.28, self.height * 0.38)

        pts = star_points if star_points else self.rng.choice([3, 4, 5, 6, 8])
        rot = rotation_deg if rotation_deg is not None else self.rng.uniform(0.0, 360.0)

        act_outer = "DIG" if invert_actions else "ELEVATE"
        act_inner = "ELEVATE" if invert_actions else "DIG"

        r_inner, margin_px = self.shape_factory._compute_safe_inner_radius(r, min_ratio=0.52, max_ratio=0.70)
        outer = CirclePrimitive(cx, cy, r, action=act_outer)
        inner = StarPrimitive(cx, cy, r_inner, star_inner_ratio, pts, rot, action=act_inner)

        comp = CompositeTherapeuticShape(
            f"Concentric_Boss_Star{pts}",
            [outer, inner],
            self.width,
            self.height,
            overlap_margin_px=margin_px,
        )
        comp.render(surf, progress_ratio=0.68, draw_hud_bar=True)
        return surf

    def generate_winding_path(
        self,
        path_width: float | None = None,
        complexity: int = 4,
        action_type: str = "ELEVATE",
    ) -> pygame.Surface:
        """
        Genera y renderiza directamente sobre una superficie Pygame un camino sinuoso continuo.

        Args:
            path_width (float | None): Ancho del corredor en píxeles.
            complexity (int): Complejidad de puntos de control.
            action_type (str): Acción asociada ('ELEVATE' o 'DIG').

        Returns:
            pygame.Surface: Superficie de (width x height) con el camino proyectado.
        """
        surf = pygame.Surface((self.width, self.height))
        comp = self.path_factory.create_path()
        if path_width is not None and comp.primitives:
            prim = comp.primitives[0]
            if isinstance(prim, SplinePathPrimitive):
                prim.path_width = max(10.0, float(path_width))
                prim.action = action_type
        elif comp.primitives:
            comp.primitives[0].action = action_type

        comp.render(surf, progress_ratio=0.68, draw_hud_bar=True)
        return surf
