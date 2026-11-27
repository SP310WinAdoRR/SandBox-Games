"""
Gestor de Configuración y Perfiles Clínicos ('games.quadrant_game.config_manager').

Administra la persistencia, carga, traducción y validación de perfiles terapéuticos
almacenados en formato '.env' dentro del directorio 'configs/'.
"""
from __future__ import annotations
import os
from dataclasses import dataclass, fields


@dataclass
class GameConfig:
    """
    Estructura de datos con los parámetros de configuración de la sesión terapéutica.

    Soporta dos modalidades de ajuste:
      1. Modo Fácil: Categorización cualitativa ('BAJA', 'MEDIA', 'ALTA').
      2. Modo Avanzado: Ajuste de magnitudes físicas (alturas en mm, tiempos en segundos).
    """
    # Categorías cualitativas simplificadas (Modo Fácil)
    FORCE_CATEGORY: str = "MEDIA"       # Exigencia muscular de elevación/excavación: BAJA | MEDIA | ALTA
    TIME_CATEGORY: str = "MEDIA"        # Presión temporal por ronda: BAJA | MEDIA | ALTA
    GRID_CATEGORY: str = "MEDIA"        # Complejidad espacial de la cuadrícula: BAJA | MEDIA | ALTA
    ACTION_CATEGORY: str = "AMBOS"      # Gesto biomecánico: PONER | SACAR | AMBOS
    TOLERANCE_CATEGORY: str = "MEDIA"   # Exigencia de estabilidad y nivelación: BAJA | MEDIA | ALTA
    BIMANUAL_CATEGORY: str = "MIXTO"    # Coordinación motriz: UNIMANUAL | MIXTO | BIMANUAL

    # Magnitudes numéricas cuantitativas (Modo Avanzado)
    INITIAL_COLS: int = 2
    INITIAL_ROWS: int = 2
    MAX_GRID_STAGE: int = 3
    MAX_SIMULTANEOUS_TARGETS: int = 2
    HOLD_TIME_SEC: float = 0.5
    BASE_TIME_LIMIT_SEC: float = 15.0
    SPECIAL_TIME_LIMIT_SEC: float = 30.0
    MIN_TIME_LIMIT_SEC: float = 7.0
    TIME_DECAY_PER_ROUND: float = 0.45
    WIN_PAUSE_SEC: float = 1.2
    ELEVATE_THRESHOLD_MM: float = 32.0
    DIG_THRESHOLD_MM: float = -25.0
    THRESHOLD_STEP_PER_ROUND_MM: float = 1.5
    FLAT_TOLERANCE_MM: float = 7.0
    PIE_TIMER_OPACITY: int = 75
    EMULATOR_RATE_MM_S: float = 55.0
    OSC_HOST: str = "127.0.0.1"
    OSC_RX_PORT: int = 7000
    OSC_TX_PORT: int = 7001


# Metadatos para el renderizado interactivo de controles numéricos en Modo Avanzado
# Formato: (nombre_atributo, etiqueta_ui, tipo, paso_incremento, valor_min, valor_max)
ADVANCED_FIELDS_META = [
    ("BASE_TIME_LIMIT_SEC", "Tiempo Base por Ronda (s)", float, 1.0, 3.0, 120.0),
    ("SPECIAL_TIME_LIMIT_SEC", "Tiempo Figuras Especiales (s)", float, 2.0, 5.0, 180.0),
    ("MIN_TIME_LIMIT_SEC", "Tiempo Mínimo por Ronda (s)", float, 0.5, 2.0, 60.0),
    ("TIME_DECAY_PER_ROUND", "Reducción Tiempo / Nivel (s)", float, 0.1, 0.0, 5.0),
    ("HOLD_TIME_SEC", "Tiempo Estabilidad Meta (s)", float, 0.1, 0.0, 5.0),
    ("ELEVATE_THRESHOLD_MM", "Umbral Poner Arena (+mm)", float, 2.0, 5.0, 100.0),
    ("DIG_THRESHOLD_MM", "Umbral Sacar Arena (-mm)", float, 2.0, -100.0, -5.0),
    ("THRESHOLD_STEP_PER_ROUND_MM", "Aumento Umbral / Nivel (mm)", float, 0.5, 0.0, 15.0),
    ("FLAT_TOLERANCE_MM", "Tolerancia Nivelación (±mm)", float, 1.0, 2.0, 30.0),
    ("MAX_SIMULTANEOUS_TARGETS", "Metas Simultáneas Máx (1-4)", int, 1, 1, 4),
    ("INITIAL_COLS", "Columnas Iniciales", int, 1, 1, 8),
    ("INITIAL_ROWS", "Filas Iniciales", int, 1, 1, 8),
    ("MAX_GRID_STAGE", "Etapa Máx. Cuadrícula (1-3)", int, 1, 1, 3),
    ("WIN_PAUSE_SEC", "Pausa al Superar Ronda (s)", float, 0.2, 0.2, 10.0),
    ("PIE_TIMER_OPACITY", "Opacidad Cronómetro (20-220)", int, 10, 20, 220),
    ("OSC_RX_PORT", "Puerto UDP Recepción Alturas", int, 1, 1024, 65535),
    ("OSC_TX_PORT", "Puerto UDP Envío Proyección", int, 1, 1024, 65535),
]

