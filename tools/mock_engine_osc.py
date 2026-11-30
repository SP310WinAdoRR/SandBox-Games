#!/usr/bin/env python3
"""
Simulador de comunicación OSC del motor de captura y proyección (Magic Sand C++).

Emula los dos canales UDP/OSC del motor de captura y renderizado:
  - TX -> 127.0.0.1:7000 : Transmite alturas de la arena a 30 Hz en '/sandbox/grid'.
  - RX <- 127.0.0.1:7001 : Escucha comandos visuales emitidos por los juegos ('/render/...').

Modos de uso:
  1. Simulación interactiva con agente automático:
     Terminal 1: ./.venv/bin/python main.py --protocol osc
     Terminal 2: ./.venv/bin/python tools/mock_engine_osc.py --autopilot

  2. Prueba de integración (verificación de comunicación bidireccional sin interfaz gráfica):
     ./.venv/bin/python tools/mock_engine_osc.py --self-test
"""
from __future__ import annotations
import argparse
import random
import threading
import time
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer
from pythonosc.udp_client import SimpleUDPClient


class MockCppEngine:
    """
    Simulador del motor Magic Sand implementado en C++.

    Emula la interfaz de red UDP/OSC:
      - Transmisor TX (puerto 7000 UDP): emite tramas de altura de arena en el endpoint '/sandbox/grid'.
      - Receptor RX (puerto 7001 UDP): escucha comandos de proyección visual ('/render/...').
      - Piloto automático (autopilot): modifica proceduralmente las alturas simulando la interacción física
        del paciente según las metas proyectadas en el juego.
    """
    def __init__(self, host: str = "127.0.0.1", tx_port: int = 7000, rx_port: int = 7001):
        """
        Inicializa el estado interno del simulador de motor C++.

        Args:
            host (str): Dirección IP local o remota de enlace.
            tx_port (int): Puerto UDP de salida para emisión de alturas (/sandbox/grid).
            rx_port (int): Puerto UDP de entrada para recepción de comandos visuales (/render/...).
        """
        self.host = host
        self.tx_port = tx_port
        self.rx_port = rx_port

        self.cols = 2
        self.rows = 2
        self.heights = [0.0, 0.0, 0.0, 0.0]
        self.cell_inner_color: dict[int, tuple[int, int, int]] = {}
        self.cell_inner_scale: dict[int, float] = {}
        self.current_title = ""
        self.current_round = 0
        self.current_score = 0
        self.timer_ratio = 0.0

        self.rx_packet_count = 0
        self.tx_packet_count = 0
        self.last_rx_time = 0.0
        self.lock = threading.Lock()

        self.tx_client = SimpleUDPClient(self.host, self.tx_port)
        self.server: BlockingOSCUDPServer | None = None
        self.server_thread: threading.Thread | None = None

    def start_rx_server(self) -> None:
        """
        Inicia el servidor UDP/OSC en un hilo secundario demonizado para recibir comandos visuales.

        Mapea los endpoints de '/render/grid/setup', '/render/grid/cell', '/render/grid/cell_progress',
        '/render/hud/timer', '/render/hud/stats', '/render/hud/title' y '/render/clear'.

        Raises:
            SystemExit: Si el puerto UDP se encuentra ocupado por otra instancia o por el motor C++ real.
        """
        dispatcher = Dispatcher()
        dispatcher.map("/render/grid/setup", self._on_grid_setup)
        dispatcher.map("/render/grid/cell", self._on_grid_cell)
        dispatcher.map("/render/grid/cell_progress", self._on_grid_cell_progress)
        dispatcher.map("/render/hud/timer", self._on_hud_timer)
        dispatcher.map("/render/hud/stats", self._on_hud_stats)
        dispatcher.map("/render/hud/title", self._on_hud_title)
        dispatcher.map("/render/clear", self._on_clear)

        try:
            self.server = BlockingOSCUDPServer((self.host, self.rx_port), dispatcher)
        except OSError as e:
            if getattr(e, "errno", None) == 98:
                import sys
                sys.exit(
                    f"\n[ERROR] El puerto UDP {self.rx_port} ya está en uso (Address already in use).\n"
                    f"Esto ocurre si el motor real 'Magic-Sand' (C++) u otra instancia del simulador ya está en ejecución.\n\n"
                    f"  1. Si tienes Magic-Sand abierto: No necesitas este simulador. Presiona la tecla 'B' en Magic-Sand y ejecuta main.py.\n"
                    f"  2. Si deseas usar este simulador: Cierra primero la aplicación Magic-Sand para liberar el puerto {self.rx_port}.\n"
                )
            raise
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()

    def stop(self) -> None:
        """Detiene el servidor receptor OSC y cierra los sockets asociados."""
        if self.server:
            self.server.shutdown()
            self.server.server_close()

    def _mark_rx(self) -> None:
        """Actualiza el contador y la marca temporal de paquetes recibidos."""
        self.rx_packet_count += 1
        self.last_rx_time = time.time()

    def _on_grid_setup(self, address: str, *args) -> None:
        """Callback OSC para '/render/grid/setup': redimensiona la matriz de alturas simuladas."""
        with self.lock:
            self._mark_rx()
            if len(args) >= 2:
                new_cols, new_rows = max(1, int(args[0])), max(1, int(args[1]))
                if new_cols * new_rows != len(self.heights):
                    self.cols = new_cols
                    self.rows = new_rows
                    self.heights = [0.0] * (self.cols * self.rows)

    def _on_grid_cell(self, address: str, *args) -> None:
        """Callback OSC para '/render/grid/cell': actualiza el color estático de celda."""
        with self.lock:
            self._mark_rx()
            if len(args) >= 5:
                idx = int(args[0])
                self.cell_inner_scale[idx] = 0.0

    def _on_grid_cell_progress(self, address: str, *args) -> None:
        """Callback OSC para '/render/grid/cell_progress': actualiza color y escala del anillo de progreso."""
        with self.lock:
            self._mark_rx()
            if len(args) >= 8:
                idx = int(args[0])
                ir, ig, ib = int(args[4]), int(args[5]), int(args[6])
                scale = float(args[7])
                self.cell_inner_color[idx] = (ir, ig, ib)
                self.cell_inner_scale[idx] = scale

    def _on_hud_timer(self, address: str, *args) -> None:
        """Callback OSC para '/render/hud/timer': actualiza la fracción restante del temporizador."""
        with self.lock:
            self._mark_rx()
            if len(args) >= 1:
                self.timer_ratio = float(args[0])

    def _on_hud_stats(self, address: str, *args) -> None:
        """Callback OSC para '/render/hud/stats': actualiza el número de ronda y puntaje en curso."""
        with self.lock:
            self._mark_rx()
            if len(args) >= 2:
                self.current_round = int(args[0])
                self.current_score = int(args[1])

    def _on_hud_title(self, address: str, *args) -> None:
        """Callback OSC para '/render/hud/title': actualiza el mensaje textual proyectado."""
        with self.lock:
            self._mark_rx()
            self.current_title = str(args[0]) if args else ""

    def _on_clear(self, address: str, *args) -> None:
        """Callback OSC para '/render/clear': limpia el estado visual del HUD y las celdas."""
        with self.lock:
            self._mark_rx()
            self.current_title = ""
            self.cell_inner_scale.clear()

    def step_autopilot(self, dt: float) -> None:
        """
        Simula la modificación de alturas en la arena en respuesta a los comandos de proyección:
          - Fase de nivelación ('aplane la arena'): amortigua exponencialmente las alturas hacia 0.0 mm.
          - Cuadrante objetivo con indicación de elevar (rojo): incrementa la altura a razón de 18 mm/s.
          - Cuadrante objetivo con indicación de excavar (verde): reduce la altura a razón de 18 mm/s.

        Args:
            dt (float): Fracción de tiempo transcurrido en segundos.
        """
        with self.lock:
            title_lower = self.current_title.lower()

            if "mueva la arena" in title_lower:
                # Provocar variación > 5 mm para iniciar la partida automáticamente
                self.heights[0] = 12.0
                return

            if "aplane la arena" in title_lower or "nivela la arena" in title_lower:
                # Nivelar suavemente todos los cuadrantes hacia 0.0 mm
                for i in range(len(self.heights)):
                    if abs(self.heights[i]) < 1.5:
                        self.heights[i] = 0.0
                    else:
                        self.heights[i] *= 0.82
                return

            # Durante PLAYING: leer el color proyectado en cada celda
            rate_mm_s = 18.0
            for i in range(len(self.heights)):
                scale = self.cell_inner_scale.get(i, 0.0)
                ir, ig, ib = self.cell_inner_color.get(i, (0, 184, 220))

                if scale > 0.08:
                    # Rojo (Acumular / Poner arena) -> subir mm
                    if ir > 200 and ig < 100:
                        self.heights[i] += rate_mm_s * dt
                    # Verde (Excavar / Sacar arena) -> bajar mm
                    elif ig > 160 and ir < 100:
                        self.heights[i] -= rate_mm_s * dt

    def send_grid_frame(self) -> None:
        """
        Transmite una trama OSC con las elevaciones discretas actuales hacia el puerto TX.
        """
        with self.lock:
            payload = [float(round(h, 2)) for h in self.heights]
        self.tx_client.send_message("/sandbox/grid", payload)
        self.tx_packet_count += 1


