"""Cliente MSND v1 para recibir elevaciones y enviar cuadros al motor C++."""
from __future__ import annotations

import queue
import socket
import struct
import threading
import time
import zlib
from typing import Any

import numpy as np
import pygame

from core.contracts import IProjectionOutputPort, ISandInputPort

PROTOCOL_MAGIC = 0x444E534D  # Little-endian "MSND"
PROTOCOL_VERSION = 1

MSG_ELEVATION_FRAME = 0x01
MSG_VIDEO_FRAME = 0x10
MSG_STREAM_CONFIG = 0x11
MSG_CLEAR_DISPLAY = 0x12
MSG_PING = 0x7F
MSG_PONG = 0x80

FLAG_ZLIB_COMPRESSED = 0x0001

HEADER_STRUCT = struct.Struct("<IBBHII")  # 16 bytes: magic, ver, type, flags, payload_len, seq
ELEV_SUBHEADER_STRUCT = struct.Struct("<HHffBBBB")  # 16 bytes: cols, rows, roi_w, roi_h, meta, r1, r2, r3
VIDEO_SUBHEADER_STRUCT = struct.Struct("<HHBBH")  # 8 bytes: w, h, channels, render_mode, reserved
STREAM_CFG_STRUCT = struct.Struct("<HHHH")  # 8 bytes: cols, rows, fps, reserved

MAX_PAYLOAD_BYTES = 8 * 1024 * 1024


def pack_msnd_packet(msg_type: int, payload: bytes, flags: int = 0, seq: int = 0) -> bytes:
    """Construye un paquete enmarcado del protocolo binario MSND v1."""
    header = HEADER_STRUCT.pack(
        PROTOCOL_MAGIC,
        PROTOCOL_VERSION,
        msg_type & 0xFF,
        flags & 0xFFFF,
        len(payload),
        seq & 0xFFFFFFFF,
    )
    return header + payload


def recv_exact(sock: socket.socket, num_bytes: int) -> bytes | None:
    """Lee exactamente 'num_bytes' de un socket TCP bloqueante con timeout, o None si se cierra."""
    chunks: list[bytes] = []
    remaining = num_bytes
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks) if len(chunks) > 1 else (chunks[0] if chunks else b"")


