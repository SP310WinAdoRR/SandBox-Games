"""
Módulo de Semillas Generativas y Wrapper Procedural ('core.procedural_seed').

Proporciona:
  1. 'GenerativeSeed': Encapsulación de semilla generativa determinista basada en funciones
     criptográficas de dispersión (SHA-256), derivación determinista de sub-semillas por ronda
     y metadatos de trazabilidad clínica.
  2. 'RoundLevelSpec': Especificación inmutable de configuración para cada ronda (incluyendo
     niveles especiales de figuras superpuestas y caminos trazables con calibración de talud).
  3. 'ProceduralGameWrapper': Wrapper (patrón Decorator) que envuelve instancias de 'ISandboxGame',
     inyectando la semilla generativa, orquestando la progresión procedural de niveles
     estándar y especiales, y enriqueciendo la telemetría clínica con trazabilidad reproducible.
"""
from __future__ import annotations
import hashlib
import os
import random
import time
from dataclasses import dataclass, field
from typing import Any
import pygame

from core.contracts import ISandboxGame


@dataclass
class GenerativeSeed:
    """
    Representación inmutable y trazable de una semilla generativa determinista.
    
    Acepta:
      - Números enteros (ej. 777, 999).
      - Cadenas de caracteres clínicas (ej. "PACIENTE_01_FASE1", "REHAB-2026-A").
      - Generación automática con marca temporal y entropía alfanumérica si el valor es None.
    
    A diferencia de la función hash() nativa de Python (cuyo algoritmo SipHash cambia en cada
    ejecución por motivos de seguridad), este módulo emplea SHA-256 para asegurar reproducibilidad
    idéntica entre distintas plataformas, arquitecturas de procesador y ejecuciones independientes.
    """
    raw_value: str | int
    seed_str: str = field(init=False)
    numeric_seed: int = field(init=False)
    entropy_hex: str = field(init=False)
    created_at: str = field(init=False)

    def __init__(self, value: str | int | None = None):
        """
        Inicializa la semilla generativa y calcula su resumen SHA-256.

        Args:
            value (str | int | None): Valor semilla inicial. Si es None, genera un identificador único con timestamp.
        """
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")
        self.created_at = now_str
        
        if value is None:
            token = os.urandom(4).hex().upper()
            self.raw_value = f"SEED-{time.strftime('%Y%m%d')}-{token}"
        else:
            self.raw_value = value

        self.seed_str = str(self.raw_value)
        digest = hashlib.sha256(self.seed_str.encode("utf-8")).hexdigest()
        self.entropy_hex = digest[:16].upper()
        self.numeric_seed = int(digest[:16], 16)

    def get_rng(self) -> random.Random:
        """
        Retorna un generador pseudoaleatorio independiente de 'random.Random' derivado de la semilla.

        Returns:
            random.Random: Instancia aislada del generador estocástico.
        """
        return random.Random(self.numeric_seed)

    def derive_round_seed(self, round_number: int) -> GenerativeSeed:
        """
        Deriva de forma determinista una sub-semilla para una ronda específica.
        Garantiza que la ronda N sea reproducible incluso si se ejecuta de forma aislada.

        Args:
            round_number (int): Número de ronda o nivel a derivar.

        Returns:
            GenerativeSeed: Sub-semilla asociada a la ronda.
        """
        sub_str = f"{self.seed_str}::ROUND_{round_number}"
        return GenerativeSeed(sub_str)

    def to_dict(self) -> dict[str, Any]:
        """
        Exporta los metadatos de la semilla a un diccionario serializable.

        Returns:
            dict[str, Any]: Representación con texto de semilla, entero numérico, hash hexadecimal y timestamp.
        """
        return {
            "seed_str": self.seed_str,
            "numeric_seed": self.numeric_seed,
            "entropy_hex": self.entropy_hex,
            "created_at": self.created_at,
        }

    def __repr__(self) -> str:
        return f"GenerativeSeed('{self.seed_str}', hex={self.entropy_hex})"