# Metadatos para el selector de botones cualitativos en Modo Fácil
# Formato: (clave_categoria, etiqueta_ui, opciones_[(codigo, descripcion)])
EASY_CATEGORIES_META = [
    (
        "FORCE_CATEGORY",
        "Exigencia de Fuerza (Altura)",
        [("BAJA", "Baja (+20/-15mm)"), ("MEDIA", "Media (+32/-25mm)"), ("ALTA", "Alta (+45/-35mm)")],
    ),
    (
        "TIME_CATEGORY",
        "Presión de Tiempo (Base / Esp.)",
        [("BAJA", "Baja (22s / 40s)"), ("MEDIA", "Media (15s / 30s)"), ("ALTA", "Alta (10s / 20s)")],
    ),
    (
        "BIMANUAL_CATEGORY",
        "Coordinación (Metas Simultáneas)",
        [("UNIMANUAL", "Unimanual (1)"), ("MIXTO", "Progresivo (1->2)"), ("BIMANUAL", "Bimanual (2)")],
    ),
    (
        "GRID_CATEGORY",
        "Complejidad de Cuadrícula",
        [("BAJA", "Baja (Fija 2x2)"), ("MEDIA", "Media (4->8->16)"), ("ALTA", "Alta (Fija 4x4)")],
    ),
    (
        "ACTION_CATEGORY",
        "Gesto Terapéutico",
        [("PONER", "Solo Poner (Rojo)"), ("SACAR", "Solo Sacar (Verde)"), ("AMBOS", "Combinado")],
    ),
    (
        "TOLERANCE_CATEGORY",
        "Estabilidad y Nivelación",
        [("BAJA", "Baja (±12mm/0.2s)"), ("MEDIA", "Media (±7mm/0.5s)"), ("ALTA", "Alta (±4mm/1.0s)")],
    ),
]


