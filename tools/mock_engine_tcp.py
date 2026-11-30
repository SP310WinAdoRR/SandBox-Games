#!/usr/bin/env python3
"""
Simulador y Verificador End-to-End del Servidor TCP HAL de Caja Negra ('mock_engine_tcp.py').

Emula exactamente el protocolo binario 'MSND' v1 implementado en 'CSandboxTcpBridge' (C++):
  - Escucha en TCP (por defecto 127.0.0.1:7000).
  - Acepta 'MSG_STREAM_CONFIG', 'MSG_PING', 'MSG_CLEAR_DISPLAY' y 'MSG_VIDEO_FRAME' (raw o zlib).
  - Transmite 'MSG_ELEVATION_FRAME' (matriz continua int16 en unidades de 0.1 mm a 30 Hz).
  - Incluye modo '--self-test' que valida la transmisión bidireccional real de alturas numéricas
    y la integridad/descompresión de imágenes RGBA proyectadas tanto en Modo 1 como en Modo 2.
"""
from __future__ import annotations

import argparse
import math
import os
import socket
import sys
import threading
import time
import zlib

import numpy as np

ROOT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.network.tcp_bridge import (
    ELEV_SUBHEADER_STRUCT,
    FLAG_ZLIB_COMPRESSED,
    HEADER_STRUCT,
    MSG_CLEAR_DISPLAY,
    MSG_ELEVATION_FRAME,
    MSG_PING,
    MSG_PONG,
    MSG_STREAM_CONFIG,
    MSG_VIDEO_FRAME,
    PROTOCOL_MAGIC,
    PROTOCOL_VERSION,
    STREAM_CFG_STRUCT,
    VIDEO_SUBHEADER_STRUCT,
    pack_msnd_packet,
    recv_exact,
)


