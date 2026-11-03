"""
Paquete 'core.layers': Segundo Modo de Renderizado y Evaluación Topográfica
mediante Capas, Máscaras y Lectura Rasterizada Continua.
"""
from .raster_layer import ContinuousSandMap, RasterMaskLayer, LayerEvaluationResult
from .layered_renderer import LayeredRendererMixin

__all__ = [
    "ContinuousSandMap",
    "RasterMaskLayer",
    "LayerEvaluationResult",
    "LayeredRendererMixin",
]
