"""
Módulo del Motor para Capas, Máscaras y Lectura Rasterizada ('core.layers').

Proporciona el Modo de Renderizado y Evaluación Continua del motor en Python,
desacoplado del análisis discreto por cuadrantes:
  1. 'ContinuousSandMap': Mapa topográfico continuo 2D de elevación de arena en milímetros (mm),
     con soporte para deformación suave mediante pincel radial (simulando ángulo de talud)
     e interpolación bilineal desde matrices de sensores externos.
  2. 'RasterMaskLayer': Capa espacial delimitada por una máscara binaria 2D ('pygame.mask.Mask'),
     con soporte para sustracción booleana de capas superpuestas (A \\ B) y cuantificación
     directa de altura media, cobertura superficial y progreso volumétrico efectivo.
  3. 'LayerEvaluationResult': Objeto de transferencia de datos (DTO) inmutable con las métricas
     cuantitativas de cada capa evaluada.
"""
from __future__ import annotations
from dataclasses import dataclass
import math
from typing import Sequence
import pygame


@dataclass(frozen=True)
class LayerEvaluationResult:
    """
    Resultado cuantitativo de la evaluación de una capa rasterizada sobre el mapa continuo de arena.

    Attributes:
        layer_id (str): Identificador único de la capa (ej. 'CAPA_EXT', 'CAPA_INT', 'TRAMO_1').
        name (str): Nombre descriptivo para la interfaz clínica.
        action (str): Acción terapéutica requerida ('ELEVATE' para acumular, 'DIG' para excavar).
        threshold_mm (float): Meta de elevación en milímetros (+ para elevar, - para excavar).
        tolerance_pct (float): Tolerancia física volumétrica permitida (0.15 a 0.40).
        pixel_area (int): Total de píxeles activos pertenecientes a la máscara de la capa.
        mean_height_mm (float): Altura promedio real de la arena dentro de la máscara (mm).
        coverage_ratio (float): Proporción de píxeles que alcanzaron el umbral (0.0 a 1.0).
        raw_progress (float): Progreso bruto ponderado antes de compensar por tolerancia.
        progress (float): Progreso efectivo normalizado [0.0 a 1.0] considerando la tolerancia del talud.
        reached (bool): True si la capa superó el criterio de aceptación terapéutico.
        centroid_uv (tuple[float, float]): Coordenadas normalizadas (u, v) del centroide de la capa.
        color_rgb (tuple[int, int, int]): Color cromático representativo de la capa.
    """
    layer_id: str
    name: str
    action: str
    threshold_mm: float
    tolerance_pct: float
    pixel_area: int
    mean_height_mm: float
    coverage_ratio: float
    raw_progress: float
    progress: float
    reached: bool
    centroid_uv: tuple[float, float]
    color_rgb: tuple[int, int, int]


import numpy as np