class MockCppTcpEngine:
    """Servidor TCP en Python que replica el HAL agnóstico 'CSandboxTcpBridge' de C++."""

    def __init__(self, host: str = "127.0.0.1", port: int = 7000, cols: int = 160, rows: int = 120, fps: int = 30):
        self.host = host
        self.port = port
        self.cols = cols
        self.rows = rows
        self.fps = fps

        self._stop = threading.Event()
        self._listen_sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

        self.elevation_grid_mm = np.zeros((rows, cols), dtype=np.float32)
        self._grid_lock = threading.Lock()
        self.synthetic_wave = True

        # Telemetría de paquetes recibidos desde Python
        self.tx_elevation_count = 0
        self.rx_video_count = 0
        self.last_video_shape: tuple[int, int, int] | None = None
        self.last_video_array: np.ndarray | None = None
        self.last_compressed_bytes = 0

    def set_elevation_matrix(self, grid_mm: np.ndarray) -> None:
        with self._grid_lock:
            self.synthetic_wave = False
            self.elevation_grid_mm = np.asarray(grid_mm, dtype=np.float32).copy()

    def start(self) -> int:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(2)
        srv.settimeout(0.2)
        self.port = srv.getsockname()[1]
        self._listen_sock = srv
        self._stop.clear()
        self._thread = threading.Thread(target=self._serve_loop, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._stop.set()
        if self._listen_sock is not None:
            try:
                self._listen_sock.close()
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _build_elevation_packet(self, seq: int, t_sec: float) -> bytes:
        with self._grid_lock:
            cols, rows = self.cols, self.rows
            if self.synthetic_wave:
                ys = np.linspace(0.0, 1.0, rows, dtype=np.float32)[:, None]
                xs = np.linspace(0.0, 1.0, cols, dtype=np.float32)[None, :]
                cx1 = 0.35 + 0.15 * math.cos(t_sec * 1.1)
                cy1 = 0.45 + 0.15 * math.sin(t_sec * 1.1)
                cx2 = 0.68 + 0.12 * math.sin(t_sec * 0.9)
                cy2 = 0.55 + 0.12 * math.cos(t_sec * 0.9)
                mound = 42.0 * np.exp(-((xs - cx1) ** 2 + (ys - cy1) ** 2) / 0.035)
                trench = -36.0 * np.exp(-((xs - cx2) ** 2 + (ys - cy2) ** 2) / 0.030)
                grid_mm = (mound + trench).astype(np.float32)
            else:
                grid_mm = self.elevation_grid_mm
                rows, cols = grid_mm.shape

        quantized = np.clip(np.rint(grid_mm * 10.0), -32000, 32000).astype("<i2")
        sub = ELEV_SUBHEADER_STRUCT.pack(cols, rows, 520.0, 380.0, 0x05, 0, 0, 0)
        return pack_msnd_packet(MSG_ELEVATION_FRAME, sub + quantized.tobytes(), flags=0, seq=seq)

    def _serve_loop(self) -> None:
        assert self._listen_sock is not None
        t0 = time.perf_counter()
        seq = 0

        while not self._stop.is_set():
            try:
                conn, addr = self._listen_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn.settimeout(0.015)
            last_tx = 0.0

            try:
                while not self._stop.is_set():
                    now = time.perf_counter()
                    if (now - last_tx) >= (1.0 / max(1, self.fps)):
                        seq += 1
                        pkt = self._build_elevation_packet(seq, now - t0)
                        conn.sendall(pkt)
                        self.tx_elevation_count += 1
                        last_tx = now

                    try:
                        hdr = recv_exact(conn, HEADER_STRUCT.size)
                    except socket.timeout:
                        continue
                    if not hdr:
                        break

                    magic, ver, msg_type, flags, payload_len, rx_seq = HEADER_STRUCT.unpack(hdr)
                    if magic != PROTOCOL_MAGIC or ver != PROTOCOL_VERSION:
                        break

                    conn.settimeout(1.0)
                    payload = recv_exact(conn, payload_len) if payload_len > 0 else b""
                    conn.settimeout(0.015)
                    if payload is None:
                        break

                    if msg_type == MSG_STREAM_CONFIG and len(payload) >= 6:
                        req_c, req_r, req_fps, _ = STREAM_CFG_STRUCT.unpack_from(payload, 0)
                        with self._grid_lock:
                            if self.synthetic_wave:
                                self.cols = max(16, req_c)
                                self.rows = max(12, req_r)
                            self.fps = max(1, min(60, req_fps))
                    elif msg_type == MSG_VIDEO_FRAME and len(payload) >= VIDEO_SUBHEADER_STRUCT.size:
                        w, h, ch, _rmode, _ = VIDEO_SUBHEADER_STRUCT.unpack_from(payload, 0)
                        body = payload[VIDEO_SUBHEADER_STRUCT.size :]
                        self.last_compressed_bytes = len(body)
                        raw = zlib.decompress(body) if (flags & FLAG_ZLIB_COMPRESSED) else body
                        if len(raw) == w * h * ch:
                            self.last_video_shape = (h, w, ch)
                            self.last_video_array = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, ch)).copy()
                            self.rx_video_count += 1
                    elif msg_type == MSG_PING:
                        conn.sendall(pack_msnd_packet(MSG_PONG, payload[:4], flags=0, seq=rx_seq))
                    elif msg_type == MSG_CLEAR_DISPLAY:
                        self.last_video_array = None
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass


