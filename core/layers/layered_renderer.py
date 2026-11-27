"""
Segundo Modo de Renderizado del Motor en Python ('LayeredRendererMixin').

Optimizado para 60+ FPS sostenidos en resoluciones HD/FullHD eliminando asignaciones
por fotograma de superficies 'SRCALPHA' de pantalla completa, cacheando sprites de cursor,
reutilizando buffers de telemetría y cuantizando el tintado de siluetas en escalones de 5%.
"""
from __future__ import annotations
import pygame
from .raster_layer import ContinuousSandMap, RasterMaskLayer, LayerEvaluationResult


class LayeredRendererMixin:
    """
    Clase Mixin que implementa el Modo de Renderizado y Evaluación por Capas ('RENDER_MODE_LAYERS').
    """

    RENDER_MODE_GRID = "GRID"
    RENDER_MODE_LAYERS = "LAYERS"

    def init_layered_engine(self, map_w: int = 160, map_h: int = 120) -> None:
        self.render_mode: str = self.RENDER_MODE_GRID
        self.sand_map: ContinuousSandMap = ContinuousSandMap(width=map_w, height=map_h)
        self.active_layers: list[RasterMaskLayer] = []
        self.active_composite_shape: object | None = None
        self.active_layer_archetype: str | None = None
        self.active_layer_phase: str | None = None
        self.active_overlap_margin_px: float = 0.0
        self.active_sand_tolerance_pct: float = 0.25
        self.active_sand_tolerance_mm: float = 7.0
        self.brush_cursor: tuple[float, float, float, int] | None = None
        self.telemetry_layer_canvas_rect: pygame.Rect | None = None
        self._cached_layer_eval: tuple[list[LayerEvaluationResult], float, bool] | None = None
        self._cached_telemetry_geometry: dict[str, object] | None = None

        # Cachés de superficies reutilizables para eliminar malloc/free por frame
        self._brush_sprite_cache: dict[tuple[int, int], pygame.Surface] = {}
        self._state_overlay_cache: dict[tuple[int, int, str], pygame.Surface] = {}
        self._telemetry_canvas_surf: pygame.Surface | None = None
        self._ribbon_bg_cache: dict[tuple[int, int, int], pygame.Surface] = {}

    def evaluate_all_layers(self, force: bool = False) -> tuple[list[LayerEvaluationResult], float, bool]:
        """
        Evalúa cuantitativamente todas las capas rasterizadas activas una sola vez por mutación
        de arena gracias a la bandera dedicada '_dirty_eval'.
        """
        if not self.active_layers:
            return [], 0.0, False
        if not force and not getattr(self.sand_map, "_dirty_eval", True) and self._cached_layer_eval is not None:
            return self._cached_layer_eval

        results = [layer.evaluate(self.sand_map) for layer in self.active_layers]
        global_prog = sum(r.progress for r in results) / len(results)
        all_reached = all(r.reached for r in results)
        self._cached_layer_eval = (results, global_prog, all_reached)
        self.sand_map._dirty_eval = False
        return self._cached_layer_eval

    def _get_brush_sprite(self, pr: int, b_btn: int) -> pygame.Surface:
        key = (pr, b_btn)
        sprite = self._brush_sprite_cache.get(key)
        if sprite is not None:
            return sprite

        if len(self._brush_sprite_cache) > 24:
            self._brush_sprite_cache.clear()

        dim = pr * 2 + 8
        sprite = pygame.Surface((dim, dim), pygame.SRCALPHA)
        center = (pr + 4, pr + 4)
        if b_btn == 1:
            fill_c = (255, 65, 65, 80)
            ring_c = (255, 200, 110, 240)
        elif b_btn == 3:
            fill_c = (45, 235, 125, 80)
            ring_c = (150, 255, 195, 240)
        else:
            fill_c = (255, 255, 255, 30)
            ring_c = (255, 255, 255, 175)

        pygame.draw.circle(sprite, fill_c, center, pr)
        pygame.draw.circle(sprite, ring_c, center, pr, 2)
        pygame.draw.circle(sprite, ring_c, center, 3)
        self._brush_sprite_cache[key] = sprite
        return sprite

    def _get_state_overlay(self, width: int, height: int, kind: str) -> pygame.Surface:
        key = (width, height, kind)
        ov = self._state_overlay_cache.get(key)
        if ov is not None:
            return ov
        if len(self._state_overlay_cache) > 8:
            self._state_overlay_cache.clear()

        ov = pygame.Surface((width, height))
        if kind == "WON":
            ov.fill((255, 235, 95))
            ov.set_alpha(85)
        else:
            ov.fill((0, 20, 35))
            ov.set_alpha(90)
        self._state_overlay_cache[key] = ov
        return ov

    def _get_ribbon_bg(self, rw: int, rh: int, alpha: int) -> pygame.Surface:
        key = (rw, rh, alpha)
        bg = self._ribbon_bg_cache.get(key)
        if bg is None:
            bg = pygame.Surface((rw, rh), pygame.SRCALPHA)
            pygame.draw.rect(bg, (38, 48, 66, alpha), bg.get_rect(), border_radius=6)
            self._ribbon_bg_cache[key] = bg
        return bg

    def render_layered_projection(
        self,
        surface: pygame.Surface,
        timer_ratio: float,
        is_prepare_flat: bool = False,
        is_round_won: bool = False,
        is_emulator: bool = True,
        flat_tolerance_mm: float = 7.0,
    ) -> None:
        """Renderiza la vista proyectada continua (Modo 2) sin asignaciones por fotograma."""
        width, height = surface.get_size()

        # 1. Siluetas geométricas estáticas cacheadas + barra dinámica
        if self.active_composite_shape is not None and hasattr(self.active_composite_shape, "render"):
            self.active_composite_shape.render(surface, progress_ratio=timer_ratio, draw_hud_bar=True)
        else:
            surface.fill((0, 184, 220))

        # 2. Relieve translúcido LUT recortado al área activa de arena
        self.sand_map.blit_relief_overlay(surface, flat_tolerance_mm=flat_tolerance_mm)

        # 3. Superposiciones ligeras con surface-alpha (mucho más rápido en SDL2 que SRCALPHA full-screen)
        if is_round_won:
            surface.blit(self._get_state_overlay(width, height, "WON"), (0, 0))

        if is_prepare_flat:
            surface.blit(self._get_state_overlay(width, height, "PREP"), (0, 0))

        # 4. Sprite compacto cacheado del cursor de pincel (~3,600 px en vez de 2,073,600 px)
        if is_emulator and self.brush_cursor is not None:
            bx_norm, by_norm, br_norm, b_btn = self.brush_cursor
            if 0.0 <= bx_norm <= 1.0 and 0.0 <= by_norm <= 1.0:
                px = int(bx_norm * width)
                py = int(by_norm * height)
                pr = max(10, int(br_norm * min(width, height)))
                sprite = self._get_brush_sprite(pr, b_btn)
                offset = pr + 4
                surface.blit(sprite, (px - offset, py - offset))

    def render_layered_telemetry_box(
        self,
        surface: pygame.Surface,
        grid_box: pygame.Rect,
        timer_ratio: float,
        is_emulator: bool,
        font_sec: pygame.font.Font,
        font_body: pygame.font.Font,
        font_mono: pygame.font.Font,
        flat_tolerance_mm: float = 7.0,
        time_left_sec: float | None = None,
        time_limit_sec: float | None = None,
    ) -> None:
        """Renderiza la telemetría del Modo 2 soportando 1, 2 o 3 capas/tramos sin churn de superficies."""
        pygame.draw.rect(surface, (22, 28, 38), grid_box, border_radius=8)

        canvas_rect = pygame.Rect(grid_box.x + 4, grid_box.y + 4, grid_box.width - 8, grid_box.height - 8)
        self.telemetry_layer_canvas_rect = canvas_rect
        cw, ch = canvas_rect.width, canvas_rect.height

        if self._telemetry_canvas_surf is None or self._telemetry_canvas_surf.get_size() != (cw, ch):
            self._telemetry_canvas_surf = pygame.Surface((cw, ch))
        canvas_surf = self._telemetry_canvas_surf
        canvas_surf.fill((28, 35, 48))

        for gx in range(cw // 8, cw, max(24, cw // 8)):
            pygame.draw.line(canvas_surf, (33, 41, 56), (gx, 0), (gx, ch), 1)
        for gy in range(ch // 4, ch, max(24, ch // 4)):
            pygame.draw.line(canvas_surf, (33, 41, 56), (0, gy), (cw, gy), 1)

        layer_results, global_prog, _ = self.evaluate_all_layers()

        layers_sig = tuple(id(l) for l in self.active_layers)
        if (
            self._cached_telemetry_geometry is None
            or self._cached_telemetry_geometry.get("canvas_size") != (cw, ch)
            or self._cached_telemetry_geometry.get("layers_sig") != layers_sig
        ):
            geom_layers = []
            for idx, layer in enumerate(self.active_layers):
                mw, mh = layer.mask.get_size()
                sx = cw / float(max(1, mw))
                sy = ch / float(max(1, mh))
                outline_pts = layer.mask.outline(every=2)
                scaled_pts = [(int(px * sx), int(py * sy)) for px, py in outline_pts] if len(outline_pts) > 2 else []
                if idx == 0 and len(self.active_layers) == 2 and scaled_pts:
                    anchor = min(scaled_pts, key=lambda p: p[0] + p[1] * 0.35)
                else:
                    cx_u, cy_u = layer.centroid_uv
                    anchor = (int(cx_u * cw), int(cy_u * ch))

                base_sil = layer.mask.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
                scaled_mask_surf = pygame.transform.scale(base_sil, (cw, ch))
                geom_layers.append({
                    "scaled_pts": scaled_pts,
                    "anchor": anchor,
                    "scaled_mask_surf": scaled_mask_surf,
                    "tint_key": None,
                    "tinted_surf": None,
                })
            self._cached_telemetry_geometry = {
                "canvas_size": (cw, ch),
                "layers_sig": layers_sig,
                "layers": geom_layers,
            }

        cached_geom = self._cached_telemetry_geometry.get("layers", [])
        layer_anchors: list[tuple[int, int]] = []

        for idx, (_layer, res) in enumerate(zip(self.active_layers, layer_results)):
            g_data = cached_geom[idx] if idx < len(cached_geom) else None
            layer_anchors.append(g_data["anchor"] if g_data else (cw // 2, ch // 2))

            prog_bucket = int(round(res.progress * 20.0))  # Escalones de 5%
            q_prog = prog_bucket / 20.0

            if res.reached:
                sil_rgba = (115, 108, 44, 195)
                border_c = (255, 230, 90)
            elif res.action == "ELEVATE":
                sil_rgba = (int(68 + 115 * q_prog), int(32 + 12 * q_prog), int(48 + 8 * q_prog), 190)
                border_c = (255, 30, 39)
            else:
                sil_rgba = (int(26 - 8 * q_prog), int(64 + 98 * q_prog), int(54 + 26 * q_prog), 190)
                border_c = (0, 205, 85)

            if g_data and g_data["scaled_mask_surf"] is not None:
                t_key = (res.reached, res.action, prog_bucket)
                if g_data["tint_key"] != t_key or g_data["tinted_surf"] is None:
                    tinted = g_data["scaled_mask_surf"].copy()
                    tinted.fill(sil_rgba, special_flags=pygame.BLEND_RGBA_MULT)
                    g_data["tint_key"] = t_key
                    g_data["tinted_surf"] = tinted

                canvas_surf.blit(g_data["tinted_surf"], (0, 0))
                if g_data["scaled_pts"]:
                    pygame.draw.lines(canvas_surf, border_c, True, g_data["scaled_pts"], 2)

        self.sand_map.blit_relief_overlay(canvas_surf, flat_tolerance_mm=flat_tolerance_mm)

        if is_emulator and self.brush_cursor is not None:
            bx_n, by_n, br_n, b_btn = self.brush_cursor
            if 0.0 <= bx_n <= 1.0 and 0.0 <= by_n <= 1.0:
                px = int(bx_n * cw)
                py = int(by_n * ch)
                pr = max(6, int(br_n * min(cw, ch)))
                ring_col = (255, 110, 110) if b_btn == 1 else ((100, 235, 140) if b_btn == 3 else (180, 220, 250))
                pygame.draw.circle(canvas_surf, ring_col, (px, py), pr, 2)
                pygame.draw.circle(canvas_surf, ring_col, (px, py), 2)

        surface.blit(canvas_surf, canvas_rect.topleft)
        pygame.draw.rect(surface, (65, 80, 105), canvas_rect, 1, border_radius=6)

        # Cinta superior derecha de tiempo y progreso global
        t_rib_w = min(285, int(cw * 0.40))
        t_rib_h = 40
        t_rib_rect = pygame.Rect(canvas_rect.right - t_rib_w - 8, canvas_rect.y + 8, t_rib_w, t_rib_h)
        surface.blit(self._get_ribbon_bg(t_rib_w, t_rib_h, 228), t_rib_rect.topleft)

        t_border_c = (255, 110, 110) if timer_ratio < 0.25 else (0, 195, 235)
        pygame.draw.rect(surface, t_border_c, t_rib_rect, 1, border_radius=6)

        if time_left_sec is not None and time_limit_sec is not None:
            t_lbl = f"Tiempo: {max(0.0, time_left_sec):.1f}s / {time_limit_sec:.0f}s  |  Global: {int(global_prog * 100)}%"
        else:
            t_lbl = f"Marca Temporal: {int(timer_ratio * 100)}%  |  Global: {int(global_prog * 100)}%"
        surface.blit(font_mono.render(t_lbl, True, (180, 220, 250)), (t_rib_rect.x + 8, t_rib_rect.y + 5))

        t_bar = pygame.Rect(t_rib_rect.x + 8, t_rib_rect.bottom - 11, t_rib_rect.width - 16, 6)
        pygame.draw.rect(surface, (15, 20, 28), t_bar, border_radius=3)
        t_fill = pygame.Rect(t_bar.x, t_bar.y, int(t_bar.width * max(0.0, min(1.0, timer_ratio))), t_bar.height)
        pygame.draw.rect(surface, t_border_c, t_fill, border_radius=3)

        # Cintas de telemetría por capa/tramo (soporta 1, 2 o 3 tramos sin solaparse)
        num_layers = len(layer_results)
        if num_layers >= 3:
            rib_w = min(228, max(160, (cw - 32) // 3))
            rib_h = 68
        else:
            rib_w = min(275, int(cw * 0.38))
            rib_h = 74

        rib_bg = self._get_ribbon_bg(rib_w, rib_h, 232)

        for idx, res in enumerate(layer_results):
            if num_layers >= 3:
                spacing = (cw - 16 - rib_w * num_layers) // max(1, num_layers - 1)
                rx = canvas_rect.x + 8 + idx * (rib_w + max(6, spacing))
                ry = canvas_rect.bottom - rib_h - 8
            elif idx == 0:
                rx = canvas_rect.x + 8
                ry = canvas_rect.y + 8 if num_layers > 1 else (canvas_rect.bottom - rib_h - 8)
            else:
                rx = canvas_rect.right - rib_w - 8
                ry = canvas_rect.bottom - rib_h - 8

            rib_rect = pygame.Rect(rx, ry, rib_w, rib_h)
            border_c = (
                (255, 230, 90)
                if res.reached
                else ((255, 30, 39) if res.action == "ELEVATE" else (0, 205, 85))
            )

            if idx < len(layer_anchors):
                ax_local, ay_local = layer_anchors[idx]
                ax_screen = canvas_rect.x + max(10, min(cw - 10, ax_local))
                ay_screen = canvas_rect.y + max(10, min(ch - 10, ay_local))
                pin_start = (rib_rect.centerx, rib_rect.top if ay_screen < rib_rect.centery else rib_rect.bottom)
                pygame.draw.line(surface, border_c, pin_start, (ax_screen, ay_screen), 1)
                pygame.draw.circle(surface, border_c, (ax_screen, ay_screen), 4)
                pygame.draw.circle(surface, (255, 255, 255), (ax_screen, ay_screen), 2)

            surface.blit(rib_bg, rib_rect.topleft)
            pygame.draw.rect(surface, border_c, rib_rect, 2, border_radius=6)

            status_tag = "[OK]" if (num_layers >= 3 and res.reached) else ("[LOGRADO]" if res.reached else "[META]")
            q_lbl = f"{res.name} {status_tag}"
            surface.blit(font_sec.render(q_lbl, True, (255, 255, 255)), (rib_rect.x + 7, rib_rect.y + 4))

            curr_h = res.mean_height_mm
            mm_str = f"{curr_h:+.1f} mm | Cob: {int(res.coverage_ratio * 100)}%"
            mm_col = (
                (255, 110, 110)
                if curr_h < -flat_tolerance_mm
                else ((100, 235, 140) if curr_h > flat_tolerance_mm else (180, 220, 250))
            )
            surface.blit(font_mono.render(mm_str, True, mm_col), (rib_rect.x + 7, rib_rect.y + 21))

            act_word = "PONER" if res.action == "ELEVATE" else "SACAR"
            meta_str = f"{act_word} {res.threshold_mm:+.0f}mm ({int(res.progress * 100)}%)"
            surface.blit(font_body.render(meta_str, True, (255, 220, 110)), (rib_rect.x + 7, rib_rect.y + 38))

            bar_r = pygame.Rect(rib_rect.x + 7, rib_rect.bottom - 10, rib_rect.width - 14, 6)
            pygame.draw.rect(surface, (15, 20, 28), bar_r, border_radius=3)
            fill_r = pygame.Rect(bar_r.x, bar_r.y, int(bar_r.width * res.progress), bar_r.height)
            pygame.draw.rect(surface, border_c, fill_r, border_radius=3)
