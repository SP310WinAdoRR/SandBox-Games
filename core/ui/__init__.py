"""
Paquete de Interfaz Gráfica de Usuario y Experiencia Clínica ('core.ui').

Contiene:
  - 'ClinicalTelemetryRenderer': Panel de Telemetría Clínica orientado a dominios
    biomédicos de rehabilitación psicomotriz (acoplable en menú o en ventana Pop-up).
  - 'SandboxAppShell': Menú de Inicio Real, navegación unificada (Menú, Telemetría,
    Ajustes) y modal de confirmación de cambio de semilla generativa.
"""
from .clinical_telemetry_view import ClinicalTelemetryRenderer
from .app_shell import SandboxAppShell

__all__ = ["ClinicalTelemetryRenderer", "SandboxAppShell"]
