"""
Juego Terapéutico con Herencia Directa de los 2 Modos del Motor:
  1. Modo Cuadrículas ('QuadrantTherapyGame' - 'RENDER_MODE_GRID'):
     Mantiene el juego clásico de cuadrantes completamente aislado e intacto.
  2. Modo Capas y Lectura Rasterizada ('LayeredRendererMixin' - 'RENDER_MODE_LAYERS'):
     Evalúa figuras superpuestas ('TherapeuticShapeFactory') y caminos trazables
     ('TherapeuticPathFactory') sobre un mapa continuo de arena ('ContinuousSandMap')
     mediante máscaras ('RasterMaskLayer'), sin emplear cuadrículas.
"""
from __future__ import annotations
import time
import pygame

from core.contracts import ISandInputPort, IProjectionOutputPort
from core.layers import LayeredRendererMixin, RasterMaskLayer
from core.procedural_seed import GenerativeSeed, RoundLevelSpec
from .config_manager import ConfigManager
from .game import QuadrantTherapyGame
from .metrics import RoundMetric, TherapyMetricsManager
from .shape_factory import TherapeuticShapeFactory, TherapeuticPathFactory


class LayeredQuadrantTherapyGame(QuadrantTherapyGame, LayeredRendererMixin):
    """
    Controlador unificado del juego terapéutico con soporte dual de renderizado:

    Hereda directamente de:
      - 'QuadrantTherapyGame' (Modo 1: Cuadrículas discretas estándar).
      - 'LayeredRendererMixin' (Modo 2: Capas rasterizadas sobre mapa continuo de arena).

    Características principales:
      1. Generación Procedural Determinista: integra 'GenerativeSeed' para derivar
         especificaciones de nivel ('RoundLevelSpec') idénticas y reproducibles.
      2. Conmutación Dinámica de Modo: alterna de forma transparente entre cuadrículas
         regulares y figuras/caminos especiales cada 'SPECIAL_ROUND_INTERVAL' rondas.
      3. Vinculación con Mapa Continuo: si el puerto de entrada admite 'bind_sand_map',
         enlaza 'ContinuousSandMap' permitiendo esculpido interactivo mediante pincel radial.
    """

    SPECIAL_ROUND_INTERVAL = 3
    RASTER_MAP_W = 160
    RASTER_MAP_H = 120

    def __init__(
        self,
        input_port: ISandInputPort,
        output_port: IProjectionOutputPort,
        config_mgr: ConfigManager | None = None,
        patient_id: str = "PACIENTE_01",
        session_seed: GenerativeSeed | str | int | None = None,
    ):
        """
        Inicializa la instancia del juego con herencia dual y semilla generativa.

        Args:
            input_port (ISandInputPort): Adaptador para lectura de elevaciones de arena.
            output_port (IProjectionOutputPort): Adaptador para emisión de comandos visuales OSC.
            config_mgr (ConfigManager | None): Gestor de configuración clínica y de dificultad.
            patient_id (str): Identificador del paciente para registro clínico y telemetría.
            session_seed (GenerativeSeed | str | int | None): Semilla para generación determinista.
        """
        seed_obj = session_seed if isinstance(session_seed, GenerativeSeed) else GenerativeSeed(session_seed)
        super().__init__(
            input_port=input_port,
            output_port=output_port,
            config_mgr=config_mgr,
            patient_id=patient_id,
            session_seed=seed_obj,
        )
        self.init_layered_engine(map_w=self.RASTER_MAP_W, map_h=self.RASTER_MAP_H)
        self.seed: GenerativeSeed = seed_obj
        self.is_custom_seed: bool = session_seed is not None
        self.round_history: list[RoundLevelSpec] = []
        self._manual_variation_counter: int = 0
        self.session_mode: str = "PROGRESSIVE"  # PROGRESSIVE | GRID_ONLY | BOSS_SHAPE | WINDING_PATH

        # Si el adaptador de entrada soporta vincularse al mapa continuo de arena, enlazarlo
        if hasattr(self.provider, "bind_sand_map"):
            self.provider.bind_sand_map(self.sand_map)

    def set_session_mode(self, mode: str) -> None:
        """Define la modalidad terapéutica de progresión para la partida."""
        valid = {"PROGRESSIVE", "GRID_ONLY", "BOSS_SHAPE", "WINDING_PATH"}
        self.session_mode = mode if mode in valid else "PROGRESSIVE"
        if self.is_match_started and self.state in (self.STATE_PREPARE_FLAT, self.STATE_ROUND_ACTIVE):
            if self.session_mode == "GRID_ONLY":
                self.trigger_normal_round()
            elif self.session_mode in ("BOSS_SHAPE", "WINDING_PATH"):
                self.trigger_special_round(self.session_mode, cycle_variation=False)

    def set_session_seed(
        self,
        new_seed: GenerativeSeed | str | int | None,
        restart_match: bool | None = None,
        is_custom: bool | None = None,
    ) -> GenerativeSeed:
        """Actualiza la semilla procedural en ambos motores (Cuadrículas + Capas) y reinicia la partida."""
        was_started = self.is_match_started
        if self.metrics.session.rounds:
            self.metrics.export_session()

        seed_obj = new_seed if isinstance(new_seed, GenerativeSeed) else GenerativeSeed(new_seed)
        self.generative_seed = seed_obj
        self.session_seed = seed_obj.numeric_seed
        self.seed = seed_obj
        self.is_custom_seed = (new_seed is not None) if is_custom is None else bool(is_custom)
        self.rng = seed_obj.get_rng()
        self.round_history.clear()
        self._manual_variation_counter = 0
        self._cached_wm_entry = None
        self._cached_layer_eval = None
        self._cached_telemetry_geometry = None
        self.metrics = TherapyMetricsManager(patient_id=self.metrics.patient_id, seed=seed_obj.seed_str)
        self.provider.reset()
        self.sand_map.reset()

        should_restart = was_started if restart_match is None else bool(restart_match)
        if should_restart:
            self.start_new_game()
            self.show_toast(f"Partida reiniciada con semilla: {seed_obj.seed_str}")
        else:
            self.round_number = 0
            self.score = 0
            self.hold_elapsed = 0.0
            self.active_targets.clear()
            self.render_mode = self.RENDER_MODE_GRID
            self.active_layers = []
            self.active_composite_shape = None
            self.active_layer_phase = None
            self.active_layer_archetype = None
            self.state = self.STATE_WELCOME
            self.show_toast(f"Semilla configurada: {seed_obj.seed_str}")
        return seed_obj

    def reset_to_welcome(self) -> None:
        """Restablece completamente la sesión de juego (Modo 1 y Modo 2) de vuelta al menú inicial."""
        super().reset_to_welcome()
        self.round_history.clear()
        self._manual_variation_counter = 0
        self.render_mode = self.RENDER_MODE_GRID
        self.active_layers = []
        self.active_composite_shape = None
        self.active_layer_phase = None
        self.active_layer_archetype = None
        self._cached_layer_eval = None
        self._cached_telemetry_geometry = None
        self.sand_map.reset()

    @property
    def title(self) -> str:
        """
        Título descriptivo del juego (solo muestra la semilla si fue personalizada explícitamente).
        """
        base_t = super().title
        if self.is_custom_seed:
            return f"{base_t} [Semilla: {self.seed.seed_str}]"
        return base_t

    # =========================================================================
    # GENERACIÓN PROCEDURAL DETERMINISTA POR RONDA (CUADRÍCULAS vs CAPAS)
    # =========================================================================
    def _select_special_phase_for_round(self, round_num: int) -> str | None:
        """
        Determina si una ronda corresponde a una fase especial según el intervalo configurado.

        Utiliza la paridad de la semilla generativa y el índice del hito para alternar
        de forma determinista entre figuras ('BOSS_SHAPE') y caminos ('WINDING_PATH').

        Args:
            round_num (int): Número ordinal de la ronda a consultar.

        Returns:
            str | None: 'BOSS_SHAPE', 'WINDING_PATH' o None si es una ronda de cuadrícula regular.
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
        Genera la especificación determinista ('RoundLevelSpec') para la ronda indicada.

        Modos de operación:
          - Modo 1 (Cuadrículas Estándar): calcula dimensiones de grilla según la progresión
            del juego ('MAX_GRID_STAGE'), selecciona celdas activas con base en la categoría
            bimanual y asigna umbrales de elevación o excavación con incremento gradual.
          - Modo 2 (Capas Rasterizadas): instancia la factoría correspondiente ('TherapeuticShapeFactory'
            o 'TherapeuticPathFactory'), construye la figura o camino continuo, genera las máscaras
            binarias de capa ('RasterMaskLayer') y asigna márgenes de tolerancia geométrica.

        Args:
            round_num (int): Número ordinal de la ronda.
            force_special (str | None): Fuerza un tipo especial ('BOSS_SHAPE', 'WINDING_PATH')
                o 'NONE' para forzar cuadrícula estándar. Si es None, decide automáticamente.
            variation_idx (int): Índice de variación para diversificar figuras sin alterar la semilla raíz.

        Returns:
            RoundLevelSpec: Objeto inmutable con los metadatos y capas del nivel generado.
        """
        base_round_seed = self.seed.derive_round_seed(round_num)
        if variation_idx > 0:
            round_seed = GenerativeSeed(f"{base_round_seed.seed_str}::VAR_{variation_idx}")
        else:
            round_seed = base_round_seed
        rng = round_seed.get_rng()
        cfg = self.config_mgr.config

        if force_special == "NONE":
            special_phase = None
        elif force_special is not None:
            special_phase = force_special
        elif self.session_mode == "GRID_ONLY":
            special_phase = None
        elif self.session_mode in ("BOSS_SHAPE", "WINDING_PATH"):
            special_phase = self.session_mode
        else:
            special_phase = self._select_special_phase_for_round(round_num)

        # Dimensiones del Modo 1 (Cuadrículas) intactas
        if cfg.MAX_GRID_STAGE <= 1 or round_num <= 4:
            cols, rows = cfg.INITIAL_COLS, cfg.INITIAL_ROWS
        elif cfg.MAX_GRID_STAGE == 2 or round_num <= 8:
            cols, rows = max(cfg.INITIAL_COLS, 4), max(cfg.INITIAL_ROWS, 2)
        else:
            cols, rows = max(cfg.INITIAL_COLS, 4), max(cfg.INITIAL_ROWS, 4)

        decay = max(0, round_num - 1) * cfg.TIME_DECAY_PER_ROUND
        base_time_limit = max(cfg.MIN_TIME_LIMIT_SEC, cfg.BASE_TIME_LIMIT_SEC - decay)

        # --- MODO 2: CAPAS RASTERIZADAS (NIVELES ESPECIALES) ---
        if special_phase in ("BOSS_SHAPE", "WINDING_PATH"):
            if not hasattr(self.provider, "bind_sand_map") and not hasattr(self.provider, "sync_to_sand_map"):
                cols, rows = 16, 12
            extra_mm = max(0, round_num - 1) * cfg.THRESHOLD_STEP_PER_ROUND_MM
            base_elev = cfg.ELEVATE_THRESHOLD_MM + extra_mm
            base_dig = cfg.DIG_THRESHOLD_MM - extra_mm
            act_cat = cfg.ACTION_CATEGORY

            if special_phase == "BOSS_SHAPE":
                shape_factory = TherapeuticShapeFactory(screen_w=800, screen_h=600, seed=round_seed)
                archetype_pool = ["CONCENTRIC_BOSS", "POLYGON_NESTED", "ISLAND_CRATER"]
                chosen_arch = rng.choice(archetype_pool)
                comp_shape = shape_factory.create_figure(archetype=chosen_arch)
            else:
                path_factory = TherapeuticPathFactory(screen_w=800, screen_h=600, seed=round_seed)
                comp_shape = path_factory.create_path(archetype="WINDING_PATH")

            raster_layers = comp_shape.build_raster_layers(
                raster_size=(self.RASTER_MAP_W, self.RASTER_MAP_H),
                base_elevate_mm=base_elev,
                base_dig_mm=base_dig,
                action_category=act_cat,
            )

            # Mantenemos sample_grid_targets solo como metadato de compatibilidad en RoundLevelSpec
            targets = comp_shape.sample_grid_targets(
                cols=4,
                rows=4,
                base_elevate_mm=base_elev,
                base_dig_mm=base_dig,
                action_category=act_cat,
            )

            time_limit = round(max(cfg.MIN_TIME_LIMIT_SEC, float(cfg.SPECIAL_TIME_LIMIT_SEC)), 2)

            spec = RoundLevelSpec(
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
            setattr(spec, "raster_layers", raster_layers)
            return spec

        # --- MODO 1: CUADRÍCULAS ESTÁNDAR ---
        num_cells = cols * rows
        max_sim = max(1, min(num_cells, cfg.MAX_SIMULTANEOUS_TARGETS))
        if cfg.BIMANUAL_CATEGORY == "UNIMANUAL" or max_sim <= 1:
            target_count = 1
        elif cfg.BIMANUAL_CATEGORY == "BIMANUAL":
            target_count = max_sim
        else:
            target_count = 1 if round_num <= 2 else rng.randint(1, max_sim)

        chosen_cells = rng.sample(range(num_cells), k=target_count)
        targets = {}
        for c_idx in chosen_cells:
            if cfg.ACTION_CATEGORY == "PONER":
                act = "ELEVATE"
            elif cfg.ACTION_CATEGORY == "SACAR":
                act = "DIG"
            else:
                act = "ELEVATE" if round_num <= 2 else rng.choice(["ELEVATE", "DIG"])
            extra_mm = max(0, round_num - 1) * cfg.THRESHOLD_STEP_PER_ROUND_MM
            thresh = (cfg.ELEVATE_THRESHOLD_MM + extra_mm) if act == "ELEVATE" else (cfg.DIG_THRESHOLD_MM - extra_mm)
            targets[c_idx] = (act, thresh)

        spec = RoundLevelSpec(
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
            sand_tolerance_mm=cfg.FLAT_TOLERANCE_MM,
        )
        setattr(spec, "raster_layers", [])
        return spec

    def _apply_round_spec(self, spec: RoundLevelSpec) -> None:
        """
        Aplica los parámetros de la especificación de ronda al estado interno del juego.

        Efectúa la transición de modo:
          - Si 'spec.special_phase' está activa y posee 'composite_shape', activa 'RENDER_MODE_LAYERS',
            asigna las capas rasterizadas activas y reinicia el mapa continuo de arena.
          - En caso contrario, activa 'RENDER_MODE_GRID', limpia las capas rasterizadas y
            restablece las metas cuadrangulares estándar.

        Args:
            spec (RoundLevelSpec): Especificación de ronda a aplicar.
        """
        if (self.cols, self.rows) != (spec.cols, spec.rows):
            self.cols, self.rows = spec.cols, spec.rows
            self.provider.set_grid_size(self.cols, self.rows)
            self.bridge.send_grid_setup(self.cols, self.rows)

        self.active_targets = dict(spec.active_targets)
        if spec.active_targets:
            prim_q = next(iter(spec.active_targets))
            self.target_quadrant = min(prim_q, max(0, self.cols * self.rows - 1))
            self.target_action, self.target_threshold = spec.active_targets[prim_q]

        self.time_limit = spec.time_limit
        self.time_left = spec.time_limit

        if spec.special_phase in ("BOSS_SHAPE", "WINDING_PATH") and spec.composite_shape is not None:
            self.render_mode = self.RENDER_MODE_LAYERS
            self.active_layer_phase = spec.special_phase
            self.active_layer_archetype = spec.special_archetype
            self.active_composite_shape = spec.composite_shape
            self.active_layers = list(getattr(spec, "raster_layers", []))
            if not self.active_layers and hasattr(spec.composite_shape, "build_raster_layers"):
                self.active_layers = spec.composite_shape.build_raster_layers(
                    raster_size=(self.RASTER_MAP_W, self.RASTER_MAP_H),
                )
            self.active_overlap_margin_px = spec.overlap_margin_px
            self.active_sand_tolerance_pct = spec.sand_tolerance_pct
            self.active_sand_tolerance_mm = spec.sand_tolerance_mm
            self.sand_map.reset()
            self._cached_layer_eval = None
            self._cached_telemetry_geometry = None
        else:
            self.render_mode = self.RENDER_MODE_GRID
            self.active_layer_phase = None
            self.active_layer_archetype = None
            self.active_composite_shape = None
            self.active_layers = []
            self.active_overlap_margin_px = 0.0
            self.active_sand_tolerance_pct = 0.25
            self.active_sand_tolerance_mm = self.config_mgr.config.FLAT_TOLERANCE_MM
            self._cached_layer_eval = None
            self._cached_telemetry_geometry = None

    def apply_live_config(self) -> None:
        """Actualiza en caliente los parámetros tanto en Modo Cuadrículas como en Modo Capas."""
        super().apply_live_config()
        if self.render_mode == self.RENDER_MODE_LAYERS and self.state in (self.STATE_PREPARE_FLAT, self.STATE_ROUND_ACTIVE):
            cfg = self.config_mgr.config
            new_limit = max(cfg.MIN_TIME_LIMIT_SEC, float(cfg.SPECIAL_TIME_LIMIT_SEC))
            if self.state == self.STATE_PREPARE_FLAT:
                self.time_limit = new_limit
                self.time_left = new_limit
            else:
                ratio = max(0.05, min(1.0, self.time_left / max(0.1, self.time_limit)))
                self.time_limit = new_limit
                self.time_left = new_limit * ratio

            extra_mm = max(0, self.round_number - 1) * cfg.THRESHOLD_STEP_PER_ROUND_MM
            for layer in self.active_layers:
                if cfg.ACTION_CATEGORY == "PONER":
                    layer.action = "ELEVATE"
                elif cfg.ACTION_CATEGORY == "SACAR":
                    layer.action = "DIG"
                layer.threshold_mm = (
                    abs(cfg.ELEVATE_THRESHOLD_MM + extra_mm)
                    if layer.action == "ELEVATE"
                    else -abs(cfg.DIG_THRESHOLD_MM - extra_mm)
                )

    # Aliases de compatibilidad para atributos consultados externamente
    @property
    def active_special_shape(self) -> object | None:
        """Alias de compatibilidad que retorna la figura compuesta activa ('active_composite_shape')."""
        return self.active_composite_shape

    @property
    def active_special_phase(self) -> str | None:
        """Alias de compatibilidad que retorna la fase especial activa ('active_layer_phase')."""
        return self.active_layer_phase

    @property
    def active_special_archetype(self) -> str | None:
        """Alias de compatibilidad que retorna el arquetipo de capa activo ('active_layer_archetype')."""
        return self.active_layer_archetype

    def next_round(self) -> None:
        """
        Avanza a la siguiente ronda terapéutica de forma procedural.

        Incrementa el contador de ronda, genera la especificación determinista
        según la semilla de la sesión y la aplica al motor de juego.
        """
        super().next_round()
        spec = self.generate_procedural_round(self.round_number)
        self.round_history.append(spec)
        self._apply_round_spec(spec)

    def trigger_special_round(self, special_type: str = "BOSS_SHAPE", cycle_variation: bool = False) -> RoundLevelSpec:
        """
        Activa inmediatamente un nivel especial en Modo 2 (Capas Rasterizadas).

        Args:
            special_type (str): Tipo de nivel especial ('BOSS_SHAPE' o 'WINDING_PATH').
            cycle_variation (bool): Si es True, avanza el contador de variaciones manuales
                para generar una variante morfológica distinta sin alterar la semilla base.

        Returns:
            RoundLevelSpec: Especificación generada y aplicada.
        """
        if self.round_number == 0:
            self.start_new_game()
        curr_round = max(1, self.round_number)
        if cycle_variation:
            var_idx = self._manual_variation_counter
            self._manual_variation_counter += 1
        else:
            var_idx = 0

        spec = self.generate_procedural_round(curr_round, force_special=special_type, variation_idx=var_idx)
        if self.round_history:
            self.round_history[-1] = spec
        else:
            self.round_history.append(spec)
        self._apply_round_spec(spec)
        self.provider.reset()
        self.sand_map.reset()
        self._start_active_phase()
        self.show_toast(
            f"Modo Capas: {spec.special_archetype} (Margen: {spec.overlap_margin_px:.0f}px | Tol: ±{int(spec.sand_tolerance_pct * 100)}%)"
        )
        return spec

    def trigger_normal_round(self) -> RoundLevelSpec:
        """
        Conmuta inmediatamente la ronda actual al Modo 1 (Cuadrículas Estándar).

        Reestablece el modo cuadrangular, reinicia las alturas y actualiza la interfaz.

        Returns:
            RoundLevelSpec: Especificación de cuadrícula regular generada y aplicada.
        """
        if self.round_number == 0:
            self.start_new_game()
        curr_round = max(1, self.round_number)
        spec = self.generate_procedural_round(curr_round, force_special="NONE")
        if self.round_history:
            self.round_history[-1] = spec
        else:
            self.round_history.append(spec)
        self._apply_round_spec(spec)
        self.provider.reset()
        self.sand_map.reset()
        self._start_active_phase()
        self.show_toast(f"Modo Cuadrículas Estándar ({spec.cols}x{spec.rows})")
        return spec

    # =========================================================================
    # CICLO DE ACTUALIZACIÓN DUAL: MODO 1 (CUADRÍCULAS) vs MODO 2 (CAPAS)
    # =========================================================================
    def update(self, dt: float | None = None) -> None:
        """
        Actualiza el estado de la lógica del juego y evalúa las condiciones de victoria.

        En Modo 1 (Cuadrículas): delega completamente al método 'update' de 'QuadrantTherapyGame'.
        En Modo 2 (Capas Rasterizadas):
          - Sincroniza el mapa continuo de arena desde alturas discretas OSC si el proveedor
            no admite pincel directo.
          - En 'STATE_PREPARE_FLAT': verifica que el mapa continuo esté nivelado dentro de la tolerancia.
          - En 'STATE_ROUND_ACTIVE': evalúa el cumplimiento volumétrico de todas las capas
            rasterizadas ('evaluate_all_layers'). Si todas alcanzaron la meta requerida,
            acumula tiempo de sostenimiento ('hold_elapsed') hasta confirmar la victoria.
          - En caso de expirar el temporizador, transiciona a 'STATE_GAME_OVER' y exporta métricas.

        Args:
            dt (float | None): Delta de tiempo en segundos transcurrido desde el último cuadro.
        """
        if self.render_mode == self.RENDER_MODE_GRID:
            super().update(dt)
            return

        # --- ACTUALIZACIÓN EN MODO 2: LECTURA RASTERIZADA DE CAPAS ---
        now = time.time()
        elapsed = dt if dt is not None else (now - self.last_update_time)
        self.last_update_time = now
        cfg = self.config_mgr.config

        # Si el proveedor es SandboxTCPBridge, sincronizar directamente la matriz nativa 160x120;
        # si es un adaptador OSC discreto, usar grilla densa e interpolación con detección de cambios.
        if hasattr(self.provider, "sync_to_sand_map"):
            self.provider.sync_to_sand_map(self.sand_map)
        elif not hasattr(self.provider, "bind_sand_map"):
            heights = self.provider.get_heights()
            if heights:
                self.sand_map.sync_from_coarse_heights(heights, self.cols, self.rows)

        if self.state == self.STATE_PREPARE_FLAT:
            tol = max(cfg.FLAT_TOLERANCE_MM, self.active_sand_tolerance_mm)
            if self.sand_map.is_flat(tolerance_mm=tol):
                self._start_active_phase()
                self._layer_first_react_sec = None

        elif self.state == self.STATE_ROUND_ACTIVE:
            self.time_left -= elapsed
            timer_ratio = max(0.0, self.time_left / max(0.1, self.time_limit))
            self.bridge.send_hud_timer(timer_ratio, alpha=cfg.PIE_TIMER_OPACITY)

            layer_results, global_prog, all_layers_reached = self.evaluate_all_layers()
            if getattr(self, "_layer_first_react_sec", None) is None and global_prog >= 0.08:
                self._layer_first_react_sec = max(0.0, self.time_limit - self.time_left)

            if all_layers_reached:
                self.hold_elapsed += elapsed
                if self.hold_elapsed >= cfg.HOLD_TIME_SEC:
                    time_taken = self.time_limit - self.time_left
                    react_sec = getattr(self, "_layer_first_react_sec", None) or min(time_taken, 0.5)
                    points = int((100 + (max(0.0, self.time_left) * 20)) * max(1, len(layer_results)))
                    self.score += points
                    self.round_win_time = now
                    self.state = self.STATE_ROUND_WON

                    for idx_l, res in enumerate(layer_results):
                        self.metrics.record_round(RoundMetric(
                            round_number=self.round_number,
                            target_quadrant=idx_l,
                            target_action=res.action,
                            target_threshold_mm=res.threshold_mm,
                            final_height_mm=round(res.mean_height_mm, 2),
                            time_limit_sec=self.time_limit,
                            time_taken_sec=time_taken,
                            success=True,
                            score_awarded=points // max(1, len(layer_results)),
                            reaction_time_sec=round(react_sec, 3),
                            is_bilateral_cell=False,
                        ))
                    self.bridge.send_hud_stats(self.round_number, self.score)
                    return
            else:
                self.hold_elapsed = max(0.0, self.hold_elapsed - elapsed * 2.0)

            if self.time_left <= 0:
                self.state = self.STATE_GAME_OVER
                react_sec = getattr(self, "_layer_first_react_sec", None) or 0.0
                for idx_l, res in enumerate(layer_results):
                    self.metrics.record_round(RoundMetric(
                        round_number=self.round_number,
                        target_quadrant=idx_l,
                        target_action=res.action,
                        target_threshold_mm=res.threshold_mm,
                        final_height_mm=round(res.mean_height_mm, 2),
                        time_limit_sec=self.time_limit,
                        time_taken_sec=self.time_limit,
                        success=False,
                        score_awarded=0,
                        reaction_time_sec=round(react_sec, 3),
                        is_bilateral_cell=False,
                    ))
                self.metrics.export_session()
                self.bridge.send_hud_timer(0.0)
                self.bridge.send_hud_title(f"FIN DEL JUEGO - {self.score} PTS")

        elif self.state == self.STATE_ROUND_WON:
            if now - self.round_win_time > cfg.WIN_PAUSE_SEC:
                self.next_round()

    # =========================================================================
    # RENDERIZADO DUAL: MODO 1 (CUADRÍCULAS) vs MODO 2 (CAPAS)
    # =========================================================================
    def render(self, surface: pygame.Surface, is_emulator: bool = True) -> None:
        """
        Renderiza la vista proyectada sobre el cajón de arena según el modo activo.

        En Modo 1 (Cuadrículas): invoca el renderizador de 'QuadrantTherapyGame' y
        superpone la marca de agua con la semilla de sesión.
        En Modo 2 (Capas Rasterizadas): renderiza la proyección por capas con anillos
        concéntricos, gradientes de color de acción terapéutica, temporizador circular
        translúcido y HUD superior.

        Args:
            surface (pygame.Surface): Superficie de destino donde dibujar la proyección.
            is_emulator (bool): Indica si la vista se ejecuta dentro del emulador interactivo.
        """
        if self.render_mode == self.RENDER_MODE_GRID:
            super().render(surface, is_emulator=is_emulator)
            self._render_seed_watermark(surface)
            return

        # --- RENDERIZADO DE PROYECCIÓN EN MODO 2 (CAPAS RASTERIZADAS) ---
        width, height = surface.get_size()
        cfg = self.config_mgr.config
        timer_ratio = max(0.0, min(1.0, self.time_left / max(0.1, self.time_limit)))

        self.render_layered_projection(
            surface=surface,
            timer_ratio=timer_ratio,
            is_prepare_flat=(self.state == self.STATE_PREPARE_FLAT),
            is_round_won=(self.state == self.STATE_ROUND_WON),
            is_emulator=is_emulator,
            flat_tolerance_mm=cfg.FLAT_TOLERANCE_MM,
        )

        if self.state in (self.STATE_ROUND_ACTIVE, self.STATE_ROUND_WON):
            self._draw_translucent_pie_timer(
                surface,
                width // 2,
                height // 2,
                int(min(width, height) * 0.20),
                timer_ratio,
                cfg.PIE_TIMER_OPACITY,
            )

        self._draw_superimposed_hud(surface, width, height)
        self._render_seed_watermark(surface)

    def _render_telemetry_section1(self, surface, w, h, pad, y_cursor, is_emulator, font_sec, font_body, font_mono) -> int:
        """
        Sobrescribe la Sección 1 del Sensor de Telemetría:
          - Añade botones interactivos rápidos para conmutar entre Modo Capas
            ([F] Figura, [C] Camino), Modo Cuadrículas ([N]) y nivelación ([R]).
          - Si está activo 'RENDER_MODE_LAYERS', renderiza el Sensor de Capas Rasterizadas
            con relieve de arena, insignias flotantes e histograma de progreso.
          - Si está activo 'RENDER_MODE_GRID', delega intacto al método base de cuadrícula.

        Args:
            surface (pygame.Surface): Superficie del inspector donde renderizar.
            w (int): Ancho utilizable en píxeles.
            h (int): Alto utilizable en píxeles.
            pad (int): Margen interior en píxeles.
            y_cursor (int): Posición vertical inicial del cursor de renderizado.
            is_emulator (bool): Bandera de ejecución en entorno de emulación.
            font_sec (pygame.font.Font): Tipografía para títulos de sección.
            font_body (pygame.font.Font): Tipografía estándar para etiquetas.
            font_mono (pygame.font.Font): Tipografía monoespaciada para valores numéricos.

        Returns:
            int: Posición vertical 'y_cursor' actualizada tras dibujar la sección.
        """
        # Barra de botones rápidos en la esquina derecha de la cabecera de telemetría
        btn_specs = [
            ("Figura [F]", "TRIGGER_SPECIAL", "BOSS_SHAPE", (145, 55, 155)),
            ("Camino [C]", "TRIGGER_SPECIAL", "WINDING_PATH", (0, 130, 175)),
            ("Cuadrículas [N]", "TRIGGER_SPECIAL", "NONE", (48, 65, 90)),
            ("Aplanar [R]", "RESET_SAND", None, (45, 125, 85)),
        ]
        bx_cursor = w - pad
        for b_lbl, b_act, b_pay, b_col in reversed(btn_specs):
            lbl_s = font_body.render(b_lbl, True, (255, 255, 255))
            bw = lbl_s.get_width() + 12
            bx_cursor -= bw
            b_rect = pygame.Rect(bx_cursor, y_cursor - 1, bw, 22)
            pygame.draw.rect(surface, b_col, b_rect, border_radius=5)
            pygame.draw.rect(surface, (180, 225, 255), b_rect, 1, border_radius=5)
            surface.blit(lbl_s, (b_rect.centerx - lbl_s.get_width() // 2, b_rect.centery - lbl_s.get_height() // 2))
            self.ui_hitboxes.append((b_rect, b_act, b_pay))
            bx_cursor -= 5

        if self.render_mode == self.RENDER_MODE_GRID:
            return super()._render_telemetry_section1(
                surface, w, h, pad, y_cursor, is_emulator, font_sec, font_body, font_mono
            )

        # Cabecera y caja del Modo 2: Capas Rasterizadas (mismo formato que Modo 1)
        cfg = self.config_mgr.config
        sec1_title = font_sec.render(
            f"1. TELEMETRÍA DE CAPAS ({self.active_layer_archetype}) — Perfil: configs/{self.config_mgr.active_file}",
            True,
            (0, 195, 235),
        )
        surface.blit(sec1_title, (pad, y_cursor + 2))
        y_cursor += 22

        grid_box_h = int(h * 0.32)
        grid_box = pygame.Rect(pad, y_cursor, w - pad * 2, grid_box_h)
        timer_ratio = max(0.0, min(1.0, self.time_left / max(0.1, self.time_limit)))

        self.render_layered_telemetry_box(
            surface=surface,
            grid_box=grid_box,
            timer_ratio=timer_ratio,
            is_emulator=is_emulator,
            font_sec=font_sec,
            font_body=font_body,
            font_mono=font_mono,
            flat_tolerance_mm=cfg.FLAT_TOLERANCE_MM,
            time_left_sec=self.time_left,
            time_limit_sec=self.time_limit,
        )
        self.telemetry_map_rect = self.telemetry_layer_canvas_rect
        return y_cursor + grid_box_h + 10

    def handle_key_event(self, event: pygame.event.Event) -> None:
        """
        Procesa eventos de teclado para conmutación interactiva de niveles y pruebas.

        Atajos admitidos:
          - [F]: Activa ronda especial de figura compuesta ('BOSS_SHAPE').
          - [C]: Activa ronda especial de camino continuo ('WINDING_PATH').
          - [N]: Restablece la ronda a cuadrículas estándar ('RENDER_MODE_GRID').
          - [R]: Nivelación instantánea de arena a 0.0 mm.

        Args:
            event (pygame.event.Event): Evento de teclado de Pygame.
        """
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
            elif event.key == pygame.K_r:
                self.provider.reset()
                self.sand_map.reset()
                self.show_toast("Arena nivelada a 0.0 mm")
                return
        super().handle_key_event(event)

    def handle_inspector_click(self, mx: int, my: int) -> bool:
        """Delega clics de la ventana principal al caparazón unificado 'SandboxAppShell'."""
        return super().handle_inspector_click(mx, my)

    def _render_seed_watermark(self, surface: pygame.Surface) -> None:
        """
        Dibuja una marca de agua discreta con la semilla activa únicamente cuando el usuario
        configuró explícitamente una semilla personalizada (de lo contrario la semilla aleatoria
        opera de forma 100% transparente en segundo plano).
        """
        if not getattr(self, "is_custom_seed", False):
            return
        from .game import get_cached_font

        w, h = surface.get_size()
        f_size = max(12, int(h * 0.020))
        mode_str = "MODO: CAPAS" if self.render_mode == self.RENDER_MODE_LAYERS else f"MODO: GRILLA {self.cols}x{self.rows}"
        txt = f"SEMILLA: {self.seed.seed_str} | {mode_str}"
        cache_key = (f_size, txt)
        cached_wm = getattr(self, "_cached_wm_entry", None)
        if cached_wm is None or cached_wm[0] != cache_key:
            font = get_cached_font("DejaVu Sans Mono", f_size, bold=True)
            fg = font.render(txt, True, (255, 255, 255))
            fg.set_alpha(120)
            cached_wm = (cache_key, fg)
            self._cached_wm_entry = cached_wm
        fg = cached_wm[1]
        surface.blit(fg, (w // 2 - fg.get_width() // 2, h - fg.get_height() - 8))
