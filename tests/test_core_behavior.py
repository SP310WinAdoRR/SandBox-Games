"""Regression tests for the gameplay, reporting, and engine interfaces."""

import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np
import pygame

from core.contracts import IProjectionOutputPort
from core.layers.raster_layer import ContinuousSandMap, RasterMaskLayer
from core.network.tcp_bridge import SandboxTCPBridge
from core.runtime.pygame_runner import EmulatorSandInputAdapter
from games.quadrant_game import create_game
from games.quadrant_game.metrics import RoundMetric, TherapyMetricsManager
from tools.mock_engine_tcp import MockCppTcpEngine


class TransportTests(unittest.TestCase):
    def wait_until(self, condition, message):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(0.01)
        self.fail(message)

    def test_elevation_and_projection_survive_reconnection(self):
        engine = MockCppTcpEngine(port=0)
        port = engine.start()
        self.addCleanup(engine.stop)
        bridge = SandboxTCPBridge(port=port)
        self.addCleanup(bridge.close)

        sand = ContinuousSandMap()
        pattern = np.linspace(-25, 40, 160 * 120, dtype=np.float32).reshape(120, 160)
        engine.set_elevation_matrix(pattern)

        def map_matches():
            bridge.sync_to_sand_map(sand)
            return np.allclose(sand.np_grid, pattern, atol=0.051)

        self.wait_until(map_matches, "The elevation map did not arrive")
        engine.stop()
        self.wait_until(lambda: not bridge.is_connected, "The closed connection stayed open")
        replacement = MockCppTcpEngine(port=port)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.wait_until(lambda: bridge.is_connected, "The client did not reconnect")

        frame = pygame.Surface((32, 24))
        frame.fill((19, 83, 141))
        bridge.send_projection_frame(frame)
        self.wait_until(lambda: replacement.rx_video_count >= 1, "The projection frame did not arrive")
        self.assertEqual(replacement.last_video_shape, (24, 32, 4))
        self.assertEqual(tuple(replacement.last_video_array[12, 16, :3]), (19, 83, 141))


class GameTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        work = temporary.name
        environment = patch.dict(os.environ, {
            "SANDBOX_GAMES_CONFIGS_DIR": str(Path(work) / "configs"),
            "SANDBOX_GAMES_RECORDS_DIR": str(Path(work) / "records"),
        })
        environment.start()
        self.addCleanup(environment.stop)

    def new_game(self, seed="test-seed"):
        return create_game(EmulatorSandInputAdapter(), Mock(spec=IProjectionOutputPort), seed=seed)

    def test_session_seed_reproduces_rounds(self):
        first, second = self.new_game(), self.new_game()
        for number in range(1, 10):
            with self.subTest(round=number):
                a, b = (game.generate_procedural_round(number) for game in (first, second))
                self.assertEqual(
                    (a.cols, a.rows, a.active_targets, a.time_limit, a.special_archetype, a.round_seed.numeric_seed),
                    (b.cols, b.rows, b.active_targets, b.time_limit, b.special_archetype, b.round_seed.numeric_seed),
                )

    def test_path_requires_all_longitudinal_segments(self):
        sand = ContinuousSandMap(30, 12)
        layer = RasterMaskLayer("CAMINO", "Path", pygame.mask.Mask((30, 12), fill=True), "ELEVATE", 20)
        sand.np_grid[:, :20] = 30
        self.assertFalse(layer.evaluate(sand).reached)
        sand.np_grid[:, 20:] = 20
        self.assertTrue(layer.evaluate(sand).reached)

    def test_seed_change_preserves_active_round_until_confirmed(self):
        game = self.new_game()
        game.start_new_game()
        game.score = 50
        game.ui_shell.request_seed_change("new-seed")
        self.assertEqual(game.score, 50)
        self.assertEqual(game.seed.seed_str, "test-seed")
        game.ui_shell.cancel_pending_seed_change()
        self.assertEqual(game.score, 50)
        game.ui_shell.request_seed_change("new-seed")
        game.ui_shell.confirm_pending_seed_change()
        self.assertEqual((game.seed.seed_str, game.round_number, game.score), ("new-seed", 1, 0))

    def test_emulator_starts_and_exits_without_hardware(self):
        result = subprocess.run(
            [sys.executable, "main.py", "--emulator", "--no-local-proj-window", "--max-seconds", "0.2"],
            cwd=ROOT, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class ReportTests(unittest.TestCase):
    def test_export_preserves_targets_and_counts_each_round_once(self):
        with tempfile.TemporaryDirectory() as work:
            metrics = TherapyMetricsManager(patient_id="test", output_dir=work, seed="test-seed")
            for target, action, threshold in ((0, "ELEVATE", 20), (1, "DIG", -20)):
                metrics.record_round(RoundMetric(1, target, action, threshold, threshold, 15, 3, True, 100))
            metrics.export_session()
            root = Path(work)
            report, = root.glob("*.json")
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual((data["rounds_completed"], data["total_score"]), (1, 200))
            self.assertEqual(len(data["rounds"]), 2)
            records, = root.glob("*.csv")
            with records.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 2)
            self.assertEqual({row["Semilla_Sesion"] for row in rows}, {"test-seed"})
            self.assertEqual({row["SubSemilla_Ronda"] for row in rows}, {"test-seed::ROUND_1"})
