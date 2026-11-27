"""
Fábrica de Primitivas Geométricas y Figuras Compuestas ('games.quadrant_game.shape_factory').

Implementa la arquitectura basada en los patrones Composite y Abstract Factory para la generación
de niveles especiales (desafíos de figuras superpuestas y caminos continuos):
  1. Primitivas Modulares ('ShapePrimitive'):
     - 'CirclePrimitive': Círculos sólidos convexos.
     - 'RingPrimitive': Anillos perimetrales continuos.
     - 'StarPrimitive': Estrellas regulares de N puntas (n = 3 a 8).
     - 'RegularPolygonPrimitive': Polígonos regulares convexos (n = 3 a 8 lados).
     - 'SplinePathPrimitive': Trayectorias psicomotoras continuas con interpolación Catmull-Rom.
  2. Composición y Tolerancia Biofísica ('CompositeTherapeuticShape'):
     - Ensambla figuras multicapa con sustracción booleana y márgenes radiales de seguridad.
     - Modela el ángulo de talud natural de la arena seca (theta ~ 32°) para calibrar umbrales
       admisibles de profundidad y elevación antes del colapso del terreno.
  3. Factorías Especializadas:
     - 'TherapeuticShapeFactory': Ensambla figuras concéntricas y poligonales superpuestas.
     - 'TherapeuticPathFactory': Ensambla trayectorias de curvas suaves para reentrenamiento continuo.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
import math
import random
from typing import Any
import pygame


# Constantes cromáticas clínicas estándar
COLOR_CYAN_BG = (0, 180, 216)    # Fondo neutro cian
COLOR_ELEVATE = (240, 50, 50)    # Rojo: amontonar / acumular arena
COLOR_DIG = (50, 220, 50)        # Verde: excavar / vaciar arena
COLOR_NEUTRAL = (0, 180, 216)    # Cian neutro


def _point_in_polygon(x: float, y: float, vertices: list[tuple[float, float]]) -> bool:
    """
    Determina si un punto bidimensional (x, y) se encuentra en el interior de un polígono arbitrario.
    Implementa el algoritmo Ray-Casting (regla par-impar o Even-Odd Rule).

    Args:
        x (float): Coordenada horizontal a verificar.
        y (float): Coordenada vertical a verificar.
        vertices (list[tuple[float, float]]): Lista ordenada de vértices (x, y) del polígono.

    Returns:
        bool: True si el punto está dentro del polígono; False en caso contrario.
    """
    n = len(vertices)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = vertices[i]
        xj, yj = vertices[j]
        intersect = ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-12) + xi)
        if intersect:
            inside = not inside
        j = i
    return inside


def _extract_rng(seed: Any) -> random.Random:
    """
    Extrae o inicializa un generador pseudoaleatorio de 'random.Random' a partir de semillas heterogéneas.

    Args:
        seed (Any): Instancia de 'GenerativeSeed', entero, cadena o None.

    Returns:
        random.Random: Generador estocástico determinista.
    """
    if hasattr(seed, "get_rng"):
        return seed.get_rng()
    if hasattr(seed, "numeric_seed"):
        return random.Random(seed.numeric_seed)
    return random.Random(seed)


class ShapePrimitive(ABC):
    """
    Contrato base para primitivas geométricas individuales en el lienzo de proyección.

    Define propiedades cromáticas, renderizado gráfico sobre superficies Pygame,
    cálculo analítico de área superficial y verificación geométrica de contención puntual.
    """

    def __init__(self, action: str = "ELEVATE"):
        """
        Inicializa la primitiva geométrica.

        Args:
            action (str): Gesto terapéutico asociado ('ELEVATE', 'DIG' o 'NEUTRAL').
        """
        self.action = action

    @property
    def color(self) -> tuple[int, int, int]:
        """
        Retorna el color RGB asociado a la acción requerida por la primitiva.
        """
        if self.action == "ELEVATE":
            return COLOR_ELEVATE
        elif self.action == "DIG":
            return COLOR_DIG
        return COLOR_NEUTRAL

    @abstractmethod
    def render(self, surface: pygame.Surface, color_override: tuple[int, int, int] | None = None) -> None:
        """
        Dibuja la silueta geométrica de la primitiva sobre la superficie destino.

        Args:
            surface (pygame.Surface): Superficie sobre la cual dibujar.
            color_override (tuple[int, int, int] | None): Color RGB opcional para sobrescribir el predeterminado.
        """
        pass

    @abstractmethod
    def calculate_area_pixels(self) -> float:
        """
        Calcula el área geométrica estimada en píxeles al cuadrado ocupada por la silueta.

        Returns:
            float: Área superficial en píxeles^2.
        """
        pass

    @abstractmethod
    def get_effective_radius(self) -> float:
        """
        Retorna el radio característico o semiancho relevante para los cálculos de talud de arena.

        Returns:
            float: Radio característico en píxeles.
        """
        pass

    @abstractmethod
    def get_inradius(self) -> float:
        """
        Retorna la distancia mínima desde el centroide geométrico hasta el borde exterior (inradio o apotema).

        Returns:
            float: Inradio en píxeles.
        """
        pass

    @abstractmethod
    def get_circumradius(self) -> float:
        """
        Retorna la distancia máxima desde el centroide geométrico hasta los vértices extremos (circunradio).

        Returns:
            float: Circunradio en píxeles.
        """
        pass

    @abstractmethod
    def contains_point(self, x: float, y: float) -> bool:
        """
        Evalúa si las coordenadas (x, y) pertenecen al dominio geométrico de la primitiva.

        Args:
            x (float): Coordenada horizontal.
            y (float): Coordenada vertical.

        Returns:
            bool: True si el punto está contenido en la figura; False en caso contrario.
        """
        pass


class CirclePrimitive(ShapePrimitive):
    """
    Primitiva de círculo sólido convexo.
    """

    def __init__(self, cx: float, cy: float, radius: float, action: str = "ELEVATE"):
        """
        Inicializa el círculo sólido.

        Args:
            cx (float): Coordenada horizontal del centro.
            cy (float): Coordenada vertical del centro.
            radius (float): Radio del círculo en píxeles (mínimo 5.0 px).
            action (str): Acción asociada ('ELEVATE' o 'DIG').
        """
        super().__init__(action)
        self.cx = float(cx)
        self.cy = float(cy)
        self.radius = max(5.0, float(radius))

    def render(self, surface: pygame.Surface, color_override: tuple[int, int, int] | None = None) -> None:
        col = color_override or self.color
        pygame.draw.circle(surface, col, (int(self.cx), int(self.cy)), int(self.radius))

    def calculate_area_pixels(self) -> float:
        return math.pi * (self.radius ** 2)

    def get_effective_radius(self) -> float:
        return self.radius

    def get_inradius(self) -> float:
        return self.radius

    def get_circumradius(self) -> float:
        return self.radius

    def contains_point(self, x: float, y: float) -> bool:
        return math.hypot(x - self.cx, y - self.cy) <= self.radius


class RingPrimitive(ShapePrimitive):
    """
    Primitiva de anillo circular perimetral con radio interior y exterior.
    """

    def __init__(self, cx: float, cy: float, outer_radius: float, inner_radius: float, action: str = "ELEVATE"):
        """
        Inicializa el anillo circular.

        Args:
            cx (float): Coordenada horizontal del centro.
            cy (float): Coordenada vertical del centro.
            outer_radius (float): Radio exterior del anillo.
            inner_radius (float): Radio interior del hueco del anillo.
            action (str): Acción asociada ('ELEVATE' o 'DIG').
        """
        super().__init__(action)
        self.cx = float(cx)
        self.cy = float(cy)
        self.inner_radius = max(2.0, float(inner_radius))
        self.outer_radius = max(self.inner_radius + 5.0, float(outer_radius))

    def render(self, surface: pygame.Surface, color_override: tuple[int, int, int] | None = None) -> None:
        col = color_override or self.color
        width = max(1, int(self.outer_radius - self.inner_radius))
        pygame.draw.circle(surface, col, (int(self.cx), int(self.cy)), int(self.outer_radius), width)

    def calculate_area_pixels(self) -> float:
        return math.pi * ((self.outer_radius ** 2) - (self.inner_radius ** 2))

    def get_effective_radius(self) -> float:
        return (self.outer_radius - self.inner_radius) / 2.0

    def get_inradius(self) -> float:
        return self.outer_radius

    def get_circumradius(self) -> float:
        return self.outer_radius

    def contains_point(self, x: float, y: float) -> bool:
        d = math.hypot(x - self.cx, y - self.cy)
        return self.inner_radius <= d <= self.outer_radius


class StarPrimitive(ShapePrimitive):
    """
    Primitiva de estrella regular cóncava de N puntas (n = 3 a 8).
    Compuesta por 2N vértices alternantes entre el radio exterior y el radio interior.
    """

    def __init__(
        self,
        cx: float,
        cy: float,
        outer_radius: float,
        inner_ratio: float = 0.45,
        points: int = 4,
        rotation_deg: float = 0.0,
        action: str = "DIG",
    ):
        """
        Inicializa la estrella regular.

        Args:
            cx (float): Coordenada horizontal del centro.
            cy (float): Coordenada vertical del centro.
            outer_radius (float): Radio exterior hacia las puntas.
            inner_ratio (float): Proporción del radio interior respecto al exterior (0.25 a 0.72).
            points (int): Número de puntas de la estrella (entre 3 y 8).
            rotation_deg (float): Ángulo de rotación angular en grados sexagesimales.
            action (str): Acción requerida ('ELEVATE' o 'DIG').
        """
        super().__init__(action)
        self.cx = float(cx)
        self.cy = float(cy)
        self.outer_radius = max(10.0, float(outer_radius))
        self.inner_ratio = max(0.25, min(0.72, float(inner_ratio)))
        self.inner_radius = self.outer_radius * self.inner_ratio
        self.points = max(3, min(8, int(points)))
        self.rotation_deg = float(rotation_deg)
        self._cached_vertices: list[tuple[float, float]] | None = None

    def get_vertices(self) -> list[tuple[float, float]]:
        """
        Calcula la lista de 2N vértices (x, y) de la estrella considerando rotación y radios.

        Returns:
            list[tuple[float, float]]: Vértices poligonales ordenados.
        """
        if self._cached_vertices is not None:
            return self._cached_vertices
        vertices = []
        angle_offset = math.radians(self.rotation_deg)
        total_v = self.points * 2
        for i in range(total_v):
            ang = angle_offset + (i * math.pi / self.points)
            r = self.outer_radius if (i % 2 == 0) else self.inner_radius
            px = self.cx + r * math.cos(ang)
            py = self.cy + r * math.sin(ang)
            vertices.append((px, py))
        self._cached_vertices = vertices
        return vertices

    def render(self, surface: pygame.Surface, color_override: tuple[int, int, int] | None = None) -> None:
        col = color_override or self.color
        vertices = self.get_vertices()
        if len(vertices) >= 3:
            pygame.draw.polygon(surface, col, vertices)

    def calculate_area_pixels(self) -> float:
        ang = math.pi / self.points
        return self.points * self.outer_radius * self.inner_radius * math.sin(ang)

    def get_effective_radius(self) -> float:
        return self.inner_radius

    def get_inradius(self) -> float:
        return self.inner_radius

    def get_circumradius(self) -> float:
        return self.outer_radius

    def contains_point(self, x: float, y: float) -> bool:
        if math.hypot(x - self.cx, y - self.cy) > self.outer_radius:
            return False
        return _point_in_polygon(x, y, self.get_vertices())


class RegularPolygonPrimitive(ShapePrimitive):
    """
    Primitiva de polígono regular convexo de N lados (n = 3 a 8):
      - n = 3: Triángulo equilátero
      - n = 4: Cuadrado
      - n = 5: Pentágono
      - n = 6: Hexágono
      - n = 7: Heptágono
      - n = 8: Octágono
    """

    def __init__(
        self,
        cx: float,
        cy: float,
        radius: float,
        sides: int = 3,
        rotation_deg: float = 0.0,
        action: str = "ELEVATE",
    ):
        """
        Inicializa el polígono regular.

        Args:
            cx (float): Coordenada horizontal del centroide.
            cy (float): Coordenada vertical del centroide.
            radius (float): Circunradio del polígono en píxeles.
            sides (int): Cantidad de lados del polígono (entre 3 y 8).
            rotation_deg (float): Orientación angular en grados.
            action (str): Acción asociada ('ELEVATE' o 'DIG').
        """
        super().__init__(action)
        self.cx = float(cx)
        self.cy = float(cy)
        self.radius = max(10.0, float(radius))
        self.sides = max(3, min(8, int(sides)))
        self.rotation_deg = float(rotation_deg)
        self._cached_vertices: list[tuple[float, float]] | None = None

    def get_vertices(self) -> list[tuple[float, float]]:
        """
        Calcula los N vértices del polígono regular.

        Returns:
            list[tuple[float, float]]: Coordenadas cartesianas de los vértices.
        """
        if self._cached_vertices is not None:
            return self._cached_vertices
        vertices = []
        angle_offset = math.radians(self.rotation_deg)
        step = (2.0 * math.pi) / self.sides
        for i in range(self.sides):
            ang = angle_offset + (i * step)
            px = self.cx + self.radius * math.cos(ang)
            py = self.cy + self.radius * math.sin(ang)
            vertices.append((px, py))
        self._cached_vertices = vertices
        return vertices

    def render(self, surface: pygame.Surface, color_override: tuple[int, int, int] | None = None) -> None:
        col = color_override or self.color
        vertices = self.get_vertices()
        if len(vertices) >= 3:
            pygame.draw.polygon(surface, col, vertices)

    def calculate_area_pixels(self) -> float:
        return 0.5 * self.sides * (self.radius ** 2) * math.sin(2.0 * math.pi / self.sides)

    def get_effective_radius(self) -> float:
        return self.radius * math.cos(math.pi / self.sides)

    def get_inradius(self) -> float:
        # Apotema del polígono regular: r = R * cos(pi / n)
        return self.radius * math.cos(math.pi / self.sides)

    def get_circumradius(self) -> float:
        return self.radius

    def contains_point(self, x: float, y: float) -> bool:
        if math.hypot(x - self.cx, y - self.cy) > self.radius:
            return False
        return _point_in_polygon(x, y, self.get_vertices())


class SplinePathPrimitive(ShapePrimitive):
    """
    Primitiva de camino sinuoso continuo basado en curvas spline de Catmull-Rom.
    Se renderiza como un polígono de cinta continuo (un único trazo fluido de pincel)
    calculando las normales unitarias a lo largo de la curva con extremos redondeados.
    """

    def __init__(
        self,
        control_points: list[tuple[float, float]],
        path_width: float,
        action: str = "ELEVATE",
    ):
        """
        Inicializa la trayectoria spline continua.

        Args:
            control_points (list[tuple[float, float]]): Puntos de control por los que pasa la curva.
            path_width (float): Ancho del trazo del camino en píxeles (mínimo 10.0 px).
            action (str): Acción requerida a lo largo del camino ('ELEVATE' o 'DIG').
        """
        super().__init__(action)
        self.control_points = control_points
        self.path_width = max(10.0, float(path_width))
        self._cached_curve: list[tuple[float, float]] | None = None
        self._cached_ribbon: list[tuple[float, float]] | None = None

    def _get_curve_points(self) -> list[tuple[float, float]]:
        """
        Genera o recupera los puntos interpolados de la curva Catmull-Rom de extremo a extremo.
        """
        if self._cached_curve is None:
            self._cached_curve = self._interpolate_catmull_rom(self.control_points, steps=48)
        return self._cached_curve

    def _interpolate_catmull_rom(self, pts: list[tuple[float, float]], steps: int = 48) -> list[tuple[float, float]]:
        """
        Interpola de forma continua y suave la trayectoria pasando exactamente desde pts[0] hasta pts[-1].
        """
        if len(pts) < 2:
            return list(pts)
        if len(pts) == 2:
            return [
                (
                    pts[0][0] + (pts[1][0] - pts[0][0]) * (s / float(steps)),
                    pts[0][1] + (pts[1][1] - pts[0][1]) * (s / float(steps)),
                )
                for s in range(steps + 1)
            ]

        # Extender fantasma tangencial en ambos extremos para que la curva pase por pts[0] y pts[-1]
        p_start_ghost = (2.0 * pts[0][0] - pts[1][0], 2.0 * pts[0][1] - pts[1][1])
        p_end_ghost = (2.0 * pts[-1][0] - pts[-2][0], 2.0 * pts[-1][1] - pts[-2][1])
        padded = [p_start_ghost] + list(pts) + [p_end_ghost]

        curve: list[tuple[float, float]] = []
        for i in range(len(padded) - 3):
            p0, p1, p2, p3 = padded[i], padded[i + 1], padded[i + 2], padded[i + 3]
            for step in range(steps):
                t = step / float(steps)
                t2 = t * t
                t3 = t2 * t
                f0 = -0.5 * t3 + t2 - 0.5 * t
                f1 = 1.5 * t3 - 2.5 * t2 + 1.0
                f2 = -1.5 * t3 + 2.0 * t2 + 0.5 * t
                f3 = 0.5 * t3 - 0.5 * t2
                x = p0[0] * f0 + p1[0] * f1 + p2[0] * f2 + p3[0] * f3
                y = p0[1] * f0 + p1[1] * f1 + p2[1] * f2 + p3[1] * f3
                curve.append((x, y))
        curve.append(padded[-2])
        return curve

    def _get_ribbon_polygon(self) -> list[tuple[float, float]]:
        """
        Construye el polígono envolvente continuo de un solo brochazo desplazando las normales
        unitarias a izquierda y derecha de la curva central y cerrando con casquetes semicirculares.
        """
        if self._cached_ribbon is not None:
            return self._cached_ribbon

        pts = self._get_curve_points()
        if len(pts) < 2:
            self._cached_ribbon = []
            return []

        half_w = self.path_width * 0.5
        left_side: list[tuple[float, float]] = []
        right_side: list[tuple[float, float]] = []
        normals: list[tuple[float, float]] = []

        n_pts = len(pts)
        for i in range(n_pts):
            if i == 0:
                dx = pts[1][0] - pts[0][0]
                dy = pts[1][1] - pts[0][1]
            elif i == n_pts - 1:
                dx = pts[-1][0] - pts[-2][0]
                dy = pts[-1][1] - pts[-2][1]
            else:
                dx = pts[i + 1][0] - pts[i - 1][0]
                dy = pts[i + 1][1] - pts[i - 1][1]

            length = math.hypot(dx, dy)
            if length < 1e-6:
                nx, ny = normals[-1] if normals else (0.0, -1.0)
            else:
                nx, ny = -dy / length, dx / length
            normals.append((nx, ny))
            px, py = pts[i]
            left_side.append((px + nx * half_w, py + ny * half_w))
            right_side.append((px - nx * half_w, py - ny * half_w))

        # Casquete semicircular en el extremo final
        end_cap: list[tuple[float, float]] = []
        ex, ey = pts[-1]
        enx, eny = normals[-1]
        base_ang_end = math.atan2(eny, enx)
        cap_steps = 14
        for s in range(1, cap_steps):
            ang = base_ang_end - (math.pi * s / float(cap_steps))
            end_cap.append((ex + math.cos(ang) * half_w, ey + math.sin(ang) * half_w))

        # Casquete semicircular en el extremo inicial
        start_cap: list[tuple[float, float]] = []
        sx, sy = pts[0]
        snx, sny = normals[0]
        base_ang_start = math.atan2(-sny, -snx)
        for s in range(1, cap_steps):
            ang = base_ang_start - (math.pi * s / float(cap_steps))
            start_cap.append((sx + math.cos(ang) * half_w, sy + math.sin(ang) * half_w))

        self._cached_ribbon = left_side + end_cap + list(reversed(right_side)) + start_cap
        return self._cached_ribbon

    def render(self, surface: pygame.Surface, color_override: tuple[int, int, int] | None = None) -> None:
        col = color_override or self.color
        ribbon = self._get_ribbon_polygon()
        if len(ribbon) >= 3:
            pygame.draw.polygon(surface, col, ribbon)

    def calculate_area_pixels(self) -> float:
        pts = self._get_curve_points()
        length = 0.0
        for i in range(len(pts) - 1):
            dx = pts[i + 1][0] - pts[i][0]
            dy = pts[i + 1][1] - pts[i][1]
            length += math.hypot(dx, dy)
        return length * self.path_width + math.pi * ((self.path_width * 0.5) ** 2)

    def get_effective_radius(self) -> float:
        return self.path_width / 2.0

    def get_inradius(self) -> float:
        return self.path_width / 2.0

    def get_circumradius(self) -> float:
        return self.path_width / 2.0

    def contains_point(self, x: float, y: float) -> bool:
        half_w = self.path_width / 2.0
        half_w_sq = half_w * half_w
        pts = self._get_curve_points()
        for px, py in pts[::2]:
            dx = x - px
            dy = y - py
            if (dx * dx + dy * dy) <= half_w_sq:
                return True
        return False


class CompositeTherapeuticShape:
    """
    Figura compuesta formada por múltiples primitivas superpuestas o caminos continuos.

    Incorpora la modelación física de la arena:
      - Ángulo de talud natural de reposo (friction angle theta ~ 32°):
        Garantiza que la profundidad/altura meta no exceda el umbral que provocaría
        el colapso gravitatorio de la pendiente de arena:
          Delta_h_max <= radio_efectivo * tan(theta_talud)
      - Margen de superposición radial entre capas concéntricas para garantizar bordes distinguibles.
      - Calibración de tolerancia porcentual (15% a 40%) dependiente del volumen desplazable.
    """

    def __init__(
        self,
        name: str,
        primitives: list[ShapePrimitive],
        width: int = 800,
        height: int = 600,
        overlap_margin_px: float | None = None,
        tolerance_variance: float = 1.0,
    ):
        """
        Inicializa la figura compuesta y calibra sus parámetros biofísicos.

        Args:
            name (str): Nombre descriptivo de la figura o camino.
            primitives (list[ShapePrimitive]): Lista de primitivas en orden de dibujo (fondo a primer plano).
            width (int): Ancho de referencia del lienzo en píxeles.
            height (int): Alto de referencia del lienzo en píxeles.
            overlap_margin_px (float | None): Margen radial forzado entre capas o None para cálculo automático.
            tolerance_variance (float): Factor de variación estocástica sobre la tolerancia.
        """
        self.name = name
        self.primitives = primitives
        self.width = width
        self.height = height

        # 1. Cálculo del margen radial efectivo entre capas superpuestas
        if overlap_margin_px is not None:
            self.overlap_margin_px = float(overlap_margin_px)
        elif len(primitives) >= 2:
            outer_in = primitives[0].get_inradius()
            inner_out = primitives[-1].get_circumradius()
            self.overlap_margin_px = max(15.0, outer_in - inner_out)
        elif len(primitives) == 1:
            self.overlap_margin_px = primitives[0].get_effective_radius()
        else:
            self.overlap_margin_px = 45.0

        # 2. Área efectiva neta (restando la superposición de capas interiores)
        if len(primitives) >= 2:
            outer_area = primitives[0].calculate_area_pixels()
            inner_area = sum(p.calculate_area_pixels() for p in primitives[1:])
            self.effective_area_px = max(inner_area, outer_area - inner_area) + inner_area
        else:
            self.effective_area_px = sum(p.calculate_area_pixels() for p in primitives)

        # 3. Radio crítico para la estabilidad de la arena bajo el ángulo de talud
        raw_min_r = min((p.get_effective_radius() for p in primitives), default=50.0)
        if len(primitives) >= 2:
            self.min_feature_radius = max(16.0, min(raw_min_r, self.overlap_margin_px * 0.65))
        else:
            self.min_feature_radius = max(16.0, raw_min_r)

        # Ángulo de reposo de arena seca: theta ~ 32° => tan(32°) ~ 0.6249
        self.natural_repose_tan = math.tan(math.radians(32.0))

        # Cota máxima física admisible con factor de seguridad de 0.75
        self.physical_max_depth_mm = max(12.0, self.min_feature_radius * self.natural_repose_tan * 0.75)

        # 4. Calibración continua de tolerancia y umbral según el área superficial
        var_clamped = max(0.85, min(1.15, float(tolerance_variance)))
        if self.effective_area_px < 18000:
            base_tol = 0.34
            base_th = min(22.0, self.physical_max_depth_mm)
        elif self.effective_area_px < 55000:
            t_area = (self.effective_area_px - 18000.0) / 37000.0
            base_tol = 0.32 - (0.09 * t_area)
            base_th = min(24.0 + 12.0 * t_area, self.physical_max_depth_mm)
        else:
            base_tol = 0.20
            base_th = min(42.0, self.physical_max_depth_mm)

        self.tolerance_percent = round(max(0.15, min(0.40, base_tol * var_clamped)), 3)
        self.recommended_threshold_mm = round(max(14.0, min(48.0, base_th * var_clamped)), 1)
        self.sand_tolerance_mm = round(max(4.0, self.recommended_threshold_mm * self.tolerance_percent), 1)
        self._cached_base_surfaces: dict[tuple[int, int], pygame.Surface] = {}

    def render(self, surface: pygame.Surface, progress_ratio: float = 0.70, draw_hud_bar: bool = True) -> None:
        """
        Dibuja la composición geométrica cacheando el lienzo base escalado por resolución
        (smoothscale se ejecuta una única vez al inicio de la ronda; ~0.15 ms en cuadros sucesivos).
        """
        target_w, target_h = surface.get_size()
        size_key = (target_w, target_h)
        cached_bg = self._cached_base_surfaces.get(size_key)

        if cached_bg is None:
            if len(self._cached_base_surfaces) > 4:
                self._cached_base_surfaces.clear()
            raw_canvas = pygame.Surface((self.width, self.height))
            raw_canvas.fill(COLOR_CYAN_BG)
            for p in self.primitives:
                p.render(raw_canvas)
            if size_key == (self.width, self.height):
                cached_bg = raw_canvas
            else:
                cached_bg = pygame.transform.smoothscale(raw_canvas, size_key)
            self._cached_base_surfaces[size_key] = cached_bg

        surface.blit(cached_bg, (0, 0))

        if draw_hud_bar:
            bar_h = max(6, int(target_h * 0.025))
            bar_y = target_h - bar_h - max(6, int(target_h * 0.016))
            margin_x = max(12, int(target_w * 0.025))
            total_w = max(20, target_w - 2 * margin_x)
            ratio = max(0.0, min(1.0, float(progress_ratio)))
            pygame.draw.rect(surface, (255, 255, 255), (margin_x, bar_y, total_w, bar_h))
            pygame.draw.rect(surface, (0, 90, 220), (margin_x, bar_y, int(total_w * ratio), bar_h))

    def sample_point_action(self, x: float, y: float) -> ShapePrimitive | None:
        """
        Determina qué primitiva prevalece en el punto (x, y) respetando el orden de capas superpuestas.

        Args:
            x (float): Coordenada horizontal.
            y (float): Coordenada vertical.

        Returns:
            ShapePrimitive | None: Primitiva superior que contiene el punto, o None si cae en fondo neutro.
        """
        for prim in reversed(self.primitives):
            if prim.contains_point(x, y):
                return prim
        return None

    def sample_grid_targets(
        self,
        cols: int,
        rows: int,
        base_elevate_mm: float | None = None,
        base_dig_mm: float | None = None,
        action_category: str = "AMBOS",
    ) -> dict[int, tuple[str, float]]:
        """
        Muestrea la geometría continua sobre una cuadrícula de (cols x rows) celdas para el sensor discreto.

        Args:
            cols (int): Columnas de la cuadrícula.
            rows (int): Filas de la cuadrícula.
            base_elevate_mm (float | None): Umbral de elevación base en mm o None para calibración automática.
            base_dig_mm (float | None): Umbral de excavación base en mm o None para calibración automática.
            action_category (str): Restricción de gestos ('PONER', 'SACAR', 'AMBOS').

        Returns:
            dict[int, tuple[str, float]]: Mapeo {indice_celda: (accion, umbral_mm)}.
        """
        cols = max(1, int(cols))
        rows = max(1, int(rows))
        elev_base = base_elevate_mm if base_elevate_mm is not None else self.recommended_threshold_mm
        dig_base = base_dig_mm if base_dig_mm is not None else -abs(self.recommended_threshold_mm * 0.85)

        elev_th = round(max(12.0, min(abs(elev_base), self.physical_max_depth_mm)), 1)
        dig_th = -round(max(10.0, min(abs(dig_base), self.physical_max_depth_mm * 0.90)), 1)

        targets: dict[int, tuple[str, float]] = {}
        sub_samples = (0.25, 0.50, 0.75)

        for r in range(rows):
            for c in range(cols):
                idx = r * cols + c
                x0 = c * self.width / cols
                y0 = r * self.height / rows
                cw = self.width / cols
                ch = self.height / rows

                votes: dict[str, int] = {}
                for sx in sub_samples:
                    for sy in sub_samples:
                        px = x0 + cw * sx
                        py = y0 + ch * sy
                        prim = self.sample_point_action(px, py)
                        if prim is not None and prim.action in ("ELEVATE", "DIG"):
                            votes[prim.action] = votes.get(prim.action, 0) + 1

                if sum(votes.values()) >= 2:
                    chosen_act = max(votes.items(), key=lambda kv: kv[1])[0]
                    if action_category == "PONER":
                        chosen_act = "ELEVATE"
                    elif action_category == "SACAR":
                        chosen_act = "DIG"
                    targets[idx] = (chosen_act, elev_th if chosen_act == "ELEVATE" else dig_th)

        # Garantizar que en figuras concéntricas la capa interior tenga representación en active_targets
        if len(self.primitives) >= 2 and action_category == "AMBOS":
            inner_p = self.primitives[-1]
            icx = getattr(inner_p, "cx", self.width * 0.5)
            icy = getattr(inner_p, "cy", self.height * 0.5)
            ic = max(0, min(cols - 1, int(icx * cols / self.width)))
            ir = max(0, min(rows - 1, int(icy * rows / self.height)))
            center_idx = ir * cols + ic
            inner_th = elev_th if inner_p.action == "ELEVATE" else dig_th
            targets[center_idx] = (inner_p.action, inner_th)

        if not targets and self.primitives:
            p0 = self.primitives[0]
            act = p0.action if action_category == "AMBOS" else ("ELEVATE" if action_category == "PONER" else "DIG")
            targets[0] = (act, elev_th if act == "ELEVATE" else dig_th)

        return targets

    @staticmethod
    def describe_primitive(prim: ShapePrimitive) -> str:
        """
        Retorna una denominación amigable de la primitiva para la consola clínica.

        Args:
            prim (ShapePrimitive): Instancia de primitiva a etiquetar.

        Returns:
            str: Nombre textual en español.
        """
        if isinstance(prim, CirclePrimitive):
            return "Círculo"
        if isinstance(prim, RingPrimitive):
            return "Anillo"
        if isinstance(prim, StarPrimitive):
            return f"Estrella ({prim.points}P)"
        if isinstance(prim, RegularPolygonPrimitive):
            poly_names = {
                3: "Triángulo (n=3)",
                4: "Cuadrado (n=4)",
                5: "Pentágono (n=5)",
                6: "Hexágono (n=6)",
                7: "Heptágono (n=7)",
                8: "Octágono (n=8)",
            }
            return poly_names.get(prim.sides, f"Polígono (n={prim.sides})")
        if isinstance(prim, SplinePathPrimitive):
            return "Camino Sinuoso"
        return "Figura"

    def get_telemetry_zones(
        self,
        cols: int,
        rows: int,
        active_targets: dict[int, tuple[str, float]],
    ) -> list[dict[str, Any]]:
        """
        Agrupa los objetivos activos de la cuadrícula en zonas lógicas para el sensor de telemetría:
          - En figuras superpuestas: Zona Exterior (EXT) vs. Zona Interior (INT).
          - En caminos continuos: Tramo 1 (Izquierda), Tramo 2 (Centro) y Tramo 3 (Derecha).

        Args:
            cols (int): Columnas de la cuadrícula.
            rows (int): Filas de la cuadrícula.
            active_targets (dict[int, tuple[str, float]]): Metas activas por celda.

        Returns:
            list[dict[str, Any]]: Lista de zonas con identificación, nombre, celdas y centroides UV.
        """
        cols = max(1, int(cols))
        rows = max(1, int(rows))
        if not active_targets:
            return []

        if len(self.primitives) >= 2:
            outer_p = self.primitives[0]
            inner_p = self.primitives[-1]
            outer_cells: list[int] = []
            inner_cells: list[int] = []

            for idx, (act, _) in active_targets.items():
                r = idx // cols
                c = idx % cols
                px = (c + 0.5) * self.width / cols
                py = (r + 0.5) * self.height / rows
                if inner_p.contains_point(px, py) or (act == inner_p.action and outer_p.action != inner_p.action):
                    inner_cells.append(idx)
                else:
                    outer_cells.append(idx)

            if not inner_cells and active_targets:
                icx = getattr(inner_p, "cx", self.width * 0.5)
                icy = getattr(inner_p, "cy", self.height * 0.5)
                ic = max(0, min(cols - 1, int(icx * cols / self.width)))
                ir = max(0, min(rows - 1, int(icy * rows / self.height)))
                c_idx = ir * cols + ic
                if c_idx in active_targets:
                    inner_cells.append(c_idx)
                    if c_idx in outer_cells and len(outer_cells) > 1:
                        outer_cells.remove(c_idx)

            zones: list[dict[str, Any]] = []
            if outer_cells:
                o_act, o_th = active_targets[outer_cells[0]]
                ocx = getattr(outer_p, "cx", self.width * 0.5)
                ocy = getattr(outer_p, "cy", self.height * 0.5)
                o_rad = outer_p.get_inradius()
                u_ext = max(0.15, min(0.85, ocx / self.width))
                v_ext = max(0.14, min(0.86, (ocy - o_rad * 0.72) / self.height))
                zones.append({
                    "id": "EXT",
                    "name": f"EXT: {self.describe_primitive(outer_p)}",
                    "action": o_act,
                    "threshold_mm": o_th,
                    "cells": outer_cells,
                    "badge_uv": (u_ext, v_ext),
                })

            if inner_cells:
                i_act, i_th = active_targets[inner_cells[0]]
                icx = getattr(inner_p, "cx", self.width * 0.5)
                icy = getattr(inner_p, "cy", self.height * 0.5)
                u_int = max(0.15, min(0.85, icx / self.width))
                v_int = max(0.18, min(0.84, icy / self.height))
                zones.append({
                    "id": "INT",
                    "name": f"INT: {self.describe_primitive(inner_p)}",
                    "action": i_act,
                    "threshold_mm": i_th,
                    "cells": inner_cells,
                    "badge_uv": (u_int, v_int),
                })
            return zones

        # División longitudinal en 3 tramos para caminos continuos
        seg_buckets: list[list[int]] = [[], [], []]
        for idx in sorted(active_targets.keys()):
            c = idx % cols
            seg_i = min(2, int(c * 3 / cols))
            seg_buckets[seg_i].append(idx)

        seg_names = ["TRAMO 1 (Izq)", "TRAMO 2 (Centro)", "TRAMO 3 (Der)"]
        zones = []
        for s_idx, cell_list in enumerate(seg_buckets):
            if not cell_list:
                continue
            s_act, s_th = active_targets[cell_list[0]]
            avg_c = sum((i % cols) + 0.5 for i in cell_list) / len(cell_list)
            avg_r = sum((i // cols) + 0.5 for i in cell_list) / len(cell_list)
            zones.append({
                "id": f"SEG_{s_idx + 1}",
                "name": seg_names[s_idx],
                "action": s_act,
                "threshold_mm": s_th,
                "cells": cell_list,
                "badge_uv": (avg_c / cols, avg_r / rows),
            })
        return zones

    def build_raster_layers(
        self,
        raster_size: tuple[int, int] = (160, 120),
        base_elevate_mm: float = 32.0,
        base_dig_mm: float = -25.0,
        action_category: str = "AMBOS",
    ) -> list[Any]:
        """
        Construye las instancias de 'RasterMaskLayer' para la evaluación en Modo 2 (Capas Continuas):
          - En figuras superpuestas: Aplica sustracción booleana a la capa exterior
            (Capa_EXT = Mascara_Exterior \\ Mascara_Interior) para que no interfiera con la interior.
          - En caminos sinuosos: Segmenta la silueta continua en 3 tramos longitudinales contiguos.

        Args:
            raster_size (tuple[int, int]): Resolución de la máscara de bits (por defecto 160x120).
            base_elevate_mm (float): Meta base de elevación en mm.
            base_dig_mm (float): Meta base de excavación en mm.
            action_category (str): Restricción de gestos ('PONER', 'SACAR', 'AMBOS').

        Returns:
            list[RasterMaskLayer]: Lista ordenada de capas rasterizadas listas para evaluar.
        """
        from core.layers import RasterMaskLayer

        rw, rh = raster_size
        elev_th = abs(base_elevate_mm)
        dig_th = -abs(base_dig_mm)

        def _resolve_act_th(prim_act: str) -> tuple[str, float]:
            if action_category == "PONER":
                return "ELEVATE", elev_th
            if action_category == "SACAR":
                return "DIG", dig_th
            return prim_act, (elev_th if prim_act == "ELEVATE" else dig_th)

        if len(self.primitives) >= 2:
            outer_p = self.primitives[0]
            inner_p = self.primitives[-1]
            o_act, o_th = _resolve_act_th(outer_p.action)
            i_act, i_th = _resolve_act_th(inner_p.action)

            layer_ext = RasterMaskLayer.from_primitive(
                layer_id="EXTERIOR",
                name=f"Capa Exterior: {self.describe_primitive(outer_p)}",
                primitive=outer_p,
                canvas_size=(self.width, self.height),
                raster_size=(rw, rh),
                action=o_act,
                threshold_mm=o_th,
                tolerance_pct=self.tolerance_percent,
                subtract_primitives=[inner_p],
            )
            layer_int = RasterMaskLayer.from_primitive(
                layer_id="INTERIOR",
                name=f"Capa Interior: {self.describe_primitive(inner_p)}",
                primitive=inner_p,
                canvas_size=(self.width, self.height),
                raster_size=(rw, rh),
                action=i_act,
                threshold_mm=i_th,
                tolerance_pct=self.tolerance_percent,
                subtract_primitives=(),
            )
            return [layer_ext, layer_int]

        if len(self.primitives) == 1:
            prim = self.primitives[0]
            p_act, p_th = _resolve_act_th(prim.action)
            full_layer = RasterMaskLayer.from_primitive(
                layer_id="CAMINO",
                name="Capa Camino Continuo",
                primitive=prim,
                canvas_size=(self.width, self.height),
                raster_size=(rw, rh),
                action=p_act,
                threshold_mm=p_th,
                tolerance_pct=self.tolerance_percent,
            )
            return [full_layer]

        return []


class TherapeuticShapeFactory:
    """
    Fábrica modular de figuras compuestas superpuestas (Desafío de Esculpido Geométrico).
    
    Genera combinaciones estocásticas de figuras concéntricas, polígonos regulares (n = 3 a 8)
    y estrellas poligonales, garantizando márgenes radiales seguros entre capas y tolerancias
    coherentes con el ángulo de fricción de la arena.
    """
    ARCHETYPES = ("CONCENTRIC_BOSS", "ISLAND_CRATER", "POLYGON_NESTED")

    def __init__(self, screen_w: int = 800, screen_h: int = 600, seed: Any = None):
        """
        Inicializa la fábrica de figuras.

        Args:
            screen_w (int): Ancho de la resolución de pantalla del proyector.
            screen_h (int): Alto de la resolución de pantalla del proyector.
            seed (Any): Semilla generativa determinista.
        """
        self.w = screen_w
        self.h = screen_h
        self.rng = _extract_rng(seed)

    def set_seed(self, seed: Any) -> None:
        """Actualiza el generador estocástico determinista."""
        self.rng = _extract_rng(seed)

    def _compute_safe_inner_radius(
        self,
        outer_inradius: float,
        min_ratio: float = 0.44,
        max_ratio: float = 0.68,
    ) -> tuple[float, float]:
        """
        Calcula un radio circunscrito interior que mantiene un margen radial libre
        suficiente respecto al apotema de la figura exterior, evitando solapamiento destructivo.

        Args:
            outer_inradius (float): Inradio (apotema) de la figura envolvente.
            min_ratio (float): Proporción mínima de escala interior.
            max_ratio (float): Proporción máxima de escala interior.

        Returns:
            tuple[float, float]: (radio_interior_r, margen_libre_px).
        """
        min_dim = min(self.w, self.h)
        min_margin_px = max(30.0, min_dim * 0.06)
        min_inner_px = max(26.0, min_dim * 0.05)

        ratio = self.rng.uniform(min_ratio, max_ratio)
        max_allowed_inner = max(min_inner_px, outer_inradius - min_margin_px)
        r_inner = max(min_inner_px, min(outer_inradius * ratio, max_allowed_inner))
        margin_px = max(min_margin_px, outer_inradius - r_inner)
        return r_inner, margin_px

    def _compute_subtle_offset(self, margin_px: float) -> tuple[float, float]:
        """
        Aplica una pequeña excentricidad aleatoria al centro de la figura interior
        sin superar el 18% del margen libre disponible, preservando bordes limpios.

        Args:
            margin_px (float): Margen radial libre disponible en píxeles.

        Returns:
            tuple[float, float]: Desplazamiento (dx, dy) en píxeles.
        """
        max_shift = max(0.0, margin_px * 0.18)
        angle = self.rng.uniform(0.0, 2.0 * math.pi)
        mag = self.rng.uniform(0.0, max_shift)
        return mag * math.cos(angle), mag * math.sin(angle)

    def create_figure(self, archetype: str = "RANDOM") -> CompositeTherapeuticShape:
        """
        Instancia una figura compuesta según el arquetipo especificado.

        Args:
            archetype (str): 'CONCENTRIC_BOSS', 'ISLAND_CRATER', 'POLYGON_NESTED',
                             nombre de polígono específico o 'RANDOM'.

        Returns:
            CompositeTherapeuticShape: Figura compuesta generada.
        """
        if archetype == "RANDOM":
            archetype = self.rng.choice(list(self.ARCHETYPES))

        if archetype == "CONCENTRIC_BOSS":
            return self._build_concentric_boss()
        elif archetype == "ISLAND_CRATER":
            return self._build_island_crater()
        elif archetype == "POLYGON_NESTED":
            return self._build_polygon_nested()
        elif archetype == "TRIANGLE":
            return self._build_polygon_nested(sides=3)
        elif archetype == "SQUARE":
            return self._build_polygon_nested(sides=4)
        elif archetype == "PENTAGON":
            return self._build_polygon_nested(sides=5)
        elif archetype == "HEXAGON":
            return self._build_polygon_nested(sides=6)
        elif archetype == "OCTAGON":
            return self._build_polygon_nested(sides=8)
        else:
            return self._build_concentric_boss()

    def _build_concentric_boss(self) -> CompositeTherapeuticShape:
        """Construye un círculo envolvente con una estrella de 3 a 8 puntas concéntrica interior."""
        cx = self.rng.randint(int(self.w * 0.38), int(self.w * 0.62))
        cy = self.rng.randint(int(self.h * 0.38), int(self.h * 0.62))
        r_outer = self.rng.uniform(self.h * 0.28, self.h * 0.39)

        invert = self.rng.choice([True, False])
        action_outer = "DIG" if invert else "ELEVATE"
        action_inner = "ELEVATE" if invert else "DIG"

        pts = self.rng.choice([3, 4, 5, 6, 7, 8])
        rot = self.rng.uniform(0.0, 360.0)
        inner_ratio = self.rng.uniform(0.40, 0.56)

        r_inner, margin_px = self._compute_safe_inner_radius(r_outer, min_ratio=0.52, max_ratio=0.72)
        dx, dy = self._compute_subtle_offset(margin_px)
        tol_var = self.rng.uniform(0.90, 1.12)

        outer_circle = CirclePrimitive(cx, cy, r_outer, action=action_outer)
        inner_star = StarPrimitive(cx + dx, cy + dy, r_inner, inner_ratio, pts, rot, action=action_inner)
        return CompositeTherapeuticShape(
            f"Concentric_Boss_Star{pts}",
            [outer_circle, inner_star],
            self.w,
            self.h,
            overlap_margin_px=margin_px,
            tolerance_variance=tol_var,
        )

    def _build_island_crater(self) -> CompositeTherapeuticShape:
        """Construye una isla/cráter formada por dos círculos concéntricos con gestos opuestos."""
        cx = self.rng.randint(int(self.w * 0.36), int(self.w * 0.64))
        cy = self.rng.randint(int(self.h * 0.36), int(self.h * 0.64))
        r_outer = self.rng.uniform(self.h * 0.27, self.h * 0.38)

        r_inner, margin_px = self._compute_safe_inner_radius(r_outer, min_ratio=0.38, max_ratio=0.62)
        dx, dy = self._compute_subtle_offset(margin_px)
        tol_var = self.rng.uniform(0.88, 1.12)

        action_outer = self.rng.choice(["ELEVATE", "DIG"])
        action_inner = "DIG" if action_outer == "ELEVATE" else "ELEVATE"

        outer = CirclePrimitive(cx, cy, r_outer, action=action_outer)
        inner = CirclePrimitive(cx + dx, cy + dy, r_inner, action=action_inner)
        return CompositeTherapeuticShape(
            "Island_Crater",
            [outer, inner],
            self.w,
            self.h,
            overlap_margin_px=margin_px,
            tolerance_variance=tol_var,
        )

    def _build_polygon_nested(self, sides: int | None = None) -> CompositeTherapeuticShape:
        """Construye figuras geométricas anidadas combinando polígonos regulares, círculos y estrellas."""
        n_outer = sides if sides is not None else self.rng.choice([3, 4, 5, 6, 7, 8])
        n_inner = sides if sides is not None else self.rng.choice([3, 4, 5, 6, 8])

        cx = self.rng.randint(int(self.w * 0.38), int(self.w * 0.62))
        cy = self.rng.randint(int(self.h * 0.38), int(self.h * 0.62))

        # En polígonos de pocos lados (ej. triángulo), expandir ligeramente el circunradio para asegurar apotema
        if n_outer == 3:
            r_outer = self.rng.uniform(self.h * 0.35, self.h * 0.42)
        elif n_outer == 4:
            r_outer = self.rng.uniform(self.h * 0.31, self.h * 0.39)
        else:
            r_outer = self.rng.uniform(self.h * 0.28, self.h * 0.38)

        rot_outer = self.rng.uniform(0.0, 360.0)
        rot_inner = rot_outer + self.rng.uniform(18.0, 72.0)
        tol_var = self.rng.uniform(0.90, 1.12)

        action_outer = self.rng.choice(["ELEVATE", "DIG"])
        action_inner = "DIG" if action_outer == "ELEVATE" else "ELEVATE"

        submode = self.rng.choice([
            "POLYGON_IN_CIRCLE",
            "CIRCLE_IN_POLYGON",
            "POLYGON_IN_POLYGON",
            "STAR_IN_POLYGON",
        ])

        if submode == "POLYGON_IN_CIRCLE":
            outer = CirclePrimitive(cx, cy, r_outer, action=action_outer)
            outer_inradius = outer.get_inradius()
            r_inner, margin_px = self._compute_safe_inner_radius(outer_inradius, min_ratio=0.48, max_ratio=0.68)
            dx, dy = self._compute_subtle_offset(margin_px)
            inner = RegularPolygonPrimitive(cx + dx, cy + dy, r_inner, sides=n_outer, rotation_deg=rot_inner, action=action_inner)
            name = f"Polygon_{n_outer}_in_Circle"

        elif submode == "CIRCLE_IN_POLYGON":
            outer = RegularPolygonPrimitive(cx, cy, r_outer, sides=n_outer, rotation_deg=rot_outer, action=action_outer)
            outer_inradius = outer.get_inradius()
            r_inner, margin_px = self._compute_safe_inner_radius(outer_inradius, min_ratio=0.46, max_ratio=0.68)
            dx, dy = self._compute_subtle_offset(margin_px)
            inner = CirclePrimitive(cx + dx, cy + dy, r_inner, action=action_inner)
            name = f"Circle_in_Polygon_{n_outer}"

        elif submode == "STAR_IN_POLYGON":
            outer = RegularPolygonPrimitive(cx, cy, r_outer, sides=n_outer, rotation_deg=rot_outer, action=action_outer)
            outer_inradius = outer.get_inradius()
            r_inner, margin_px = self._compute_safe_inner_radius(outer_inradius, min_ratio=0.50, max_ratio=0.70)
            dx, dy = self._compute_subtle_offset(margin_px)
            star_pts = max(3, min(8, n_inner))
            inner = StarPrimitive(
                cx + dx,
                cy + dy,
                r_inner,
                inner_ratio=self.rng.uniform(0.40, 0.55),
                points=star_pts,
                rotation_deg=rot_inner,
                action=action_inner,
            )
            name = f"Star_{star_pts}_in_Polygon_{n_outer}"

        else:
            outer = RegularPolygonPrimitive(cx, cy, r_outer, sides=n_outer, rotation_deg=rot_outer, action=action_outer)
            outer_inradius = outer.get_inradius()
            r_inner, margin_px = self._compute_safe_inner_radius(outer_inradius, min_ratio=0.46, max_ratio=0.68)
            dx, dy = self._compute_subtle_offset(margin_px)
            inner = RegularPolygonPrimitive(cx + dx, cy + dy, r_inner, sides=n_inner, rotation_deg=rot_inner, action=action_inner)
            name = f"Polygon_{n_inner}_in_Polygon_{n_outer}"

        return CompositeTherapeuticShape(
            name,
            [outer, inner],
            self.w,
            self.h,
            overlap_margin_px=margin_px,
            tolerance_variance=tol_var,
        )


class TherapeuticPathFactory:
    """
    Fábrica modular de caminos continuos y trayectorias sinuosas (Desafío de Coordinación Psicomotora).
    
    Genera canales de navegación basados en splines Catmull-Rom que cruzan la caja de arena
    de extremo a extremo, preservando márgenes seguros respecto a los bordes físicos del cajón.
    """

    def __init__(self, screen_w: int = 800, screen_h: int = 600, seed: Any = None):
        """
        Inicializa la fábrica de caminos.

        Args:
            screen_w (int): Ancho de pantalla del proyector en píxeles.
            screen_h (int): Alto de pantalla del proyector en píxeles.
            seed (Any): Semilla generativa determinista.
        """
        self.w = screen_w
        self.h = screen_h
        self.rng = _extract_rng(seed)

    def set_seed(self, seed: Any) -> None:
        """Actualiza el generador estocástico determinista."""
        self.rng = _extract_rng(seed)

    def create_path(self, archetype: str = "WINDING_PATH") -> CompositeTherapeuticShape:
        """
        Genera una trayectoria continua y suave (como un único brochazo de pincel)
        que atraviesa entre el 68% y el 100% del largo o ancho de la pantalla.

        Args:
            archetype (str): Identificador del arquetipo (por defecto 'WINDING_PATH').

        Returns:
            CompositeTherapeuticShape: Instancia que encapsula la trayectoria continua generada.
        """
        path_w = self.rng.uniform(self.h * 0.11, self.h * 0.17)
        action = self.rng.choice(["ELEVATE", "DIG"])
        tol_var = self.rng.uniform(0.90, 1.12)

        # Seleccionar orientación del brochazo: horizontal (atraviesa el ancho) o vertical/diagonal (atraviesa el alto)
        horizontal_mode = self.rng.random() < 0.72
        span_ratio = self.rng.uniform(0.68, 1.00)
        num_ctrl = self.rng.choice([3, 4])

        ctrl_pts: list[tuple[float, float]] = []
        if horizontal_mode:
            total_span_w = self.w * span_ratio
            margin_x = (self.w - total_span_w) * 0.5
            # Si span_ratio es cercano a 1.0, atraviesa la pantalla de borde a borde
            x_start = max(0.0, margin_x)
            x_end = min(float(self.w), self.w - margin_x)

            safe_pad_y = max(path_w * 0.85, self.h * 0.15)
            min_y = safe_pad_y
            max_y = self.h - safe_pad_y - (self.h * 0.04)
            mid_y = (min_y + max_y) * 0.5
            amp_y = (max_y - min_y) * self.rng.uniform(0.28, 0.46)
            phase = self.rng.choice([-1.0, 1.0])

            for i in range(num_ctrl):
                u = i / float(num_ctrl - 1)
                x = x_start + u * (x_end - x_start)
                # Onda sinusoidal suave de un solo ciclo o medio arco para evitar quiebres bruscos
                wave = math.sin((u * math.pi * self.rng.uniform(1.0, 1.65)) + (0.3 if phase > 0 else math.pi + 0.3))
                y = mid_y + phase * amp_y * wave
                y = max(min_y, min(max_y, y))
                ctrl_pts.append((x, y))
        else:
            total_span_h = self.h * span_ratio
            margin_y = (self.h - total_span_h) * 0.5
            y_start = max(0.0, margin_y)
            y_end = min(float(self.h), self.h - margin_y)

            safe_pad_x = max(path_w * 0.85, self.w * 0.15)
            min_x = safe_pad_x
            max_x = self.w - safe_pad_x
            mid_x = (min_x + max_x) * 0.5
            amp_x = (max_x - min_x) * self.rng.uniform(0.26, 0.44)
            phase = self.rng.choice([-1.0, 1.0])

            for i in range(num_ctrl):
                u = i / float(num_ctrl - 1)
                y = y_start + u * (y_end - y_start)
                wave = math.sin((u * math.pi * self.rng.uniform(1.0, 1.65)) + (0.3 if phase > 0 else math.pi + 0.3))
                x = mid_x + phase * amp_x * wave
                x = max(min_x, min(max_x, x))
                ctrl_pts.append((x, y))

        path_prim = SplinePathPrimitive(ctrl_pts, path_w, action=action)
        return CompositeTherapeuticShape(
            f"Winding_Path_{num_ctrl}Ctrl",
            [path_prim],
            self.w,
            self.h,
            overlap_margin_px=path_w * 0.5,
            tolerance_variance=tol_var,
        )
