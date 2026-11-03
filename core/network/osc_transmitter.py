"""
Adaptador de Transmisión de Comandos de Proyección (UDP/OSC TX).

Implementa el puerto 'IProjectionOutputPort' para emitir mensajes OSC hacia el proyector
colocalizado a través del motor gráfico Magic Sand en C++ (puerto 7001 por defecto).
"""
from __future__ import annotations
from pythonosc.udp_client import SimpleUDPClient
from core.contracts import IProjectionOutputPort


class OSCProjectionOutputAdapter(IProjectionOutputPort):
    """
    Cliente UDP/OSC que serializa y transmite órdenes de renderizado hacia el sistema de proyección.
    
    Gestiona la conexión con el motor en C++, permitiendo configurar la grilla, actualizar
    estados cromáticos de cuadrantes, animar barras de progreso, dibujar el cronómetro HUD
    y desplegar alertas textuales en el terreno.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 7001):
        """
        Inicializa el cliente OSC de emisión.

        Args:
            host (str): Dirección IP de destino (por defecto '127.0.0.1').
            port (int): Puerto UDP de destino (por defecto 7001).
        """
        self.host = host
        self.port = port
        self.client: SimpleUDPClient | None = None
        self.reconfigure_endpoint(host, port)

    def reconfigure_endpoint(self, host: str, port: int) -> None:
        """
        Actualiza el destino de red y reasigna el cliente UDP de emisión.

        Args:
            host (str): Dirección IP o nombre de host destino.
            port (int): Puerto UDP destino.
        """
        self.host = host
        self.port = port
        try:
            self.client = SimpleUDPClient(host, port)
        except Exception as e:
            print(f"[OSCProjectionOutputAdapter] Advertencia al configurar destino {host}:{port}: {e}")

    def send_grid_setup(self, cols: int, rows: int) -> None:
        """
        Emite la configuración dimensional de la cuadrícula a '/render/grid/setup'.

        Args:
            cols (int): Cantidad de columnas.
            rows (int): Cantidad de filas.
        """
        if self.client:
            self.client.send_message("/render/grid/setup", [int(cols), int(rows)])

    def send_cell_state(
        self,
        index: int,
        r: int,
        g: int,
        b: int,
        alpha: float = 1.0,
        text: str = "",
    ) -> None:
        """
        Emite el color y texto de una celda a '/render/grid/cell'.

        Args:
            index (int): Índice plano lineal de la celda.
            r (int): Valor rojo (0-255).
            g (int): Valor verde (0-255).
            b (int): Valor azul (0-255).
            alpha (float): Nivel de opacidad (0.0-1.0).
            text (str): Texto superpuesto opcional.
        """
        if self.client:
            self.client.send_message(
                "/render/grid/cell",
                [int(index), int(r), int(g), int(b), float(alpha), str(text)],
            )

    def send_cell_progress(
        self,
        index: int,
        base_col: tuple[int, int, int],
        inner_col: tuple[int, int, int],
        inner_scale: float,
    ) -> None:
        """
        Emite una actualización concéntrica de progreso a '/render/grid/cell_progress'.

        Args:
            index (int): Índice de la celda objetivo.
            base_col (tuple[int, int, int]): Color RGB de fondo.
            inner_col (tuple[int, int, int]): Color RGB del cuadro concéntrico de progreso.
            inner_scale (float): Factor de escala radial (0.0-1.0).
        """
        if self.client:
            self.client.send_message(
                "/render/grid/cell_progress",
                [
                    int(index),
                    int(base_col[0]), int(base_col[1]), int(base_col[2]),
                    int(inner_col[0]), int(inner_col[1]), int(inner_col[2]),
                    float(inner_scale),
                ],
            )

    def send_hud_timer(
        self,
        progress: float,
        r: int = 255,
        g: int = 255,
        b: int = 255,
        alpha: int = 75,
    ) -> None:
        """
        Emite la actualización del cronómetro circular a '/render/hud/timer'.

        Args:
            progress (float): Proporción de tiempo restante (0.0 a 1.0).
            r (int): Componente rojo del cronómetro.
            g (int): Componente verde del cronómetro.
            b (int): Componente azul del cronómetro.
            alpha (int): Opacidad alfa (0 a 255).
        """
        if self.client:
            self.client.send_message(
                "/render/hud/timer",
                [float(progress), int(r), int(g), int(b), int(alpha)],
            )

    def send_hud_stats(self, round_num: int, score: int) -> None:
        """
        Emite el número de ronda y puntaje actual a '/render/hud/stats'.

        Args:
            round_num (int): Número de ronda en progreso.
            score (int): Puntaje acumulado.
        """
        if self.client:
            self.client.send_message("/render/hud/stats", [int(round_num), int(score)])

    def send_hud_title(self, text: str) -> None:
        """
        Emite un aviso de instrucción central a '/render/hud/title'.

        Args:
            text (str): Texto central a desplegar sobre el terreno.
        """
        if self.client:
            self.client.send_message("/render/hud/title", [str(text)])

    def send_round_clear(self) -> None:
        """
        Emite la orden de limpieza total de gráficos a '/render/clear'.
        """
        if self.client:
            self.client.send_message("/render/clear", [])