class ContinuousSandMap:
    """
    Matriz topográfica continua bidimensional de elevación de arena en milímetros (mm).

    A diferencia de la cuadrícula discreta de celdas, este buffer modela una superficie
    continua de resolución (width x height) acelerada con NumPy en C nativo que permite:
      - Esculpido interactivo vectorizado mediante un pincel radial ('apply_brush').
      - Lectura directa por siluetas arbitrarias y máscaras rasterizadas ('RasterMaskLayer').
      - Generación vectorizada ultrarrápida de texturas RGBA y caché de escalado.
    """

    def __init__(self, width: int = 160, height: int = 120):
        """
        Inicializa la matriz continua de elevación con valores iniciales en 0.0 mm.

        Args:
            width (int): Resolución horizontal de la matriz de muestreo (mínimo 16).
            height (int): Resolución vertical de la matriz de muestreo (mínimo 12).
        """
        self.width = max(16, int(width))
        self.height = max(12, int(height))
        # Array NumPy 2D contiguo en memoria C (float32)
        self.np_grid: np.ndarray = np.zeros((self.height, self.width), dtype=np.float32)
        self._dirty_surface = True
        self._cached_relief_small: pygame.Surface | None = None
        self._cached_scaled_surfaces: dict[tuple[int, int], pygame.Surface] = {}

    @property
    def grid(self) -> np.ndarray:
        """Compatibilidad con código que accede a .grid con indexación grid[y][x]."""
        return self.np_grid

    @grid.setter
    def grid(self, val: object) -> None:
        self.np_grid = np.array(val, dtype=np.float32)
        self._dirty_surface = True

    def reset(self) -> None:
        """
        Restablece la elevación de toda la superficie continua a nivel plano (0.0 mm).
        """
        self.np_grid.fill(0.0)
        self._dirty_surface = True
        self._cached_scaled_surfaces.clear()

    def is_flat(self, tolerance_mm: float = 7.0) -> bool:
        """
        Determina si toda la superficie continua se encuentra dentro de la tolerancia de nivelación.
        Calculado en C nativo con NumPy.

        Args:
            tolerance_mm (float): Margen máximo admisible de desviación respecto a 0.0 mm.

        Returns:
            bool: True si ninguna celda continua excede 'tolerance_mm'; False en caso contrario.
        """
        tol = abs(float(tolerance_mm))
        return bool(np.all(np.abs(self.np_grid) <= tol))

    def apply_brush(
        self,
        norm_x: float,
        norm_y: float,
        norm_radius: float,
        delta_mm: float,
        min_mm: float = -80.0,
        max_mm: float = 120.0,
    ) -> None:
        """
        Modifica la topografía de la arena aplicando un pincel circular continuo vectorizado en NumPy.
        Calcula el decaimiento de campana de talud simultáneamente en bloque en C nativo.

        Args:
            norm_x (float): Posición horizontal normalizada del centro del pincel [0.0, 1.0].
            norm_y (float): Posición vertical normalizada del centro del pincel [0.0, 1.0].
            norm_radius (float): Radio normalizado del pincel relativo al ancho del mapa.
            delta_mm (float): Magnitud de elevación (+mm para acumular, -mm para excavar).
            min_mm (float): Límite inferior de excavación física admisible en mm.
            max_mm (float): Límite superior de acumulación física admisible en mm.
        """
        cx = norm_x * self.width
        cy = norm_y * self.height
        rx = max(2.0, norm_radius * self.width)
        ry = max(2.0, norm_radius * self.height)

        x0 = max(0, int(math.floor(cx - rx)))
        x1 = min(self.width, int(math.ceil(cx + rx)) + 1)
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.height, int(math.ceil(cy + ry)) + 1)

        if x0 >= x1 or y0 >= y1:
            return

        ys = (np.arange(y0, y1, dtype=np.float32) + 0.5 - cy) / ry
        xs = (np.arange(x0, x1, dtype=np.float32) + 0.5 - cx) / rx
        d2 = (ys[:, None] ** 2) + (xs[None, :] ** 2)

        inside_mask = d2 <= 1.0
        if np.any(inside_mask):
            d2_inside = d2[inside_mask]
            falloff = np.maximum(0.15, (1.0 - d2_inside) ** 0.75)
            patch = self.np_grid[y0:y1, x0:x1]
            patch[inside_mask] = np.clip(
                patch[inside_mask] + (delta_mm * falloff),
                min_mm,
                max_mm,
            )
            self._dirty_surface = True

    def fill_mask(self, mask: pygame.mask.Mask, value_mm: float) -> None:
        """
        Asigna un valor uniforme de elevación a todos los píxeles activos dentro de una máscara binaria.
        """
        mw, mh = mask.get_size()
        if (mw, mh) != (self.width, self.height):
            mask = mask.scale((self.width, self.height))

        # Convertir máscara de Pygame a array booleano de NumPy
        mask_surf = mask.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
        mask_arr = pygame.surfarray.array2d(mask_surf) != 0  # shape (W, H)
        self.np_grid[mask_arr.T] = float(value_mm)
        self._dirty_surface = True

    def sync_from_coarse_heights(self, heights: Sequence[float], cols: int, rows: int) -> None:
        """
        Interpola bilinealmente una matriz discreta de sensor (cols x rows) hacia el mapa continuo 2D.
        Permite evaluar figuras y caminos continuos cuando los datos provienen de una cuadrícula de red.
        """
        if not heights or cols <= 0 or rows <= 0 or len(heights) < cols * rows:
            return

        h_arr = np.array(heights[: cols * rows], dtype=np.float32).reshape((rows, cols))
        y_coords = np.linspace(0, rows - 1, self.height)
        x_coords = np.linspace(0, cols - 1, self.width)

        # Interpolación rápida con NumPy
        r0 = np.clip(np.floor(y_coords).astype(int), 0, rows - 1)
        r1 = np.clip(r0 + 1, 0, rows - 1)
        ty = (y_coords - r0)[:, None]

        c0 = np.clip(np.floor(x_coords).astype(int), 0, cols - 1)
        c1 = np.clip(c0 + 1, 0, cols - 1)
        tx = (x_coords - c0)[None, :]

        h00 = h_arr[r0[:, None], c0[None, :]]
        h10 = h_arr[r0[:, None], c1[None, :]]
        h01 = h_arr[r1[:, None], c0[None, :]]
        h11 = h_arr[r1[:, None], c1[None, :]]

        top = h00 + (h10 - h00) * tx
        bot = h01 + (h11 - h01) * tx
        self.np_grid[:] = top + (bot - top) * ty
        self._dirty_surface = True

    def render_relief_overlay(self, target_size: tuple[int, int], flat_tolerance_mm: float = 5.0) -> pygame.Surface:
        """
        Genera una superficie RGBA translúcida continua vectorizada al 100% con NumPy en C nativo
        y memoria intermedia en caché dirty.

        Args:
            target_size (tuple[int, int]): Dimensiones (ancho, alto) de la superficie resultante.
            flat_tolerance_mm (float): Umbral por debajo del cual no se aplica tinte de color.

        Returns:
            pygame.Surface: Superficie con canal alfa escalada al tamaño destino.
        """
        if not self._dirty_surface and target_size in self._cached_scaled_surfaces:
            return self._cached_scaled_surfaces[target_size]

        if self._dirty_surface or self._cached_relief_small is None:
            tol = max(1.5, float(flat_tolerance_mm) * 0.45)
            rgba = np.zeros((self.height, self.width, 4), dtype=np.uint8)

            elev_mask = self.np_grid > tol
            dig_mask = self.np_grid < -tol

            if np.any(elev_mask):
                val = np.clip((self.np_grid[elev_mask] - tol) / 36.0, 0.0, 1.0)
                rgba[elev_mask, 0] = 255
                rgba[elev_mask, 1] = (185 + 60 * val).astype(np.uint8)
                rgba[elev_mask, 2] = (65 + 45 * val).astype(np.uint8)
                rgba[elev_mask, 3] = (30 + 125 * val).astype(np.uint8)

            if np.any(dig_mask):
                val = np.clip((np.abs(self.np_grid[dig_mask]) - tol) / 32.0, 0.0, 1.0)
                rgba[dig_mask, 0] = (40 + 50 * val).astype(np.uint8)
                rgba[dig_mask, 1] = 245
                rgba[dig_mask, 2] = (155 + 70 * val).astype(np.uint8)
                rgba[dig_mask, 3] = (30 + 125 * val).astype(np.uint8)

            self._cached_relief_small = pygame.image.frombuffer(
                rgba.tobytes(), (self.width, self.height), "RGBA"
            )
            self._cached_scaled_surfaces.clear()
            self._dirty_surface = False

        if target_size == (self.width, self.height):
            return self._cached_relief_small

        if target_size not in self._cached_scaled_surfaces:
            scaled = pygame.transform.smoothscale(self._cached_relief_small, target_size)
            self._cached_scaled_surfaces[target_size] = scaled
            return scaled

        return self._cached_scaled_surfaces[target_size]