class SandboxTCPBridge(ISandInputPort, IProjectionOutputPort):
    """
    Adaptador unificado TCP full-duplex (Entrada Topográfica + Salida de Framebuffer).

    Mantiene reconexión automática en segundo plano hacia el motor C++ para que el operador
    pueda abrir y cerrar el socket desde la interfaz gráfica de C++ a conveniencia sin
    reiniciar el motor de juegos en Python.
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 7000,
        stream_cols: int = 160,
        stream_rows: int = 120,
        sensor_fps: int = 30,
        max_tx_fps: int = 30,
        zlib_level: int = 1,
        render_mode: int = 0,
        preserve_endpoint_on_env_load: bool = True,
    ):
        self.host = str(host)
        self.port = int(port)
        self.stream_cols = max(16, int(stream_cols))
        self.stream_rows = max(12, int(stream_rows))
        self.sensor_fps = max(1, min(60, int(sensor_fps)))
        self.max_tx_fps = max(5, min(60, int(max_tx_fps)))
        self.zlib_level = max(0, min(9, int(zlib_level)))
        self.render_mode = int(render_mode) & 0xFF
        self._preserve_initial_endpoint = bool(preserve_endpoint_on_env_load)
        self._initial_reconfigure_skipped = False

        # Estado lógico de cuadrícula para Modo 1 (ISandInputPort)
        self.grid_cols = 2
        self.grid_rows = 2

        # Matriz continua recibida desde C++ (mm en float32)
        self._data_lock = threading.Lock()
        self._continuous_mm: np.ndarray = np.zeros((self.stream_rows, self.stream_cols), dtype=np.float32)
        self._coarse_cache: list[float] = [0.0] * (self.grid_cols * self.grid_rows)
        self._coarse_dirty = True
        self._rx_frame_seq = 0
        self._last_synced_map_seq = -1
        self._meta_calibrated = False
        self._meta_inverted = False
        self._meta_synthetic = False
        self._reference_mm = 0.0
        self._last_elevation_at = 0.0
        self._elevation_ready = False

        # Mapa continuo enlazado opcionalmente (Modo 2 directo sin pérdida de resolución)
        self._bound_sand_map: Any | None = None

        # Cola de salida de frames de video con descarte automático de cuadros antiguos (maxsize=1)
        self._tx_queue: queue.Queue[tuple[int, int, int, bytes] | bytes | None] = queue.Queue(maxsize=1)
        self._last_frame_submit_ts = 0.0
        self._last_frame_hash: int | None = None
        self._last_submitted_seq_on_idle = 0

        # Estado de conexión y telemetría
        self._sock_lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._connected = threading.Event()
        self._stop_event = threading.Event()
        self._tx_seq = 0
        self.rx_frames_total = 0
        self.tx_frames_total = 0

        self._rx_thread = threading.Thread(target=self._connection_and_rx_loop, name="SandboxTCP-RX", daemon=True)
        self._tx_thread = threading.Thread(target=self._tx_worker_loop, name="SandboxTCP-TX", daemon=True)
        self._rx_thread.start()
        self._tx_thread.start()

    @property
    def is_connected(self) -> bool:
        """Indica si el socket TCP se encuentra actualmente conectado al motor C++."""
        return self._connected.is_set()

    @property
    def reference_mm(self) -> float:
        """Altura de la referencia local en las coordenadas del motor C++."""
        with self._data_lock:
            return self._reference_mm

    def _set_reference_locked(self, height_mm: float) -> None:
        self._reference_mm = min(500.0, max(-500.0, height_mm))
        self._coarse_dirty = True
        self._last_synced_map_seq = -1

    def set_reference_mm(self, height_mm: float) -> None:
        if not np.isfinite(height_mm):
            raise ValueError("La referencia debe ser un número finito.")
        with self._data_lock:
            self._set_reference_locked(height_mm)

    def capture_reference_mm(self) -> float:
        """Toma la mediana de la última cuadrícula TCP utilizable como cero."""
        with self._data_lock:
            if (not self.is_connected or not self._elevation_ready
                    or time.monotonic() - self._last_elevation_at > 1.5):
                raise ValueError("Espera una cuadrícula TCP activa para marcar el nuevo cero.")
            height = float(np.median(self._continuous_mm))
            if not -500.0 <= height <= 500.0:
                raise ValueError("La altura medida está fuera del rango de ajuste.")
            self._set_reference_locked(height)
            return height

    def bind_continuous_map(self, sand_map: Any) -> None:
        """
        Enlaza opcionalmente una instancia de 'ContinuousSandMap' para sincronizarle
        la matriz nativa 160x120 directamente sin pasar por submuestreo de cuadrantes.
        """
        self._bound_sand_map = sand_map

    def sync_to_sand_map(self, sand_map: Any) -> bool:
        """
        Copia la última matriz 2D recibida hacia 'sand_map.np_grid' únicamente si llegó
        un paquete nuevo desde la última llamada. Retorna True si hubo actualización.
        """
        with self._data_lock:
            if self._rx_frame_seq == self._last_synced_map_seq or self._rx_frame_seq == 0:
                return False
            src = self._continuous_mm - self._reference_mm
            self._last_synced_map_seq = self._rx_frame_seq

        target_h, target_w = sand_map.np_grid.shape
        if src.shape == (target_h, target_w):
            if not np.allclose(sand_map.np_grid, src, atol=0.05):
                np.copyto(sand_map.np_grid, src)
                sand_map.mark_dirty() if hasattr(sand_map, "mark_dirty") else setattr(sand_map, "_dirty_surface", True)
                return True
            return False

        # Reescalado bilineal ligero si las dimensiones difieren
        sand_map.sync_from_coarse_heights(src.ravel(), src.shape[1], src.shape[0])
        return True


    # ISandInputPort

    def set_grid_size(self, cols: int, rows: int) -> None:
        new_c = max(1, int(cols))
        new_r = max(1, int(rows))
        with self._data_lock:
            if (new_c, new_r) != (self.grid_cols, self.grid_rows):
                self.grid_cols = new_c
                self.grid_rows = new_r
                self._coarse_dirty = True

    def get_heights(self) -> list[float]:
        with self._data_lock:
            if not self._coarse_dirty and len(self._coarse_cache) == self.grid_cols * self.grid_rows:
                return list(self._coarse_cache)

            mat = self._continuous_mm
            h, w = mat.shape
            cols, rows = self.grid_cols, self.grid_rows

            if h % rows == 0 and w % cols == 0:
                reduced = mat.reshape(rows, h // rows, cols, w // cols).mean(axis=(1, 3))
                self._coarse_cache = reduced.astype(np.float32).ravel().tolist()
            else:
                ys = np.linspace(0, h, rows + 1, dtype=np.int32)
                xs = np.linspace(0, w, cols + 1, dtype=np.int32)
                out: list[float] = []
                for r in range(rows):
                    y0, y1 = ys[r], max(ys[r] + 1, ys[r + 1])
                    for c in range(cols):
                        x0, x1 = xs[c], max(xs[c] + 1, xs[c + 1])
                        out.append(float(mat[y0:y1, x0:x1].mean()))
                self._coarse_cache = out

            if self._rx_frame_seq:
                self._coarse_cache = [height - self._reference_mm for height in self._coarse_cache]
            self._coarse_dirty = False
            return list(self._coarse_cache)

    def reset(self) -> None:
        # Cambiar una ronda solo vuelve a sincronizar la arena real y conserva el cero local.
        with self._data_lock:
            self._last_synced_map_seq = -1


    # IProjectionOutputPort (No-ops para comandos discretos; usa framebuffer completo)

    def reconfigure_endpoint(self, host: str, port: int) -> None:
        # Evitar que la carga inicial de default.env (puerto OSC 7001) pise el puerto TCP CLI (7000)
        if self._preserve_initial_endpoint and not self._initial_reconfigure_skipped:
            self._initial_reconfigure_skipped = True
            return
        new_host = str(host).strip() or "127.0.0.1"
        new_port = int(port)
        if (new_host, new_port) != (self.host, self.port) and 1024 <= new_port <= 65535:
            self.host = new_host
            self.port = new_port
            self._force_disconnect()

    def send_grid_setup(self, cols: int, rows: int) -> None:
        return None

    def send_cell_state(
        self,
        index: int,
        r: int,
        g: int,
        b: int,
        alpha: float = 1.0,
        text: str = "",
    ) -> None:
        return None

    def send_cell_progress(
        self,
        index: int,
        base_col: tuple[int, int, int],
        inner_col: tuple[int, int, int],
        inner_scale: float,
    ) -> None:
        return None

    def send_hud_timer(
        self,
        progress: float,
        r: int = 255,
        g: int = 255,
        b: int = 255,
        alpha: int = 75,
    ) -> None:
        return None

    def send_hud_stats(self, round_num: int, score: int) -> None:
        return None

    def send_hud_title(self, text: str) -> None:
        return None

    def send_round_clear(self) -> None:
        if not self._connected.is_set():
            return
        pkt = pack_msnd_packet(MSG_CLEAR_DISPLAY, b"", flags=0, seq=self._next_seq())
        self._enqueue_tx_item(pkt)

    def send_projection_frame(self, surface: pygame.Surface) -> None:
        """
        Encola el fotograma proyectado hacia el hilo compresor/emisor TCP respetando
        la tasa máxima de envío y descartando cuadros idénticos consecutivos para ahorrar CPU/red.
        """
        if not self._connected.is_set():
            return

        now = time.perf_counter()
        min_dt = 1.0 / float(self.max_tx_fps)
        if (now - self._last_frame_submit_ts) < min_dt:
            return

        w, h = surface.get_size()
        if w < 16 or h < 16:
            return

        raw_rgba = pygame.image.tobytes(surface, "RGBA")
        # Hash ultrarrápido de muestra + extremos para evitar recomprimir frames estáticos (salvo keepalive cada 0.5s)
        stride = max(64, len(raw_rgba) // 512)
        quick_sig = hash((w, h, raw_rgba[::stride]))
        if quick_sig == self._last_frame_hash and (now - self._last_frame_submit_ts) < 0.5:
            return

        self._last_frame_hash = quick_sig
        self._last_frame_submit_ts = now
        self._enqueue_tx_item((w, h, 4, raw_rgba))

    def send_raw_rgba_bytes(self, width: int, height: int, raw_bytes: bytes, channels: int = 4) -> None:
        """Utilidad directa para pruebas automatizadas sin requerir ventana SDL."""
        if not self._connected.is_set():
            return
        self._enqueue_tx_item((int(width), int(height), int(channels), raw_bytes))


    # Gestión interna de hilos y sockets TCP

    def _next_seq(self) -> int:
        self._tx_seq = (self._tx_seq + 1) & 0xFFFFFFFF
        return self._tx_seq

    def _enqueue_tx_item(self, item: tuple[int, int, int, bytes] | bytes) -> None:
        try:
            self._tx_queue.put_nowait(item)
        except queue.Full:
            try:
                self._tx_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._tx_queue.put_nowait(item)
            except queue.Full:
                pass

    def _force_disconnect(self) -> None:
        with self._data_lock:
            self._elevation_ready = False
        self._connected.clear()
        with self._sock_lock:
            sock = self._sock
            self._sock = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def _connection_and_rx_loop(self) -> None:
        logged_waiting = False
        while not self._stop_event.is_set():
            sock: socket.socket | None = None
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.settimeout(1.5)
                sock.connect((self.host, self.port))
                sock.settimeout(2.0)

                with self._sock_lock:
                    self._sock = sock
                self._last_frame_hash = None
                self._connected.set()
                logged_waiting = False
                print(
                    f"[TCP Bridge] Conectado al motor C++ en {self.host}:{self.port} "
                    f"(matriz {self.stream_cols}x{self.stream_rows} @ {self.sensor_fps} Hz)"
                )

                # Negociar resolución continua deseada con el HAL C++
                cfg_payload = STREAM_CFG_STRUCT.pack(self.stream_cols, self.stream_rows, self.sensor_fps, 0)
                cfg_pkt = pack_msnd_packet(MSG_STREAM_CONFIG, cfg_payload, flags=0, seq=self._next_seq())
                sock.sendall(cfg_pkt)

                while not self._stop_event.is_set() and self._connected.is_set():
                    try:
                        hdr_bytes = recv_exact(sock, HEADER_STRUCT.size)
                    except socket.timeout:
                        # Enviar PING silencioso si no llegan paquetes (ej. motor pausado)
                        ping_pkt = pack_msnd_packet(MSG_PING, b"PING", flags=0, seq=self._next_seq())
                        self._enqueue_tx_item(ping_pkt)
                        continue

                    if not hdr_bytes:
                        break

                    magic, ver, msg_type, _flags, payload_len, _seq = HEADER_STRUCT.unpack(hdr_bytes)
                    if magic != PROTOCOL_MAGIC or ver != PROTOCOL_VERSION or payload_len > MAX_PAYLOAD_BYTES:
                        print("[TCP Bridge] Cabecera MSND inválida; reiniciando conexión.")
                        break

                    payload = recv_exact(sock, payload_len) if payload_len > 0 else b""
                    if payload is None:
                        break

                    if msg_type == MSG_ELEVATION_FRAME and len(payload) >= ELEV_SUBHEADER_STRUCT.size:
                        cols, rows, _roi_w, _roi_h, meta, _r1, _r2, _r3 = ELEV_SUBHEADER_STRUCT.unpack_from(payload, 0)
                        expected_bytes = ELEV_SUBHEADER_STRUCT.size + (cols * rows * 2)
                        if cols > 0 and rows > 0 and len(payload) == expected_bytes:
                            grid_i16 = np.frombuffer(
                                payload,
                                dtype="<i2",
                                count=cols * rows,
                                offset=ELEV_SUBHEADER_STRUCT.size,
                            )
                            grid_mm = (grid_i16.astype(np.float32) * np.float32(0.1)).reshape((rows, cols))
                            with self._data_lock:
                                self._continuous_mm = grid_mm
                                self._coarse_dirty = True
                                self._rx_frame_seq += 1
                                self._meta_calibrated = bool(meta & 0x01)
                                self._meta_inverted = bool(meta & 0x02)
                                self._meta_synthetic = bool(meta & 0x04)
                                self._last_elevation_at = time.monotonic()
                                # Motores anteriores no envían 0x10. Sus matrices no nulas siguen siendo utilizables.
                                self._elevation_ready = bool(meta & 0x14) or bool(np.any(grid_i16))
                            self.rx_frames_total += 1
            except (ConnectionRefusedError, TimeoutError, socket.timeout, OSError):
                if not logged_waiting and not self._stop_event.is_set():
                    print(
                        f"[TCP Bridge] Esperando apertura del socket en C++ ({self.host}:{self.port})... "
                        f"(actívelo en el panel 'External Engine (TCP HAL)' o con tecla [B])"
                    )
                    logged_waiting = True
            finally:
                if self._connected.is_set():
                    print(f"[TCP Bridge] Conexión cerrada con {self.host}:{self.port}. Reintentando...")
                self._force_disconnect()
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

            if not self._stop_event.is_set():
                self._stop_event.wait(0.45)

    def _tx_worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                item = self._tx_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if item is None:
                break

            if not self._connected.is_set():
                continue

            if isinstance(item, bytes):
                packet = item
            else:
                w, h, channels, raw_bytes = item
                if self.zlib_level > 0:
                    comp = zlib.compress(raw_bytes, self.zlib_level)
                    flags = FLAG_ZLIB_COMPRESSED
                    body = comp
                else:
                    flags = 0
                    body = raw_bytes
                sub = VIDEO_SUBHEADER_STRUCT.pack(w, h, channels, self.render_mode, 0)
                packet = pack_msnd_packet(MSG_VIDEO_FRAME, sub + body, flags=flags, seq=self._next_seq())

            with self._sock_lock:
                sock = self._sock
            if sock is None:
                continue

            try:
                sock.sendall(packet)
                if not isinstance(item, bytes):
                    self.tx_frames_total += 1
            except OSError:
                self._force_disconnect()

    def close(self) -> None:
        """Cierra limpiamente sockets e hilos de fondo del puente TCP."""
        self._stop_event.set()
        try:
            self._tx_queue.put_nowait(None)
        except queue.Full:
            pass
        self._force_disconnect()
        if self._rx_thread.is_alive():
            self._rx_thread.join(timeout=1.0)
        if self._tx_thread.is_alive():
            self._tx_thread.join(timeout=1.0)