def encode_cpp_osc_grid(heights: list[float]) -> bytes:
    """
    Replica byte por byte la función C++ CRemoteGameController::sendGridElevationsOSC()
    de Magic-Sand-Unlimited (alineación a 4 bytes y float32 Big-Endian).

    Estructura del paquete binario OSC:
      - Dirección OSC: '/sandbox/grid\\0' alineada a 4 bytes.
      - Cadena de tipo de argumentos: ',ffff...\\0' alineada a 4 bytes.
      - Valores IEEE 754 float32 empaquetados en orden Big-Endian ('>f').

    Args:
        heights (list[float]): Lista de valores de elevación en milímetros.

    Returns:
        bytes: Secuencia de bytes que conforma el datagrama UDP OSC conforme a la especificación 1.0.
    """
    import struct

    def osc_str(s: str) -> bytes:
        b = s.encode("ascii") + b"\x00"
        while len(b) % 4 != 0:
            b += b"\x00"
        return b

    pkt = bytearray()
    pkt.extend(osc_str("/sandbox/grid"))
    pkt.extend(osc_str("," + ("f" * len(heights))))
    for h in heights:
        pkt.extend(struct.pack(">f", float(h)))
    return bytes(pkt)


def run_self_test() -> int:
    """
    Ejecuta una prueba automática de integración de red bidireccional (loopback).

    Verifica de forma aislada y sin necesidad de entorno gráfico:
      1. Recepción y decodificación de paquetes binarios tipo C++ en 'OSCSandInputAdapter'.
      2. Emisión y recepción de comandos visuales de proyección ('OSCProjectionOutputAdapter')
         hacia el receptor OSC del simulador.
      3. Conmutación dinámica del tamaño de cuadrícula (2x2 -> 4x2 = 8 celdas) mediante '/render/grid/setup'.

    Returns:
        int: 0 si todas las verificaciones superaron los criterios de tolerancia; 1 en caso de fallo.
    """
    import os
    import socket
    import sys

    root_dir = os.path.dirname(os.path.abspath(__file__))
    if root_dir not in sys.path:
        sys.path.insert(0, root_dir)

    from core.network import OSCSandInputAdapter, OSCProjectionOutputAdapter

    tx_test_port = 17000
    rx_test_port = 17001

    print("=== INICIANDO PRUEBA DE INTEGRACIÓN UDP/OSC (MOTOR C++ <-> CORE NETWORK) ===")
    engine = MockCppEngine(host="127.0.0.1", tx_port=tx_test_port, rx_port=rx_test_port)
    engine.start_rx_server()

    provider = OSCSandInputAdapter(ip="127.0.0.1", port=tx_test_port, cols=2, rows=2)
    bridge = OSCProjectionOutputAdapter(host="127.0.0.1", port=rx_test_port)

    try:
        # 1. Simular envío binario exacto de C++ (CRemoteGameController::sendGridElevationsOSC)
        test_heights = [21.5, -18.0, 4.25, 0.0]
        raw_cpp_packet = encode_cpp_osc_grid(test_heights)
        raw_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for _ in range(3):
            raw_sock.sendto(raw_cpp_packet, ("127.0.0.1", tx_test_port))
            time.sleep(0.03)
        raw_sock.close()

        received_heights = provider.get_heights()
        print(f"  [1/3] TX Binario C++ (:{tx_test_port}) -> RX Juego: Enviado={test_heights} | Recibido={received_heights}")
        ok_tx = all(abs(a - b) < 0.01 for a, b in zip(test_heights, received_heights))

        # 2. Simular envío de proyección desde el Juego hacia el Motor C++ (:17001)
        bridge.send_grid_setup(2, 2)
        bridge.send_cell_progress(0, (0, 184, 220), (255, 30, 39), 0.65)
        bridge.send_hud_timer(0.75, 255, 255, 255)
        bridge.send_hud_stats(3, 250)
        bridge.send_hud_title("PRUEBA OK")
        time.sleep(0.1)

        print(
            f"  [2/3] TX Juego (:{rx_test_port}) -> RX Motor C++: Paquetes recibidos={engine.rx_packet_count} | "
            f"Nivel={engine.current_round} | Puntaje={engine.current_score} | "
            f"Escala Q1={engine.cell_inner_scale.get(0, 0.0):.2f}"
        )
        ok_rx = (
            engine.rx_packet_count >= 5
            and engine.current_round == 3
            and engine.current_score == 250
            and abs(engine.cell_inner_scale.get(0, 0.0) - 0.65) < 0.01
        )

        # 3. Verificar escalado dinámico de cuadrícula (2x2 -> 4x2 = 8 celdas)
        provider.set_grid_size(4, 2)
        bridge.send_grid_setup(4, 2)
        time.sleep(0.08)
        engine.send_grid_frame()
        time.sleep(0.08)
        resized_heights = provider.get_heights()
        ok_resize = (engine.cols == 4 and engine.rows == 2 and len(resized_heights) == 8)
        print(
            f"  [3/3] Escalado Dinámico '/render/grid/setup' (2x2 -> 4x2): "
            f"Motor=({engine.cols}x{engine.rows}) | Celdas RX={len(resized_heights)}"
        )

        if ok_tx and ok_rx and ok_resize:
            print("=== RESULTADO: CONEXIÓN BIDIRECCIONAL Y ESCALADO VERIFICADOS EXITOSAMENTE (OK) ===")
            return 0
        else:
            print("=== RESULTADO: FALLO EN LA VERIFICACIÓN DE PAQUETES ===")
            return 1
    finally:
        if provider.server:
            provider.server.shutdown()
            provider.server.server_close()
        engine.stop()


