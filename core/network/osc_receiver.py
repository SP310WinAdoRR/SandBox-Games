"""
Adaptador de Recepción de Datos Topográficos (UDP/OSC RX).

Implementa el puerto 'ISandInputPort' para procesar los flujos de telemetría de elevación
emitidos por el motor de captura Magic Sand en C++ a través de la dirección '/sandbox/grid'.
"""
from __future__ import annotations
import threading
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer
from core.contracts import ISandInputPort


class _ReusableOSCUDPServer(BlockingOSCUDPServer):
    """
    Extensión de 'BlockingOSCUDPServer' con reutilización de dirección de socket ('SO_REUSEADDR').
    Permite reiniciar la aplicación sin bloqueos por sockets en estado TIME_WAIT.
    """
    allow_reuse_address = True


class OSCSandInputAdapter(ISandInputPort):
    """
    Adaptador concreto de entrada OSC para la captura de alturas de arena.
    
    Gestiona un hilo demonio que escucha datagramas UDP en el puerto asignado (por defecto 7000),
    decodifica las alturas en milímetros y proporciona acceso seguro (mediante exclusión mutua)
    a los valores topográficos actuales de la cuadrícula.
    """

    def __init__(self, ip: str = "127.0.0.1", port: int = 7000, cols: int = 2, rows: int = 2):
        """
        Inicializa el adaptador y arranca el servidor de escucha en segundo plano.

        Args:
            ip (str): Dirección IP de enlace para el socket UDP (por defecto '127.0.0.1').
            port (int): Puerto de escucha UDP para recepción de alturas (por defecto 7000).
            cols (int): Cantidad inicial de columnas de la cuadrícula.
            rows (int): Cantidad inicial de filas de la cuadrícula.
        """
        self.cols = max(1, int(cols))
        self.rows = max(1, int(rows))
        self.heights = [0.0] * (self.cols * self.rows)
        self.rx_packet_count = 0
        self.lock = threading.Lock()
        self.ip = ip
        self.port = port
        self.server: BlockingOSCUDPServer | None = None
        self.thread: threading.Thread | None = None
        self._start_server()

    def _on_grid_message(self, address: str, *args) -> None:
        """
        Manejador de callback para datagramas OSC recibidos en '/sandbox/grid'.
        Convierte los argumentos a float e implementa remuestreo defensivo si la cantidad
        de datos recibida difiere temporalmente del tamaño de la cuadrícula local.
        """
        with self.lock:
            incoming = [float(h) for h in args]
            self.rx_packet_count += 1
            expected = self.cols * self.rows
            if len(incoming) == expected:
                self.heights = incoming
            elif len(incoming) > 0 and expected > 0:
                # Durante transiciones de resolución de cuadrícula, si llega un paquete con la resolución
                # anterior, se realiza una interpolación por vecino más próximo para mantener consistencia dimensional
                self.heights = [
                    incoming[min(len(incoming) - 1, int(i * len(incoming) / expected))]
                    for i in range(expected)
                ]

    def _start_server(self) -> None:
        """
        Configura el despachador de eventos OSC e inicia el bucle de recepción en un hilo demonio.
        """
        dispatcher = Dispatcher()
        dispatcher.map("/sandbox/grid", self._on_grid_message)
        try:
            self.server = _ReusableOSCUDPServer((self.ip, self.port), dispatcher)
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()
            print(f"[OSCSandInputAdapter] Receptor OSC activo en {self.ip}:{self.port}")
        except Exception as e:
            print(f"[OSCSandInputAdapter] Error al enlazar socket receptor OSC en {self.ip}:{self.port}: {e}")

    def set_grid_size(self, cols: int, rows: int) -> None:
        """
        Actualiza las dimensiones lógicas de la cuadrícula y redimensiona el vector de alturas.

        Args:
            cols (int): Nuevo número de columnas horizontales.
            rows (int): Nuevo número de filas verticales.
        """
        with self.lock:
            new_cols = max(1, int(cols))
            new_rows = max(1, int(rows))
            expected = new_cols * new_rows
            if (new_cols, new_rows) != (self.cols, self.rows) or len(self.heights) != expected:
                self.cols = new_cols
                self.rows = new_rows
                self.heights = [0.0] * expected

    def get_heights(self) -> list[float]:
        """
        Retorna una copia segura del vector de alturas en milímetros para la cuadrícula actual.

        Returns:
            list[float]: Lista de longitud (cols * rows) con las elevaciones medias en mm.
        """
        with self.lock:
            expected = self.cols * self.rows
            if len(self.heights) == expected:
                return list(self.heights)
            elif len(self.heights) < expected:
                return list(self.heights) + [0.0] * (expected - len(self.heights))
            return list(self.heights[:expected])

    def reset(self) -> None:
        """
        Restablece todos los valores de altura a nivel neutro (0.0 mm).
        """
        with self.lock:
            self.heights = [0.0] * (self.cols * self.rows)

    def close(self) -> None:
        """
        Detiene el servidor OSC y libera el descriptor del socket UDP asociado.
        """
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
