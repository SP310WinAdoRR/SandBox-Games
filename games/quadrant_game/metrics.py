"""
Módulo de Telemetría y Métricas Clínicas ('games.quadrant_game.metrics').

Gestiona el registro cuantitativo del desempeño psicomotor de los pacientes,
la agregación de estadísticas de sesión y la exportación de reportes clínicos
en formatos JSON y CSV con trazabilidad reproducible mediante semillas generativas.
"""
from __future__ import annotations
import csv
import json
import os
import time
from dataclasses import asdict, dataclass, field


@dataclass
class RoundMetric:
    """
    Registro cuantitativo de desempeño para una ronda individual.

    Attributes:
        round_number (int): Número ordinal de la ronda.
        target_quadrant (int): Índice del cuadrante o identificador de capa evaluada.
        target_action (str): Acción requerida ('ELEVATE' o 'DIG').
        target_threshold_mm (float): Meta física de elevación requerida en milímetros.
        final_height_mm (float): Altura final media alcanzada en el momento del éxito o expiración.
        time_limit_sec (float): Tiempo límite asignado a la ronda en segundos.
        time_taken_sec (float): Tiempo empleado por el paciente para alcanzar la meta.
        success (bool): True si la meta fue superada dentro del tiempo asignado.
        score_awarded (int): Puntos otorgados calculados a partir del tiempo sobrante.
        reaction_time_sec (float): Tiempo de reacción inicial detectado (segundos).
        round_seed (str): Identificador determinista de la sub-semilla de la ronda.
    """
    round_number: int
    target_quadrant: int
    target_action: str
    target_threshold_mm: float
    final_height_mm: float
    time_limit_sec: float
    time_taken_sec: float
    success: bool
    score_awarded: int
    reaction_time_sec: float = 0.0
    round_seed: str = ""


@dataclass
class SessionData:
    """
    Estructura agregada que consolida la sesión clínica completa de un paciente.

    Attributes:
        patient_id (str): Identificador único o código anónimo del paciente.
        timestamp (str): Marca de tiempo de inicio de la sesión ('YYYY-MM-DD_HH-MM-SS').
        rounds_completed (int): Total de rondas superadas con éxito.
        total_score (int): Puntaje acumulado total.
        seed (str): Semilla generativa principal utilizada en la sesión.
        seed_hex (str): Resumen SHA-256 en formato hexadecimal de la semilla.
        rounds (list[RoundMetric]): Lista cronológica de métricas por cada ronda jugada.
    """
    patient_id: str
    timestamp: str
    rounds_completed: int = 0
    total_score: int = 0
    seed: str = ""
    seed_hex: str = ""
    rounds: list[RoundMetric] = field(default_factory=list)


class TherapyMetricsManager:
    """
    Administrador de telemetría y exportación de reportes clínicos.
    
    Permite registrar cada ronda terapéutica completada o fallida, vincular sub-semillas
    deterministas para auditoría médica y generar reportes tabulares (CSV) y estructurados (JSON).
    """

    def __init__(self, patient_id: str = "PACIENTE_01", output_dir: str | None = None, seed: str = ""):
        """
        Inicializa el gestor de métricas para un paciente y sesión dados.

        Args:
            patient_id (str): Identificador clínico del paciente.
            output_dir (str | None): Directorio destino para exportar los reportes (por defecto 'records/').
            seed (str): Semilla generativa de la sesión para trazabilidad determinista.
        """
        base_game_dir = os.path.dirname(os.path.abspath(__file__))
        self.patient_id = patient_id
        self.output_dir = output_dir or os.path.join(base_game_dir, "records")
        os.makedirs(self.output_dir, exist_ok=True)
        self.session = SessionData(
            patient_id=patient_id,
            timestamp=time.strftime("%Y-%m-%d_%H-%M-%S"),
            seed=seed,
        )

    def record_round(self, metric: RoundMetric) -> None:
        """
        Registra el resultado cuantitativo de una ronda finalizada y actualiza estadísticas acumuladas.

        Args:
            metric (RoundMetric): Métricas de la ronda a incorporar.
        """
        if not metric.round_seed and self.session.seed:
            metric.round_seed = f"{self.session.seed}::ROUND_{metric.round_number}"
        self.session.rounds.append(metric)
        if metric.success:
            self.session.rounds_completed += 1
        self.session.total_score += metric.score_awarded

    def export_session(self) -> None:
        """
        Exporta la sesión clínica completa a archivos estructurados JSON y tabulares CSV en el directorio destino.
        """
        base_filename = os.path.join(
            self.output_dir,
            f"sesion_{self.patient_id}_{self.session.timestamp}"
        )

        # 1. Serialización a JSON completo para ingesta en sistemas de telemedicina
        json_path = f"{base_filename}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(asdict(self.session), f, indent=4, ensure_ascii=False)

        # 2. Serialización a CSV tabular para análisis estadístico y hojas de cálculo
        csv_path = f"{base_filename}.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Ronda", "Cuadrante", "Accion", "Umbral_mm", "Altura_Final_mm",
                "Tiempo_Limite_s", "Tiempo_Empleado_s", "Exito", "Puntos",
                "Semilla_Sesion", "SubSemilla_Ronda"
            ])
            for r in self.session.rounds:
                writer.writerow([
                    r.round_number, r.target_quadrant, r.target_action,
                    r.target_threshold_mm, round(r.final_height_mm, 1),
                    r.time_limit_sec, round(r.time_taken_sec, 2),
                    1 if r.success else 0, r.score_awarded,
                    self.session.seed, r.round_seed
                ])

        print(f"[Metrics] Reportes clínicos exportados exitosamente en:\n  - {json_path}\n  - {csv_path}")