def run_self_test() -> int:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import pygame
    from core.network.tcp_bridge import SandboxTCPBridge
    from games.quadrant_game import create_game

    pygame.init()
    pygame.font.init()

    server = MockCppTcpEngine(host="127.0.0.1", port=0, cols=160, rows=120, fps=30)
    port = server.start()
    bridge = SandboxTCPBridge(host="127.0.0.1", port=port, max_tx_fps=60)

    try:
        # 1. Esperar handshake y recepción de mapas continuos reales
        deadline = time.perf_counter() + 3.0
        while time.perf_counter() < deadline and bridge.rx_frames_total < 3:
            time.sleep(0.02)

        assert bridge.is_connected, "El cliente Python no logró conectar al servidor TCP."
        assert bridge.rx_frames_total >= 3, "No se recibieron matrices de elevación por TCP."

        # 2. Inyectar un patrón numérico conocido (+38.5 mm izquierda, -29.0 mm derecha) y verificar precisión
        known = np.zeros((120, 160), dtype=np.float32)
        known[:, :80] = 38.5
        known[:, 80:] = -29.0
        server.set_elevation_matrix(known)
        prev_rx = bridge.rx_frames_total
        deadline = time.perf_counter() + 2.0
        while time.perf_counter() < deadline and bridge.rx_frames_total <= prev_rx + 1:
            time.sleep(0.02)

        bridge.set_grid_size(2, 1)
        q_heights = bridge.get_heights()
        assert abs(q_heights[0] - 38.5) < 0.2 and abs(q_heights[1] - (-29.0)) < 0.2, f"Lectura errónea: {q_heights}"

        # 3. Instanciar juego real, proyectar Modo 1 (Grilla) y Modo 2 (BOSS_SHAPE + WINDING_PATH) de vuelta al servidor
        game = create_game(bridge, bridge, patient_id="SELF_TEST_TCP", seed=777)
        proj_surf = pygame.Surface((800, 600))

        for phase in ("NONE", "BOSS_SHAPE", "WINDING_PATH"):
            if phase == "NONE":
                game.trigger_normal_round()
            else:
                game.trigger_special_round(phase)
            game.update(1 / 60.0)
            game.render_projection(proj_surf)
            time.sleep(0.04)  # Respetar ventana de rate-limit
            prev_vid = server.rx_video_count
            bridge.send_projection_frame(proj_surf)

            deadline = time.perf_counter() + 2.0
            while time.perf_counter() < deadline and server.rx_video_count <= prev_vid:
                time.sleep(0.01)

            assert server.rx_video_count > prev_vid, f"El servidor no recibió el frame proyectado en fase {phase}"
            assert server.last_video_shape == (600, 800, 4), f"Dimensiones inesperadas: {server.last_video_shape}"
            assert server.last_video_array is not None and int(server.last_video_array[:, :, :3].sum()) > 100000

        ratio_pct = 100.0 * server.last_compressed_bytes / (800 * 600 * 4)
        print("==================================================================")
        print(" [SELF-TEST TCP HAL OK] Verificación bidireccional completada:")
        print(f"   - Matrices 160x120 recibidas desde motor : {bridge.rx_frames_total}")
        print(f"   - Precisión numérica izquierda/derecha   : {q_heights[0]:+.1f} mm / {q_heights[1]:+.1f} mm")
        print(f"   - Imágenes 800x600 RGBA recibidas en C++ : {server.rx_video_count}")
        print(f"   - Tamaño comprimido zlib por frame       : {server.last_compressed_bytes / 1024:.1f} KB ({ratio_pct:.1f}% del raw)")
        print("==================================================================")
        return 0
    finally:
        bridge.close()
        server.stop()
        pygame.quit()


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulador TCP HAL de Magic-Sand-Expanded")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7000)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--self-test", action="store_true", help="Ejecutar prueba automática bidireccional y salir")
    args = parser.parse_args()

    if args.self_test:
        sys.exit(run_self_test())

    srv = MockCppTcpEngine(host=args.host, port=args.port, fps=args.fps)
    bound = srv.start()
    print(f"[Mock C++ TCP HAL] Escuchando en {args.host}:{bound} ({srv.cols}x{srv.rows} @ {args.fps} Hz). Ctrl+C para salir.")
    try:
        while True:
            time.sleep(1.0)
            print(
                f"  Estado -> Elevaciones TX: {srv.tx_elevation_count} | "
                f"Frames Video RX: {srv.rx_video_count} | "
                f"Última resolución: {srv.last_video_shape}"
            )
    except KeyboardInterrupt:
        print("\nDeteniendo simulador TCP...")
    finally:
        srv.stop()


if __name__ == "__main__":
    main()