@dataclass
class RoundLevelSpec:
    """
    Especificación de configuración generada proceduralmente para una ronda terapéutica.

    Attributes:
        round_number (int): Número ordinal de la ronda.
        cols (int): Columnas de la cuadrícula de trabajo.
        rows (int): Filas de la cuadrícula de trabajo.
        active_targets (dict[int, tuple[str, float]]): Metas activas {indice_celda: (accion, umbral_mm)}.
        time_limit (float): Tiempo límite asignado en segundos.
        round_seed (GenerativeSeed): Sub-semilla determinista utilizada en la generación de la ronda.
        special_phase (str | None): Modalidad especial activa ('BOSS_SHAPE', 'WINDING_PATH' o None).
        special_archetype (str | None): Nombre del arquetipo geométrico de la figura o camino.
        composite_shape (Any | None): Instancia de 'CompositeTherapeuticShape' asociada.
        overlap_margin_px (float): Margen radial o semiancho efectivo en píxeles.
        sand_tolerance_pct (float): Tolerancia porcentual calibrada por área y talud (0.15 a 0.40).
        sand_tolerance_mm (float): Tolerancia física equivalente en milímetros.
    """
    round_number: int
    cols: int
    rows: int
    active_targets: dict[int, tuple[str, float]]
    time_limit: float
    round_seed: GenerativeSeed
    special_phase: str | None = None
    special_archetype: str | None = None
    composite_shape: Any | None = None
    overlap_margin_px: float = 0.0
    sand_tolerance_pct: float = 0.25
    sand_tolerance_mm: float = 7.0