class ConfigManager:
    """
    Gestor de lectura, serialización y validación de archivos de perfil terapéutico '.env'.
    """

    def __init__(self, configs_dir: str | None = None):
        """
        Inicializa el gestor de configuración y carga el perfil por defecto.

        Args:
            configs_dir (str | None): Directorio donde se ubican los perfiles .env.
        """
        base_game_dir = os.path.dirname(os.path.abspath(__file__))
        self.configs_dir = configs_dir or os.path.join(base_game_dir, "configs")
        os.makedirs(self.configs_dir, exist_ok=True)
        self.default_file = "default.env"
        self.active_file = self.default_file
        self.config = GameConfig()

        default_path = os.path.join(self.configs_dir, self.default_file)
        if not os.path.exists(default_path):
            self.save_env(self.default_file)
        else:
            self.load_env(self.default_file)

    def list_env_files(self) -> list[str]:
        """
        Lista los nombres de los archivos .env disponibles en el directorio de configuraciones.

        Returns:
            list[str]: Nombres de archivo ordenados, priorizando 'default.env' en primer lugar.
        """
        files = [f for f in os.listdir(self.configs_dir) if f.endswith(".env")]
        files.sort(key=lambda x: (0 if x == "default.env" else 1, x.lower()))
        if not files:
            files = ["default.env"]
        return files

    def load_env(self, filename: str) -> bool:
        """
        Lee y parsea un archivo de configuración .env, asignando los valores a la instancia activa.

        Args:
            filename (str): Nombre del archivo a cargar (con o sin extensión .env).

        Returns:
            bool: True si el archivo fue cargado exitosamente; False si no existe.
        """
        if not filename.endswith(".env"):
            filename += ".env"
        if os.path.isfile(filename):
            path = os.path.abspath(filename)
            active_name = os.path.basename(path)
        else:
            candidate = os.path.join(self.configs_dir, filename)
            if os.path.isfile(candidate):
                path = candidate
                active_name = filename
            else:
                base = os.path.basename(filename)
                fallback = os.path.join(self.configs_dir, base)
                if os.path.isfile(fallback):
                    path = fallback
                    active_name = base
                else:
                    print(f"[ConfigManager] Advertencia: No se encontró el perfil '{filename}' en '{self.configs_dir}'.")
                    return False

        new_cfg = GameConfig()
        field_types = {f.name: f.type for f in fields(GameConfig)}

        with open(path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k in field_types:
                    ftype = field_types[k]
                    try:
                        if ftype in (int, "int"):
                            setattr(new_cfg, k, int(float(v)))
                        elif ftype in (float, "float"):
                            setattr(new_cfg, k, float(v))
                        else:
                            setattr(new_cfg, k, str(v))
                    except ValueError:
                        pass

        self.config = new_cfg
        self.active_file = active_name
        return True

    def save_env(self, filename: str | None = None) -> str:
        """
        Persiste los parámetros de configuración actuales en un archivo .env formateado.

        Args:
            filename (str | None): Nombre del archivo destino. Si es None, sobreescribe el activo.

        Returns:
            str: Nombre final del archivo guardado.
        """
        target = filename or self.active_file
        if not target.endswith(".env"):
            target += ".env"
        path = os.path.join(self.configs_dir, target)

        lines = [
            "# ==============================================================================",
            f"# CONFIGURACIÓN SANDBOX GAMES ({target})",
            "# ==============================================================================",
            "",
            "# --- CATEGORÍAS MODO FÁCIL ---",
            f"FORCE_CATEGORY={self.config.FORCE_CATEGORY}",
            f"TIME_CATEGORY={self.config.TIME_CATEGORY}",
            f"BIMANUAL_CATEGORY={self.config.BIMANUAL_CATEGORY}",
            f"GRID_CATEGORY={self.config.GRID_CATEGORY}",
            f"ACTION_CATEGORY={self.config.ACTION_CATEGORY}",
            f"TOLERANCE_CATEGORY={self.config.TOLERANCE_CATEGORY}",
            "",
            "# --- PARÁMETROS NUMÉRICOS ESPECÍFICOS (MODO AVANZADO) ---",
            f"INITIAL_COLS={self.config.INITIAL_COLS}",
            f"INITIAL_ROWS={self.config.INITIAL_ROWS}",
            f"MAX_GRID_STAGE={self.config.MAX_GRID_STAGE}",
            f"MAX_SIMULTANEOUS_TARGETS={self.config.MAX_SIMULTANEOUS_TARGETS}",
            f"HOLD_TIME_SEC={self.config.HOLD_TIME_SEC:.2f}",
            f"BASE_TIME_LIMIT_SEC={self.config.BASE_TIME_LIMIT_SEC:.2f}",
            f"SPECIAL_TIME_LIMIT_SEC={self.config.SPECIAL_TIME_LIMIT_SEC:.2f}",
            f"MIN_TIME_LIMIT_SEC={self.config.MIN_TIME_LIMIT_SEC:.2f}",
            f"TIME_DECAY_PER_ROUND={self.config.TIME_DECAY_PER_ROUND:.2f}",
            f"WIN_PAUSE_SEC={self.config.WIN_PAUSE_SEC:.2f}",
            f"ELEVATE_THRESHOLD_MM={self.config.ELEVATE_THRESHOLD_MM:.1f}",
            f"DIG_THRESHOLD_MM={self.config.DIG_THRESHOLD_MM:.1f}",
            f"THRESHOLD_STEP_PER_ROUND_MM={self.config.THRESHOLD_STEP_PER_ROUND_MM:.2f}",
            f"FLAT_TOLERANCE_MM={self.config.FLAT_TOLERANCE_MM:.1f}",
            f"PIE_TIMER_OPACITY={self.config.PIE_TIMER_OPACITY}",
            f"EMULATOR_RATE_MM_S={self.config.EMULATOR_RATE_MM_S:.1f}",
            f"OSC_HOST={self.config.OSC_HOST}",
            f"OSC_RX_PORT={self.config.OSC_RX_PORT}",
            f"OSC_TX_PORT={self.config.OSC_TX_PORT}",
            "",
        ]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

        self.active_file = target
        return target

    def reset_to_default(self) -> None:
        """
        Restaura todos los parámetros a los valores predeterminados cargando 'default.env'.
        """
        default_path = os.path.join(self.configs_dir, self.default_file)
        if os.path.exists(default_path):
            self.load_env(self.default_file)
        else:
            self.config = GameConfig()
            self.save_env(self.default_file)

    def apply_easy_category(self, category_key: str, value: str) -> None:
        """
        Traduce la selección de una categoría cualitativa ('BAJA', 'MEDIA', 'ALTA')
        en las magnitudes físicas y numéricas correspondientes.

        Args:
            category_key (str): Nombre de la categoría (ej. 'FORCE_CATEGORY', 'TIME_CATEGORY').
            value (str): Opción seleccionada (ej. 'BAJA', 'MEDIA', 'ALTA').
        """
        setattr(self.config, category_key, value)

        if category_key == "FORCE_CATEGORY":
            if value == "BAJA":
                self.config.ELEVATE_THRESHOLD_MM = 20.0
                self.config.DIG_THRESHOLD_MM = -15.0
                self.config.THRESHOLD_STEP_PER_ROUND_MM = 1.0
            elif value == "MEDIA":
                self.config.ELEVATE_THRESHOLD_MM = 32.0
                self.config.DIG_THRESHOLD_MM = -25.0
                self.config.THRESHOLD_STEP_PER_ROUND_MM = 1.5
            elif value == "ALTA":
                self.config.ELEVATE_THRESHOLD_MM = 45.0
                self.config.DIG_THRESHOLD_MM = -35.0
                self.config.THRESHOLD_STEP_PER_ROUND_MM = 2.5

        elif category_key == "TIME_CATEGORY":
            if value == "BAJA":
                self.config.BASE_TIME_LIMIT_SEC = 22.0
                self.config.SPECIAL_TIME_LIMIT_SEC = 40.0
                self.config.MIN_TIME_LIMIT_SEC = 10.0
                self.config.TIME_DECAY_PER_ROUND = 0.30
            elif value == "MEDIA":
                self.config.BASE_TIME_LIMIT_SEC = 15.0
                self.config.SPECIAL_TIME_LIMIT_SEC = 30.0
                self.config.MIN_TIME_LIMIT_SEC = 7.0
                self.config.TIME_DECAY_PER_ROUND = 0.45
            elif value == "ALTA":
                self.config.BASE_TIME_LIMIT_SEC = 10.0
                self.config.SPECIAL_TIME_LIMIT_SEC = 20.0
                self.config.MIN_TIME_LIMIT_SEC = 5.0
                self.config.TIME_DECAY_PER_ROUND = 0.65

        elif category_key == "BIMANUAL_CATEGORY":
            if value == "UNIMANUAL":
                self.config.MAX_SIMULTANEOUS_TARGETS = 1
            elif value == "MIXTO":
                self.config.MAX_SIMULTANEOUS_TARGETS = 2
            elif value == "BIMANUAL":
                self.config.MAX_SIMULTANEOUS_TARGETS = 2

        elif category_key == "GRID_CATEGORY":
            if value == "BAJA":
                self.config.INITIAL_COLS = 2
                self.config.INITIAL_ROWS = 2
                self.config.MAX_GRID_STAGE = 1
            elif value == "MEDIA":
                self.config.INITIAL_COLS = 2
                self.config.INITIAL_ROWS = 2
                self.config.MAX_GRID_STAGE = 3
            elif value == "ALTA":
                self.config.INITIAL_COLS = 4
                self.config.INITIAL_ROWS = 4
                self.config.MAX_GRID_STAGE = 3

        elif category_key == "TOLERANCE_CATEGORY":
            if value == "BAJA":
                self.config.FLAT_TOLERANCE_MM = 12.0
                self.config.HOLD_TIME_SEC = 0.2
            elif value == "MEDIA":
                self.config.FLAT_TOLERANCE_MM = 7.0
                self.config.HOLD_TIME_SEC = 0.5
            elif value == "ALTA":
                self.config.FLAT_TOLERANCE_MM = 4.0
                self.config.HOLD_TIME_SEC = 1.0

    def set_numeric_field(self, field_name: str, raw_val: str) -> bool:
        """
        Parsea y actualiza un campo numérico avanzado validando sus límites admisibles.

        Args:
            field_name (str): Nombre del atributo numérico en 'GameConfig'.
            raw_val (str): Cadena de texto con el valor numérico ingresado.

        Returns:
            bool: True si el valor fue validado y asignado; False ante errores de parseo.
        """
        for fname, _, ftype, _, fmin, fmax in ADVANCED_FIELDS_META:
            if fname == field_name:
                try:
                    val = ftype(float(raw_val))
                    val = max(fmin, min(fmax, val))
                    if ftype is int:
                        val = int(val)
                    setattr(self.config, fname, val)
                    return True
                except ValueError:
                    return False
        return False

    def step_numeric_field(self, field_name: str, direction: int) -> None:
        """
        Incrementa o decrementa un parámetro numérico según su paso predeterminado.

        Args:
            field_name (str): Nombre del atributo en 'GameConfig'.
            direction (int): +1 para incrementar, -1 para decrementar.
        """
        for fname, _, ftype, step, fmin, fmax in ADVANCED_FIELDS_META:
            if fname == field_name:
                curr = getattr(self.config, fname)
                new_val = curr + (step * direction)
                new_val = max(fmin, min(fmax, new_val))
                if ftype is int:
                    new_val = int(round(new_val))
                else:
                    new_val = round(new_val, 2)
                setattr(self.config, fname, new_val)
                return
