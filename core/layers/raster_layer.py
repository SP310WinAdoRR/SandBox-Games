"""
Módulo del Motor para Capas, Máscaras y Lectura Rasterizada ('core.layers').

Proporciona el Modo de Renderizado y Evaluación Continua del motor en Python,
desacoplado del análisis discreto por cuadrantes:
  1. 'ContinuousSandMap': Mapa topográfico continuo 2D de elevación de arena en milímetros (mm),
     acelerado mediante tabla de color LUT 256x4 en C nativo (NumPy), banderas dirty separadas
     para evaluación lógica vs. relieve visual, y reutilización de superficies escaladas sin malloc por frame.
  2. 'RasterMaskLayer': Capa espacial delimitada por una máscara binaria 2D ('pygame.mask.Mask'),
     con extracción vectorizada de coordenadas activas, sustracción booleana (A \\ B) y recorte
     longitudinal para tramos de caminos continuos.
  3. 'LayerEvaluationResult': Objeto de transferencia de datos (DTO) inmutable con las métricas
     cuantitativas de cada capa evaluada.
"""
from __future__ import annotations
from dataclasses import dataclass
import math
from typing import Sequence
import pygame
import numpy as np


@dataclass(frozen=True)
class LayerEvaluationResult:
    """
    Resultado cuantitativo de la evaluación de una capa rasterizada sobre el mapa continuo de arena.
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


_RELIEF_LUT_CACHE: dict[int, np.ndarray] = {}


def _get_relief_lut(flat_tolerance_mm: float) -> np.ndarray:
    """
    Construye (una sola vez por umbral cuantizado) una tabla Lookup 256x4 uint8 RGBA
    que mapea alturas [-80 mm .. +120 mm] directamente a colores de relieve translúcido.
    """
    tol = max(1.5, float(flat_tolerance_mm) * 0.45)
    key = int(round(tol * 20.0))
    cached = _RELIEF_LUT_CACHE.get(key)
    if cached is not None:
        return cached

    lut = np.zeros((256, 4), dtype=np.uint8)
    # Índices 0..255 representan alturas desde -80.0 mm hasta +120.0 mm
    heights = -80.0 + (np.arange(256, dtype=np.float32) * (200.0 / 255.0))

    elev_mask = heights > tol
    if np.any(elev_mask):
        val = np.clip((heights[elev_mask] - tol) / 36.0, 0.0, 1.0)
        lut[elev_mask, 0] = 255
        lut[elev_mask, 1] = (185.0 + 60.0 * val).astype(np.uint8)
        lut[elev_mask, 2] = (65.0 + 45.0 * val).astype(np.uint8)
        lut[elev_mask, 3] = (30.0 + 125.0 * val).astype(np.uint8)

    dig_mask = heights < -tol
    if np.any(dig_mask):
        val = np.clip((np.abs(heights[dig_mask]) - tol) / 32.0, 0.0, 1.0)
        lut[dig_mask, 0] = (40.0 + 50.0 * val).astype(np.uint8)
        lut[dig_mask, 1] = 245
        lut[dig_mask, 2] = (155.0 + 70.0 * val).astype(np.uint8)
        lut[dig_mask, 3] = (30.0 + 125.0 * val).astype(np.uint8)

    _RELIEF_LUT_CACHE[key] = lut
    return lut


class ContinuousSandMap:
    """
    Matriz topográfica continua bidimensional de elevación de arena en milímetros (mm).
    """

    def __init__(self, width: int = 160, height: int = 120):
        self.width = max(16, int(width))
        self.height = max(12, int(height))
        self.np_grid: np.ndarray = np.zeros((self.height, self.width), dtype=np.float32)

        # Banderas separadas para evitar que evaluar capas o renderizar limpie la bandera del otro
        self._dirty_eval: bool = True
        self._dirty_relief: bool = True

        self._cached_relief_small: pygame.Surface | None = None
        self._cached_scaled_surfaces: dict[tuple[int, int], pygame.Surface] = {}
        self._scaled_valid_sizes: set[tuple[int, int]] = set()
        self._last_coarse_arr: np.ndarray | None = None
        self._interp_cache: dict[
            tuple[int, int],
            tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray],
        ] = {}

    def mark_dirty(self) -> None:
        """Marca el mapa como modificado tanto para evaluación de capas como para relieve visual."""
        self._dirty_eval = True
        self._dirty_relief = True
        self._scaled_valid_sizes.clear()

    @property
    def _dirty_surface(self) -> bool:
        return self._dirty_relief or self._dirty_eval

    @_dirty_surface.setter
    def _dirty_surface(self, val: bool) -> None:
        flag = bool(val)
        self._dirty_eval = flag
        self._dirty_relief = flag
        if flag:
            self._scaled_valid_sizes.clear()

    @property
    def grid(self) -> np.ndarray:
        """Compatibilidad con código que accede a .grid con indexación grid[y][x]."""
        return self.np_grid

    @grid.setter
    def grid(self, val: object) -> None:
        self.np_grid = np.array(val, dtype=np.float32)
        self.mark_dirty()

    def reset(self) -> None:
        """Restablece la elevación de toda la superficie continua a nivel plano (0.0 mm)."""
        self.np_grid.fill(0.0)
        self._last_coarse_arr = None
        self.mark_dirty()

    def is_flat(self, tolerance_mm: float = 7.0) -> bool:
        """Determina si toda la superficie continua se encuentra dentro de la tolerancia de nivelación."""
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
        """Modifica la topografía aplicando un pincel circular continuo vectorizado en float32."""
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

        ys = (np.arange(y0, y1, dtype=np.float32) + np.float32(0.5 - cy)) / np.float32(ry)
        xs = (np.arange(x0, x1, dtype=np.float32) + np.float32(0.5 - cx)) / np.float32(rx)
        d2 = (ys[:, None] ** 2) + (xs[None, :] ** 2)

        inside_mask = d2 <= 1.0
        if np.any(inside_mask):
            d2_inside = d2[inside_mask]
            falloff = np.maximum(np.float32(0.15), (np.float32(1.0) - d2_inside) ** np.float32(0.75))
            patch = self.np_grid[y0:y1, x0:x1]
            patch[inside_mask] = np.clip(
                patch[inside_mask] + (np.float32(delta_mm) * falloff),
                np.float32(min_mm),
                np.float32(max_mm),
            )
            self.mark_dirty()

    def fill_mask(self, mask: pygame.mask.Mask, value_mm: float) -> None:
        """Asigna un valor uniforme de elevación a todos los píxeles activos dentro de una máscara binaria."""
        mw, mh = mask.get_size()
        if (mw, mh) != (self.width, self.height):
            mask = mask.scale((self.width, self.height))

        mask_surf = mask.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
        mask_arr = pygame.surfarray.array_alpha(mask_surf) > 0  # shape (W, H)
        self.np_grid[mask_arr.T] = np.float32(value_mm)
        self.mark_dirty()

    def sync_from_coarse_heights(self, heights: Sequence[float] | np.ndarray, cols: int, rows: int) -> None:
        """
        Interpola bilinealmente una matriz discreta (cols x rows) hacia el mapa continuo 2D en float32,
        omitiendo recálculos e invalidaciones de caché si los valores no cambiaron.
        """
        if cols <= 0 or rows <= 0 or len(heights) < cols * rows:
            return

        h_arr = np.asarray(heights[: cols * rows], dtype=np.float32).reshape((rows, cols))
        if (
            self._last_coarse_arr is not None
            and self._last_coarse_arr.shape == h_arr.shape
            and np.allclose(h_arr, self._last_coarse_arr, atol=0.05)
        ):
            return

        self._last_coarse_arr = h_arr.copy()

        key = (cols, rows)
        weights = self._interp_cache.get(key)
        if weights is None:
            y_coords = np.linspace(0, max(0, rows - 1), self.height, dtype=np.float32)
            x_coords = np.linspace(0, max(0, cols - 1), self.width, dtype=np.float32)
            r0 = np.clip(np.floor(y_coords).astype(np.int32), 0, rows - 1)
            r1 = np.clip(r0 + 1, 0, rows - 1)
            ty = (y_coords - r0)[:, None].astype(np.float32)
            c0 = np.clip(np.floor(x_coords).astype(np.int32), 0, cols - 1)
            c1 = np.clip(c0 + 1, 0, cols - 1)
            tx = (x_coords - c0)[None, :].astype(np.float32)
            weights = (r0, r1, ty, c0, c1, tx)
            self._interp_cache[key] = weights

        r0, r1, ty, c0, c1, tx = weights
        h00 = h_arr[r0[:, None], c0[None, :]]
        h10 = h_arr[r0[:, None], c1[None, :]]
        h01 = h_arr[r1[:, None], c0[None, :]]
        h11 = h_arr[r1[:, None], c1[None, :]]

        top = h00 + (h10 - h00) * tx
        bot = h01 + (h11 - h01) * tx
        self.np_grid[:] = top + (bot - top) * ty
        self.mark_dirty()

    def render_relief_overlay(self, target_size: tuple[int, int], flat_tolerance_mm: float = 5.0) -> pygame.Surface:
        """
        Genera la superficie RGBA translúcida de relieve usando una tabla LUT 256x4 en < 0.05 ms
        y reutilizando buffers escalados sin realocar memoria ni ejecutar smoothscale pesado por frame.
        """
        if not self._dirty_relief and target_size in self._scaled_valid_sizes:
            return self._cached_scaled_surfaces[target_size]

        if self._dirty_relief or self._cached_relief_small is None:
            lut = _get_relief_lut(flat_tolerance_mm)
            idx = np.clip(
                ((self.np_grid + np.float32(80.0)) * np.float32(255.0 / 200.0)).astype(np.int32),
                0,
                255,
            )
            rgba = lut[idx]  # (H, W, 4) uint8 C-contiguous

            if self._cached_relief_small is None or self._cached_relief_small.get_size() != (self.width, self.height):
                self._cached_relief_small = pygame.Surface((self.width, self.height), pygame.SRCALPHA)

            # Escritura directa en memoria SDL sin allocar nueva Surface
            rgb_view = pygame.surfarray.pixels3d(self._cached_relief_small)
            alpha_view = pygame.surfarray.pixels_alpha(self._cached_relief_small)
            rgba_wh = rgba.swapaxes(0, 1)
            rgb_view[:] = rgba_wh[:, :, :3]
            alpha_view[:] = rgba_wh[:, :, 3]
            del rgb_view, alpha_view

            # Calcular caja delimitadora activa (alpha > 0) para escalar/mezclar solo el área esculpida
            active_rows = np.any(rgba[:, :, 3] > 0, axis=1)
            if np.any(active_rows):
                active_cols = np.any(rgba[:, :, 3] > 0, axis=0)
                ry0 = int(np.argmax(active_rows))
                ry1 = int(self.height - np.argmax(active_rows[::-1]))
                rx0 = int(np.argmax(active_cols))
                rx1 = int(self.width - np.argmax(active_cols[::-1]))
                self._active_relief_bbox: tuple[int, int, int, int] | None = (rx0, ry0, rx1 - rx0, ry1 - ry0)
            else:
                self._active_relief_bbox = None

            self._scaled_valid_sizes.clear()
            self._dirty_relief = False

        if target_size == (self.width, self.height):
            return self._cached_relief_small

        dest_surf = self._cached_scaled_surfaces.get(target_size)
        if dest_surf is None:
            dest_surf = pygame.Surface(target_size, pygame.SRCALPHA)
            self._cached_scaled_surfaces[target_size] = dest_surf

        pygame.transform.scale(self._cached_relief_small, target_size, dest_surf)
        self._scaled_valid_sizes.add(target_size)
        return dest_surf

    def blit_relief_overlay(self, target_surface: pygame.Surface, flat_tolerance_mm: float = 5.0) -> None:
        """
        Escala y proyecta sobre 'target_surface' ÚNICAMENTE el sub-rectángulo con relieve activo,
        ahorrando hasta 90% de ancho de banda de píxeles SRCALPHA en resoluciones HD/1080p.
        """
        if self._dirty_relief or self._cached_relief_small is None:
            self.render_relief_overlay((self.width, self.height), flat_tolerance_mm=flat_tolerance_mm)

        bbox = getattr(self, "_active_relief_bbox", None)
        if bbox is None or self._cached_relief_small is None:
            return

        bx, by, bw, bh = bbox
        tw, th = target_surface.get_size()
        dx0 = (bx * tw) // self.width
        dy0 = (by * th) // self.height
        dx1 = ((bx + bw) * tw + self.width - 1) // self.width
        dy1 = ((by + bh) * th + self.height - 1) // self.height
        dw = max(1, dx1 - dx0)
        dh = max(1, dy1 - dy0)

        crop_key = (tw, th, bx, by, bw, bh)
        cached_crop = getattr(self, "_cached_crop_entry", None)
        if cached_crop is None or cached_crop[0] != crop_key or (tw, th) not in self._scaled_valid_sizes:
            sub_small = self._cached_relief_small.subsurface((bx, by, bw, bh))
            scaled_patch = pygame.transform.scale(sub_small, (dw, dh))
            cached_crop = (crop_key, scaled_patch)
            self._cached_crop_entry = cached_crop
            self._scaled_valid_sizes.add((tw, th))

        target_surface.blit(cached_crop[1], (dx0, dy0))


class RasterMaskLayer:
    """
    Capa espacial delimitada por una máscara binaria 2D para evaluación continua O(N_activos).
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

        # Extracción vectorizada en C (sustituye 19,200 llamadas a mask.get_at en Python)
        mask_surf = self.mask.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
        alpha_wh = pygame.surfarray.array_alpha(mask_surf) > 0  # shape (W, H)
        xs_arr, ys_arr = np.nonzero(alpha_wh)

        count = int(xs_arr.size)
        if count > 0:
            self._np_xs = xs_arr.astype(np.int32)
            self._np_ys = ys_arr.astype(np.int32)
            self.active_coords: list[tuple[int, int]] = list(zip(self._np_xs.tolist(), self._np_ys.tolist()))
            mean_x = float(np.mean(self._np_xs) + 0.5) / self.mask_w
            mean_y = float(np.mean(self._np_ys) + 0.5) / self.mask_h
            self.centroid_uv = (
                max(0.10, min(0.90, mean_x)),
                max(0.14, min(0.86, mean_y)),
            )
        else:
            self.active_coords = []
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
        x_clip_norm: tuple[float, float] | None = None,
    ) -> "RasterMaskLayer":
        """
        Fábrica que construye una capa rasterizada dibujando una primitiva geométrica,
        restando opcionalmente primitivas interiores (A \\ B) y recortando opcionalmente
        un rango longitudinal horizontal 'x_clip_norm' (para tramos de caminos continuos).
        """
        cw, ch = canvas_size
        rw, rh = raster_size

        surf = pygame.Surface((cw, ch), pygame.SRCALPHA)
        surf.fill((0, 0, 0, 0))
        if hasattr(primitive, "render"):
            primitive.render(surf)
        elif hasattr(primitive, "draw"):
            primitive.draw(surf)

        if x_clip_norm is not None:
            u0, u1 = max(0.0, float(x_clip_norm[0])), min(1.0, float(x_clip_norm[1]))
            px0 = int(round(u0 * cw))
            px1 = int(round(u1 * cw))
            if px0 > 0:
                surf.fill((0, 0, 0, 0), pygame.Rect(0, 0, px0, ch))
            if px1 < cw:
                surf.fill((0, 0, 0, 0), pygame.Rect(px1, 0, cw - px1, ch))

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

        scaled_mask = base_mask.scale((rw, rh)) if (cw, ch) != (rw, rh) else base_mask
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
        """Evalúa cuantitativamente el estado de la arena dentro de la máscara en C nativo (NumPy)."""
        n_pixels = int(self._np_xs.size)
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
        p_ratios = np.clip(vals / np.float32(target_th), np.float32(0.0), np.float32(1.0))
        mean_pixel_prog = float(np.mean(p_ratios))
        coverage = float(np.mean(p_ratios >= np.float32(pixel_goal_ratio)))
        mean_h_prog = max(0.0, min(1.0, mean_h / target_th))

        raw_prog = max(mean_pixel_prog, 0.55 * mean_h_prog + 0.45 * coverage)
        req_ratio = max(0.55, 1.0 - self.tolerance_pct)
        norm_prog = max(0.0, min(1.0, raw_prog / max(0.1, req_ratio)))
        reached = bool(raw_prog >= req_ratio)

        # Para caminos libres continuos ('CAMINO'), exigir cobertura mínima en los 3 tercios longitudinales
        # (Inicio, Centro y Final) para evitar que se apruebe esculpiendo solo un extremo.
        if self.layer_id == "CAMINO" and n_pixels >= 12:
            x_min = int(self._np_xs.min())
            x_span = max(3, int(self._np_xs.max()) - x_min + 1)
            seg_Floor = max(0.45, req_ratio * 0.75)
            seg_progs: list[float] = []
            for seg_i in range(3):
                lo = x_min + (seg_i * x_span) // 3
                hi = x_min + ((seg_i + 1) * x_span) // 3 + (1 if seg_i == 2 else 0)
                seg_mask = (self._np_xs >= lo) & (self._np_xs < hi)
                if np.any(seg_mask):
                    seg_progs.append(float(np.mean(p_ratios[seg_mask])))
            if len(seg_progs) == 3:
                if min(seg_progs) < seg_Floor:
                    reached = False
                    norm_prog = min(norm_prog, 0.94)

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