class RasterMaskLayer:
    """
    Capa espacial delimitada por una máscara binaria 2D para evaluación continua.

    Almacena una silueta discreta ('pygame.mask.Mask') escalada a la resolución del mapa
    continuo y mantiene la lista precalculada de coordenadas activas para optimizar
    la evaluación matemática a complejidad temporal O(N_activos).
    """

    def __init__(
        self,
        layer_id: str,
        name: str,
        mask: pygame.mask.Mask,
        action: str,
        threshold_mm: float,
        tolerance_pct: float = 0.25,
        color_rgb: tuple[int, int, int] = (255, 60, 60),
    ):
        """
        Inicializa la capa rasterizada y calcula su centroide normalizado.

        Args:
            layer_id (str): Identificador técnico de la capa.
            name (str): Etiqueta descriptiva para telemetría.
            mask (pygame.mask.Mask): Máscara binaria que define el dominio de la capa.
            action (str): Gesto terapéutico requerido ('ELEVATE' o 'DIG').
            threshold_mm (float): Altura o profundidad meta en milímetros.
            tolerance_pct (float): Factor de tolerancia volumétrica admisible.
            color_rgb (tuple[int, int, int]): Color representativo en la interfaz.
        """
        self.layer_id = layer_id
        self.name = name
        self.mask = mask
        self.action = action
        self.threshold_mm = float(threshold_mm)
        self.tolerance_pct = float(tolerance_pct)
        self.color_rgb = color_rgb

        mw, mh = self.mask.get_size()
        self.mask_w = max(1, mw)
        self.mask_h = max(1, mh)

        # Precalcular las coordenadas activas para evaluación rápida sin recorrer toda la matriz
        self.active_coords: list[tuple[int, int]] = []
        sum_x = 0.0
        sum_y = 0.0
        for y in range(self.mask_h):
            for x in range(self.mask_w):
                if self.mask.get_at((x, y)):
                    self.active_coords.append((x, y))
                    sum_x += x + 0.5
                    sum_y += y + 0.5

        count = len(self.active_coords)
        if count > 0:
            self.centroid_uv = (
                max(0.12, min(0.88, (sum_x / count) / self.mask_w)),
                max(0.14, min(0.86, (sum_y / count) / self.mask_h)),
            )
            # Índices precalculados NumPy para evaluación vectorizada ultrarrápida O(1) en C
            coords_arr = np.array(self.active_coords, dtype=np.int32)
            self._np_xs = coords_arr[:, 0]
            self._np_ys = coords_arr[:, 1]
        else:
            self.centroid_uv = (0.5, 0.5)
            self._np_xs = np.empty(0, dtype=np.int32)
            self._np_ys = np.empty(0, dtype=np.int32)

    @classmethod
    def from_primitive(
        cls,
        layer_id: str,
        name: str,
        primitive: object,
        canvas_size: tuple[int, int],
        raster_size: tuple[int, int],
        action: str,
        threshold_mm: float,
        tolerance_pct: float = 0.25,
        subtract_primitives: Sequence[object] = (),
    ) -> "RasterMaskLayer":
        """
        Fábrica que construye una capa rasterizada dibujando una primitiva geométrica y
        restando opcionalmente cualquier primitiva interior superpuesta (operación booleana A \\ B).

        Args:
            layer_id (str): Identificador único de la capa.
            name (str): Nombre descriptivo de la capa.
            primitive (object): Primitiva geométrica con método 'render(surface)'.
            canvas_size (tuple[int, int]): Tamaño del lienzo intermedio de renderizado.
            raster_size (tuple[int, int]): Tamaño final de la máscara binaria.
            action (str): Acción requerida ('ELEVATE' o 'DIG').
            threshold_mm (float): Umbral meta en mm.
            tolerance_pct (float): Tolerancia admisible (0.15 a 0.40).
            subtract_primitives (Sequence[object]): Lista de primitivas interiores a sustraer.

        Returns:
            RasterMaskLayer: Instancia con la máscara resultante escalada.
        """
        cw, ch = canvas_size
        rw, rh = raster_size

        surf = pygame.Surface((cw, ch), pygame.SRCALPHA)
        surf.fill((0, 0, 0, 0))
        if hasattr(primitive, "render"):
            primitive.render(surf)
        elif hasattr(primitive, "draw"):
            primitive.draw(surf)
        base_mask = pygame.mask.from_surface(surf, 10)

        for sub_p in subtract_primitives:
            sub_surf = pygame.Surface((cw, ch), pygame.SRCALPHA)
            sub_surf.fill((0, 0, 0, 0))
            if hasattr(sub_p, "render"):
                sub_p.render(sub_surf)
            elif hasattr(sub_p, "draw"):
                sub_p.draw(sub_surf)
            sub_mask = pygame.mask.from_surface(sub_surf, 10)
            base_mask.erase(sub_mask, (0, 0))

        if (cw, ch) != (rw, rh):
            scaled_mask = base_mask.scale((rw, rh))
        else:
            scaled_mask = base_mask

        col = (255, 45, 55) if action == "ELEVATE" else (0, 210, 95)
        return cls(
            layer_id=layer_id,
            name=name,
            mask=scaled_mask,
            action=action,
            threshold_mm=threshold_mm,
            tolerance_pct=tolerance_pct,
            color_rgb=col,
        )

    def evaluate(self, sand_map: ContinuousSandMap) -> LayerEvaluationResult:
        """
        Evalúa cuantitativamente el estado de la arena dentro de la máscara contra la meta terapéutica
        usando operaciones vectorizadas NumPy en C nativo.

        Calcula:
          1. Altura media real en milímetros dentro de los píxeles de la máscara.
          2. Cobertura espacial (porcentaje de píxeles que alcanzaron el objetivo).
          3. Progreso ponderado considerando la tolerancia del talud natural de la arena.

        Args:
            sand_map (ContinuousSandMap): Mapa continuo de alturas a evaluar.

        Returns:
            LayerEvaluationResult: Registro inmutable con las métricas calculadas.
        """
        n_pixels = len(self._np_xs)
        if n_pixels == 0:
            return LayerEvaluationResult(
                layer_id=self.layer_id,
                name=self.name,
                action=self.action,
                threshold_mm=self.threshold_mm,
                tolerance_pct=self.tolerance_pct,
                pixel_area=0,
                mean_height_mm=0.0,
                coverage_ratio=1.0,
                raw_progress=1.0,
                progress=1.0,
                reached=True,
                centroid_uv=self.centroid_uv,
                color_rgb=self.color_rgb,
            )

        target_th = self.threshold_mm if abs(self.threshold_mm) > 1e-4 else (30.0 if self.action == "ELEVATE" else -25.0)
        pixel_goal_ratio = max(0.55, 1.0 - self.tolerance_pct * 0.85)

        sw, sh = sand_map.width, sand_map.height
        if self.mask_w == sw and self.mask_h == sh:
            vals = sand_map.np_grid[self._np_ys, self._np_xs]
        else:
            sx = np.clip((self._np_xs * sw // self.mask_w), 0, sw - 1)
            sy = np.clip((self._np_ys * sh // self.mask_h), 0, sh - 1)
            vals = sand_map.np_grid[sy, sx]

        mean_h = float(np.mean(vals))
        p_ratios = np.clip(vals / target_th, 0.0, 1.0)
        mean_pixel_prog = float(np.mean(p_ratios))
        coverage = float(np.mean(p_ratios >= pixel_goal_ratio))
        mean_h_prog = max(0.0, min(1.0, mean_h / target_th))

        # Ponderación entre altura media alcanzada (55%) y cobertura de superficie de la máscara (45%)
        raw_prog = max(mean_pixel_prog, 0.55 * mean_h_prog + 0.45 * coverage)
        req_ratio = max(0.55, 1.0 - self.tolerance_pct)
        norm_prog = max(0.0, min(1.0, raw_prog / max(0.1, req_ratio)))
        reached = bool(raw_prog >= req_ratio)

        return LayerEvaluationResult(
            layer_id=self.layer_id,
            name=self.name,
            action=self.action,
            threshold_mm=self.threshold_mm,
            tolerance_pct=self.tolerance_pct,
            pixel_area=n_pixels,
            mean_height_mm=mean_h,
            coverage_ratio=coverage,
            raw_progress=raw_prog,
            progress=norm_prog,
            reached=reached,
            centroid_uv=self.centroid_uv,
            color_rgb=self.color_rgb,
        )
