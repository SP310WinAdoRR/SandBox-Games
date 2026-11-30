"""
Módulo de Telemetría y Métricas Clínicas ('games.quadrant_game.metrics').

Gestiona el registro cuantitativo del desempeño psicomotor de los pacientes,
la agregación de estadísticas de sesión (evitando duplicar el conteo de rondas
en niveles multicapa) y la exportación de reportes clínicos JSON y CSV.
"""
from __future__ import annotations
import csv
import json
import os
from pathlib import Path
import sys
import time
from dataclasses import asdict, dataclass, field


@dataclass
class RoundMetric:
    """
    Registro cuantitativo de desempeño para una ronda o capa individual.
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
    is_bilateral_cell: bool = True


@dataclass
class SessionData:
    """
    Estructura agregada que consolida la sesión clínica completa de un paciente.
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
    """

    def __init__(self, patient_id: str = "PACIENTE_01", output_dir: str | None = None, seed: str = ""):
        if getattr(sys, "frozen", False):
            default_records_dir = Path(sys.executable).resolve().parent / "records"
        else:
            default_records_dir = Path(__file__).resolve().parents[3] / "dist" / "records"
        self.patient_id = patient_id
        self.output_dir = (
            output_dir
            or os.environ.get("SANDBOX_GAMES_RECORDS_DIR")
            or str(default_records_dir)
        )
        os.makedirs(self.output_dir, exist_ok=True)
        self.session = SessionData(
            patient_id=patient_id,
            timestamp=time.strftime("%Y-%m-%d_%H-%M-%S"),
            seed=seed,
        )
        self._won_round_numbers: set[int] = set()

    def record_round(self, metric: RoundMetric) -> None:
        """
        Registra el resultado cuantitativo de una ronda/capa y contabiliza rondas únicas superadas.
        """
        if not metric.round_seed and self.session.seed:
            metric.round_seed = f"{self.session.seed}::ROUND_{metric.round_number}"
        self.session.rounds.append(metric)
        if metric.success and metric.round_number not in self._won_round_numbers:
            self._won_round_numbers.add(metric.round_number)
            self.session.rounds_completed = len(self._won_round_numbers)
        self.session.total_score += metric.score_awarded

    def export_session(self) -> None:
        """
        Exporta la sesión clínica completa a archivos estructurados JSON y tabulares CSV.
        """
        base_filename = os.path.join(
            self.output_dir,
            f"sesion_{self.patient_id}_{self.session.timestamp}",
        )

        json_path = f"{base_filename}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(asdict(self.session), f, indent=4, ensure_ascii=False)

        csv_path = f"{base_filename}.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Ronda", "Cuadrante", "Accion", "Umbral_mm", "Altura_Final_mm",
                "Tiempo_Limite_s", "Tiempo_Empleado_s", "Tiempo_Reaccion_s",
                "Exito", "Puntos", "Semilla_Sesion", "SubSemilla_Ronda",
            ])
            for r in self.session.rounds:
                writer.writerow([
                    r.round_number, r.target_quadrant, r.target_action,
                    r.target_threshold_mm, round(r.final_height_mm, 1),
                    r.time_limit_sec, round(r.time_taken_sec, 2),
                    round(r.reaction_time_sec, 2),
                    1 if r.success else 0, r.score_awarded,
                    self.session.seed, r.round_seed,
                ])

        print(f"[Metrics] Reportes clínicos exportados exitosamente en:\n  - {json_path}\n  - {csv_path}")