class ProceduralGameWrapper(ISandboxGame):
    """
    Wrapper (patrón Decorator) que envuelve cualquier instancia de 'ISandboxGame'.
    
    Inyecta la semilla generativa procedural determinista, gobierna la transición entre niveles
    estándar y fases especiales (figuras superpuestas y caminos continuos), sincroniza las
    dimensiones topográficas y superpone la trazabilidad clínica en pantalla.
    """
    SPECIAL_ROUND_INTERVAL = 3  # Intervalo de activación de niveles especiales (rondas 3, 6, 9, ...)
    SPECIAL_GRID_COLS = 16      # Resolución topográfica fina para esculpido de figuras especiales
    SPECIAL_GRID_ROWS = 12

    def __init__(self, game: ISandboxGame, seed: GenerativeSeed | str | int | None = None):
        """
        Inicializa el wrapper decorador sobre el juego base.

        Args:
            game (ISandboxGame): Instancia del videojuego terapéutico a envolver.
            seed (GenerativeSeed | str | int | None): Semilla inicial o generador determinista.
        """
        self.wrapped_game = game
        self.seed = seed if isinstance(seed, GenerativeSeed) else GenerativeSeed(seed)
        self.round_history: list[RoundLevelSpec] = []
        self._last_intercepted_round = 0
        self._manual_variation_counter = 0

        self._inject_seed_into_game()

    def _inject_seed_into_game(self) -> None:
        """
        Inyecta los atributos de semilla y generadores pseudoaleatorios deterministas en el juego subyacente.
        """
        game = self.wrapped_game
        setattr(game, "session_seed", self.seed.numeric_seed)
        setattr(game, "generative_seed", self.seed)
        setattr(game, "rng", self.seed.get_rng())
        setattr(game, "procedural_wrapper", self)

        metrics_mgr = getattr(game, "metrics", None)
        if metrics_mgr and hasattr(metrics_mgr, "session"):
            metrics_mgr.session.seed = self.seed.seed_str
            setattr(metrics_mgr.session, "seed_hex", self.seed.entropy_hex)

    def set_seed(self, new_seed: GenerativeSeed | str | int) -> None:
        """
        Actualiza la semilla activa, reinicia el historial procedural e inicia una nueva partida.

        Args:
            new_seed (GenerativeSeed | str | int): Nueva semilla generativa a asignar.
        """
        self.seed = new_seed if isinstance(new_seed, GenerativeSeed) else GenerativeSeed(new_seed)
        self.round_history.clear()
        self._last_intercepted_round = 0
        self._manual_variation_counter = 0
        self._inject_seed_into_game()
        if hasattr(self.wrapped_game, "start_new_game"):
            self.wrapped_game.start_new_game()

    def _select_special_phase_for_round(self, round_num: int, rng: random.Random) -> str | None:
        """
        Determina deterministamente si la ronda corresponde a una fase especial y su arquetipo,
        alternando de forma equilibrada entre figuras superpuestas ('BOSS_SHAPE') y caminos ('WINDING_PATH').

        Args:
            round_num (int): Número de ronda a evaluar.
            rng (random.Random): Generador pseudoaleatorio derivado de la sub-semilla.

        Returns:
            str | None: 'BOSS_SHAPE', 'WINDING_PATH' o None si es una ronda estándar.
        """
        if round_num <= 0 or (round_num % self.SPECIAL_ROUND_INTERVAL) != 0:
            return None

        milestone_idx = round_num // self.SPECIAL_ROUND_INTERVAL
        base_parity = self.seed.numeric_seed % 2
        if (milestone_idx + base_parity) % 2 == 0:
            return "BOSS_SHAPE"
        return "WINDING_PATH"

    def generate_procedural_round(
        self,
        round_num: int,
        force_special: str | None = None,
        variation_idx: int = 0,
    ) -> RoundLevelSpec:
        """
        Construye proceduralmente la especificación determinista para una ronda dada.

        Args:
            round_num (int): Número de ronda a generar.
            force_special (str | None): Forzar fase especial ('BOSS_SHAPE', 'WINDING_PATH', 'NONE' o None para automático).
            variation_idx (int): Índice de variación para alternar opciones manuales sin perder reproducibilidad.

        Returns:
            RoundLevelSpec: Especificación completa con metas, dimensiones, tolerancias y geometrías.
        """
        base_round_seed = self.seed.derive_round_seed(round_num)
        if variation_idx > 0:
            round_seed = GenerativeSeed(f"{base_round_seed.seed_str}::VAR_{variation_idx}")
        else:
            round_seed = base_round_seed
        rng = round_seed.get_rng()

        cfg = getattr(getattr(self.wrapped_game, "config_mgr", None), "config", None)

        # 1. Determinar modalidad de ronda (Estándar o Especial)
        if force_special == "NONE":
            special_phase = None
        elif force_special is not None:
            special_phase = force_special
        else:
            special_phase = self._select_special_phase_for_round(round_num, rng)

        # 2. Resolución de cuadrícula según progresión del perfil .env
        if cfg:
            if cfg.MAX_GRID_STAGE <= 1 or round_num <= 4:
                cols, rows = cfg.INITIAL_COLS, cfg.INITIAL_ROWS
            elif cfg.MAX_GRID_STAGE == 2 or round_num <= 8:
                cols, rows = max(cfg.INITIAL_COLS, 4), max(cfg.INITIAL_ROWS, 2)
            else:
                cols, rows = max(cfg.INITIAL_COLS, 4), max(cfg.INITIAL_ROWS, 4)
        else:
            cols, rows = self.wrapped_game.grid_shape

        # En fases especiales, activar resolución topográfica fina para esculpido detallado
        if special_phase is not None:
            cols = max(cols, self.SPECIAL_GRID_COLS)
            rows = max(rows, self.SPECIAL_GRID_ROWS)

        # Tiempo límite base con decaimiento por ronda
        if cfg:
            decay = max(0, round_num - 1) * cfg.TIME_DECAY_PER_ROUND
            base_time_limit = max(cfg.MIN_TIME_LIMIT_SEC, cfg.BASE_TIME_LIMIT_SEC - decay)
        else:
            base_time_limit = 15.0

        # 3. Construcción de Nivel Especial mediante fábricas modulares
        if special_phase in ("BOSS_SHAPE", "WINDING_PATH"):
            from games.quadrant_game.shape_factory import TherapeuticShapeFactory, TherapeuticPathFactory

            extra_mm = (max(0, round_num - 1) * cfg.THRESHOLD_STEP_PER_ROUND_MM) if cfg else 0.0
            base_elev = (cfg.ELEVATE_THRESHOLD_MM + extra_mm) if cfg else 32.0
            base_dig = (cfg.DIG_THRESHOLD_MM - extra_mm) if cfg else -25.0
            act_cat = getattr(cfg, "ACTION_CATEGORY", "AMBOS") if cfg else "AMBOS"

            if special_phase == "BOSS_SHAPE":
                shape_factory = TherapeuticShapeFactory(screen_w=800, screen_h=600, seed=round_seed)
                archetype_pool = ["CONCENTRIC_BOSS", "POLYGON_NESTED", "ISLAND_CRATER"]
                chosen_arch = rng.choice(archetype_pool)
                comp_shape = shape_factory.create_figure(archetype=chosen_arch)
            else:
                path_factory = TherapeuticPathFactory(screen_w=800, screen_h=600, seed=round_seed)
                comp_shape = path_factory.create_path(archetype="WINDING_PATH")

            targets = comp_shape.sample_grid_targets(
                cols=cols,
                rows=rows,
                base_elevate_mm=base_elev,
                base_dig_mm=base_dig,
                action_category=act_cat,
            )

            # Bonificación temporal calibrada por el área superficial de la silueta
            area_bonus_sec = min(8.0, max(3.0, (comp_shape.effective_area_px / 18000.0) * 2.2))
            time_limit = round(base_time_limit + area_bonus_sec, 2)

            return RoundLevelSpec(
                round_number=round_num,
                cols=cols,
                rows=rows,
                active_targets=targets,
                time_limit=time_limit,
                round_seed=round_seed,
                special_phase=special_phase,
                special_archetype=comp_shape.name,
                composite_shape=comp_shape,
                overlap_margin_px=round(comp_shape.overlap_margin_px, 1),
                sand_tolerance_pct=comp_shape.tolerance_percent,
                sand_tolerance_mm=comp_shape.sand_tolerance_mm,
            )

        # 4. Construcción de Nivel Estándar por Cuadrantes
        num_cells = cols * rows
        max_sim = getattr(cfg, "MAX_SIMULTANEOUS_TARGETS", 1) if cfg else 1
        bimanual_cat = getattr(cfg, "BIMANUAL_CATEGORY", "MIXTO") if cfg else "MIXTO"

        if bimanual_cat == "UNIMANUAL" or max_sim <= 1:
            target_count = 1
        elif bimanual_cat == "BIMANUAL":
            target_count = max(1, min(num_cells, max_sim))
        else:
            target_count = 1 if round_num <= 2 else rng.randint(1, max(1, min(num_cells, max_sim)))

        chosen_cells = rng.sample(range(num_cells), k=target_count)

        targets = {}
        for c_idx in chosen_cells:
            if cfg:
                if cfg.ACTION_CATEGORY == "PONER":
                    act = "ELEVATE"
                elif cfg.ACTION_CATEGORY == "SACAR":
                    act = "DIG"
                else:
                    act = "ELEVATE" if round_num <= 2 else rng.choice(["ELEVATE", "DIG"])

                extra_mm = max(0, round_num - 1) * cfg.THRESHOLD_STEP_PER_ROUND_MM
                thresh = (cfg.ELEVATE_THRESHOLD_MM + extra_mm) if act == "ELEVATE" else (cfg.DIG_THRESHOLD_MM - extra_mm)
            else:
                act = rng.choice(["ELEVATE", "DIG"])
                thresh = 35.0 if act == "ELEVATE" else -35.0

            targets[c_idx] = (act, thresh)

        flat_tol = getattr(cfg, "FLAT_TOLERANCE_MM", 7.0) if cfg else 7.0
        return RoundLevelSpec(
            round_number=round_num,
            cols=cols,
            rows=rows,
            active_targets=targets,
            time_limit=base_time_limit,
            round_seed=round_seed,
            special_phase=None,
            special_archetype=None,
            composite_shape=None,
            overlap_margin_px=0.0,
            sand_tolerance_pct=0.25,
            sand_tolerance_mm=flat_tol,
        )

    def _apply_spec_to_game(self, spec: RoundLevelSpec) -> None:
        """
        Aplica los parámetros de la especificación procedural sobre el juego envuelto.
        """
        game = self.wrapped_game

        if hasattr(game, "cols") and hasattr(game, "rows"):
            if (game.cols, game.rows) != (spec.cols, spec.rows):
                game.cols, game.rows = spec.cols, spec.rows
                if hasattr(game, "provider"):
                    game.provider.set_grid_size(game.cols, game.rows)
                if hasattr(game, "bridge"):
                    game.bridge.send_grid_setup(game.cols, game.rows)

        if hasattr(game, "active_targets"):
            game.active_targets = dict(spec.active_targets)
            if spec.active_targets:
                prim_q = next(iter(spec.active_targets))
                game.target_quadrant = prim_q
                game.target_action, game.target_threshold = spec.active_targets[prim_q]

        if hasattr(game, "time_limit"):
            game.time_limit = spec.time_limit
        if hasattr(game, "time_left") and getattr(game, "state", "") == getattr(game, "STATE_PREPARE_FLAT", ""):
            game.time_left = spec.time_limit

        # Inyección de metadatos de nivel especial
        setattr(game, "active_special_phase", spec.special_phase)
        setattr(game, "active_special_archetype", spec.special_archetype)
        setattr(game, "active_special_shape", spec.composite_shape)
        setattr(game, "active_overlap_margin_px", spec.overlap_margin_px)
        setattr(game, "active_sand_tolerance_pct", spec.sand_tolerance_pct)
        setattr(game, "active_sand_tolerance_mm", spec.sand_tolerance_mm)

        if spec.composite_shape is not None and hasattr(spec.composite_shape, "get_telemetry_zones"):
            zones = spec.composite_shape.get_telemetry_zones(spec.cols, spec.rows, spec.active_targets)
            setattr(game, "active_telemetry_zones", zones)
        else:
            setattr(game, "active_telemetry_zones", [])

    def _sync_procedural_generation(self) -> None:
        """
        Detecta cambios de ronda en el juego subyacente y aplica la especificación determinista correspondiente.
        """
        curr_round = getattr(self.wrapped_game, "round_number", 0)
        if curr_round > 0 and curr_round != self._last_intercepted_round:
            if curr_round < self._last_intercepted_round:
                self.round_history.clear()
            self._last_intercepted_round = curr_round
            spec = self.generate_procedural_round(curr_round)
            self.round_history.append(spec)
            self._apply_spec_to_game(spec)

    def trigger_special_round(self, special_type: str = "BOSS_SHAPE", cycle_variation: bool = False) -> RoundLevelSpec:
        """
        Fuerza la activación de un nivel especial procedural en la ronda actual con determinismo estricto.

        Args:
            special_type (str): Tipo de nivel especial ('BOSS_SHAPE' o 'WINDING_PATH').
            cycle_variation (bool): Si es True, incrementa el índice de variación para explorar arquetipos alternos.

        Returns:
            RoundLevelSpec: Especificación del nivel especial generado.
        """
        curr_round = max(1, getattr(self.wrapped_game, "round_number", 1))
        if getattr(self.wrapped_game, "round_number", 0) == 0 and hasattr(self.wrapped_game, "start_new_game"):
            self.wrapped_game.start_new_game()
            curr_round = max(1, getattr(self.wrapped_game, "round_number", 1))

        if cycle_variation:
            var_idx = self._manual_variation_counter
            self._manual_variation_counter += 1
        else:
            var_idx = 0

        spec = self.generate_procedural_round(curr_round, force_special=special_type, variation_idx=var_idx)
        self._last_intercepted_round = curr_round
        if self.round_history:
            self.round_history[-1] = spec
        else:
            self.round_history.append(spec)
        self._apply_spec_to_game(spec)

        if hasattr(self.wrapped_game, "provider") and hasattr(self.wrapped_game.provider, "reset"):
            self.wrapped_game.provider.reset()
        if hasattr(self.wrapped_game, "_start_active_phase"):
            self.wrapped_game._start_active_phase()

        if hasattr(self.wrapped_game, "show_toast"):
            self.wrapped_game.show_toast(
                f"Nivel Especial: {spec.special_archetype} (Margen: {spec.overlap_margin_px:.0f}px | Tol: ±{int(spec.sand_tolerance_pct*100)}%)"
            )
        return spec

    def trigger_normal_round(self) -> RoundLevelSpec:
        """
        Restaura o genera una ronda estándar de cuadrículas discretas en la ronda actual.

        Returns:
            RoundLevelSpec: Especificación del nivel estándar generado.
        """
        curr_round = max(1, getattr(self.wrapped_game, "round_number", 1))
        if getattr(self.wrapped_game, "round_number", 0) == 0 and hasattr(self.wrapped_game, "start_new_game"):
            self.wrapped_game.start_new_game()
            curr_round = max(1, getattr(self.wrapped_game, "round_number", 1))

        spec = self.generate_procedural_round(curr_round, force_special="NONE")
        self._last_intercepted_round = curr_round
        if self.round_history:
            self.round_history[-1] = spec
        else:
            self.round_history.append(spec)
        self._apply_spec_to_game(spec)
        if hasattr(self.wrapped_game, "provider") and hasattr(self.wrapped_game.provider, "reset"):
            self.wrapped_game.provider.reset()
        if hasattr(self.wrapped_game, "_start_active_phase"):
            self.wrapped_game._start_active_phase()
        if hasattr(self.wrapped_game, "show_toast"):
            self.wrapped_game.show_toast(f"Modo Cuadrantes Estándar ({spec.cols}x{spec.rows})")
        return spec

    # -------------------------------------------------------------------------
    # Delegación e Implementación de ISandboxGame
    # -------------------------------------------------------------------------

    @property
    def title(self) -> str:
        return f"{self.wrapped_game.title} [Semilla: {self.seed.seed_str}]"

    @property
    def grid_shape(self) -> tuple[int, int]:
        return self.wrapped_game.grid_shape

    def get_network_config(self) -> tuple[str, int, int]:
        return self.wrapped_game.get_network_config()

    def can_exit_on_escape(self) -> bool:
        return self.wrapped_game.can_exit_on_escape()

    def handle_key_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and self.can_exit_on_escape():
            if event.key == pygame.K_f:
                self.trigger_special_round("BOSS_SHAPE", cycle_variation=True)
                return
            elif event.key == pygame.K_c:
                self.trigger_special_round("WINDING_PATH", cycle_variation=True)
                return
            elif event.key == pygame.K_n:
                self.trigger_normal_round()
                return
        self.wrapped_game.handle_key_event(event)
        self._sync_procedural_generation()

    def handle_inspector_click(self, mx: int, my: int) -> bool:
        consumed = self.wrapped_game.handle_inspector_click(mx, my)
        self._sync_procedural_generation()
        return consumed

    def update(self, dt: float) -> None:
        self._sync_procedural_generation()
        self.wrapped_game.update(dt)
        self._sync_procedural_generation()

    def render_inspector(self, surface: pygame.Surface, is_emulator: bool = False) -> None:
        self.wrapped_game.render_inspector(surface, is_emulator=is_emulator)
        self._render_seed_badge_inspector(surface)

    def render_projection(self, surface: pygame.Surface) -> None:
        self.wrapped_game.render_projection(surface)
        self._render_seed_hud_watermark(surface)

    def shutdown(self) -> None:
        metrics_mgr = getattr(self.wrapped_game, "metrics", None)
        if metrics_mgr and hasattr(metrics_mgr, "session"):
            metrics_mgr.session.seed = self.seed.seed_str
        self.wrapped_game.shutdown()

    # -------------------------------------------------------------------------
    # Superposiciones Gráficas de Trazabilidad
    # -------------------------------------------------------------------------

    def _render_seed_badge_inspector(self, surface: pygame.Surface) -> None:
        """
        Dibuja una insignia con la semilla activa y modo procedural en la consola clínica del supervisor.
        """
        font_badge = getattr(self, "_font_badge_cache", None)
        if font_badge is None:
            font_badge = pygame.font.SysFont("Arial", 11, bold=True)
            self._font_badge_cache = font_badge
        w, _ = surface.get_size()
        spec_arch = getattr(self.wrapped_game, "active_special_archetype", None)
        if spec_arch:
            tol_pct = int(getattr(self.wrapped_game, "active_sand_tolerance_pct", 0.25) * 100)
            margin_px = getattr(self.wrapped_game, "active_overlap_margin_px", 0.0)
            badge_text = f"SEMILLA: {self.seed.seed_str} | ESPECIAL: {spec_arch} (Margen:{margin_px:.0f}px Tol:±{tol_pct}%)"
            border_col = (255, 195, 50)
            text_col = (255, 230, 120)
        else:
            badge_text = f"SEMILLA: {self.seed.seed_str} | HASH: {self.seed.entropy_hex} [TRAZABLE]"
            border_col = (0, 180, 220)
            text_col = (0, 240, 255)

        badge_s = font_badge.render(badge_text, True, text_col)
        bg_w = badge_s.get_width() + 16
        badge_rect = pygame.Rect(w - bg_w - 14, 50, bg_w, 20)
        pygame.draw.rect(surface, (12, 18, 28), badge_rect, border_radius=4)
        pygame.draw.rect(surface, border_col, badge_rect, 1, border_radius=4)
        surface.blit(badge_s, (badge_rect.x + 8, badge_rect.y + 3))

    def _render_seed_hud_watermark(self, surface: pygame.Surface) -> None:
        """
        Superpone una marca visual sutil con el identificador de la semilla en la proyección para registro audiovisual.
        """
        _, h = surface.get_size()
        font_hud = getattr(self, "_font_hud_cache", None)
        if font_hud is None:
            font_hud = pygame.font.SysFont("Arial", 10, bold=True)
            self._font_hud_cache = font_hud
        spec_arch = getattr(self.wrapped_game, "active_special_archetype", None)
        if spec_arch:
            text = f"ID SEMILLA: {self.seed.seed_str} | MODO: {spec_arch}"
        else:
            text = f"ID SEMILLA: {self.seed.seed_str}"
        shadow = font_hud.render(text, True, (0, 0, 0))
        shadow.set_alpha(90)
        fg = font_hud.render(text, True, (255, 255, 255))
        fg.set_alpha(110)
        x, y = 16, h - 18
        surface.blit(shadow, (x + 1, y + 1))
        surface.blit(fg, (x, y))


def wrap_with_procedural_seed(
    game: ISandboxGame,
    seed: GenerativeSeed | str | int | None = None
) -> ProceduralGameWrapper:
    """
    Fábrica de conveniencia para decorar un juego con soporte de generación procedural determinista.

    Args:
        game (ISandboxGame): Juego base a decorar.
        seed (GenerativeSeed | str | int | None): Semilla inicial.

    Returns:
        ProceduralGameWrapper: Instancia decorada lista para su ejecución.
    """
    return ProceduralGameWrapper(game=game, seed=seed)