def main() -> None:
    """
    Función de arranque de la consola del simulador OSC de motor C++.

    Gestiona argumentos de línea de comandos (--autopilot, --self-test, --tx-port, --rx-port)
    y ejecuta el bucle de transmisión de alturas a 30 Hz con registro periódico de estado en consola.
    """
    parser = argparse.ArgumentParser(description="Simulador del motor Magic Sand C++ (protocolo OSC/UDP)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Dirección IP de escucha y destino (por defecto: 127.0.0.1)")
    parser.add_argument("--tx-port", type=int, default=7000, help="Puerto de destino para el envío de alturas (por defecto: 7000)")
    parser.add_argument("--rx-port", type=int, default=7001, help="Puerto de escucha para comandos de proyección (por defecto: 7001)")
    parser.add_argument("--autopilot", action="store_true", help="Ajusta automáticamente las alturas según los objetivos proyectados")
    parser.add_argument("--self-test", action="store_true", help="Ejecuta la prueba automática de comunicación bidireccional y finaliza")
    args = parser.parse_args()

    if args.self_test:
        raise SystemExit(run_self_test())

    engine = MockCppEngine(host=args.host, tx_port=args.tx_port, rx_port=args.rx_port)
    engine.start_rx_server()

    print("==========================================================================")
    print("  SIMULADOR DE MOTOR DE CAPTURA Y PROYECCIÓN (OSC/UDP) ACTIVO")
    print(f"  - Transmisión '/sandbox/grid' (30 Hz) -> {args.host}:{args.tx_port}")
    print(f"  - Recepción '/render/...'             <- {args.host}:{args.rx_port}")
    print(f"  - Modo Autopiloto                     : {'ACTIVADO' if args.autopilot else 'DESACTIVADO (Señal senoidal de prueba)'}")
    print("  Ejecución del juego en otra terminal: ./.venv/bin/python main.py")
    print("==========================================================================")

    dt = 1.0 / 30.0
    last_log = time.time()
    t0 = time.time()

    try:
        while True:
            now = time.time()
            if args.autopilot:
                engine.step_autopilot(dt)
            else:
                # Movimiento suave de prueba adaptado al número de celdas actual
                import math
                elapsed = now - t0
                with engine.lock:
                    num_c = engine.cols * engine.rows
                    engine.heights = [
                        round(20.0 * math.sin(elapsed * (0.6 + 0.1 * (i % 4)) + i * 0.9), 1)
                        for i in range(num_c)
                    ]

            engine.send_grid_frame()

            if now - last_log >= 1.0:
                connected = (now - engine.last_rx_time) < 2.5
                status = "CONECTADO" if connected else "ESPERANDO CONEXIÓN"
                h_str = ", ".join(f"Q{i+1}:{h:+.1f}mm" for i, h in enumerate(engine.heights))
                print(
                    f"[{status}] TX:{engine.tx_packet_count} RX:{engine.rx_packet_count} | "
                    f"Niv:{engine.current_round} Pts:{engine.current_score} | "
                    f"Arena=[{h_str}] | Aviso='{engine.current_title}'"
                )
                last_log = now

            time.sleep(dt)
    except KeyboardInterrupt:
        print("\n[MockCppEngine] Cerrando simulador...")
    finally:
        engine.stop()


if __name__ == "__main__":
    main()
