import time
import unittest
from unittest.mock import patch

import numpy as np

from core.network.tcp_bridge import SandboxTCPBridge


class SandReferenceTest(unittest.TestCase):
    def setUp(self):
        with patch("threading.Thread.start"):
            self.bridge = SandboxTCPBridge()
        self.bridge._connected.set()
        self.bridge.set_grid_size(2, 2)
        self.bridge._continuous_mm = np.array([[-210, -200], [-200, -190]], dtype=np.float32)
        self.bridge._rx_frame_seq = 1
        self.bridge._elevation_ready = True
        self.bridge._last_elevation_at = time.monotonic()

    def test_zero_applies_to_coarse_and_continuous_maps(self):
        self.assertEqual(self.bridge.get_heights(), [-210, -200, -200, -190])
        sand_map = type("SandMap", (), {"np_grid": np.zeros((2, 2), dtype=np.float32)})()
        self.bridge.sync_to_sand_map(sand_map)
        self.assertEqual(self.bridge.capture_reference_mm(), -200)
        self.assertEqual(self.bridge.get_heights(), [-10, 0, 0, 10])
        self.assertTrue(self.bridge.sync_to_sand_map(sand_map))
        np.testing.assert_array_equal(sand_map.np_grid, [[-10, 0], [0, 10]])
        self.bridge.reset()
        self.assertEqual(self.bridge.reference_mm, -200)
        self.assertEqual(self.bridge.get_heights(), [-10, 0, 0, 10])
        self.bridge.set_reference_mm(-201)
        self.assertEqual(self.bridge.get_heights(), [-9, 1, 1, 11])
        self.bridge.set_reference_mm(0)
        self.assertEqual(self.bridge.get_heights(), [-210, -200, -200, -190])

    def test_capture_requires_a_live_grid(self):
        self.bridge._last_elevation_at -= 2
        with self.assertRaises(ValueError):
            self.bridge.capture_reference_mm()
        self.assertEqual(self.bridge.reference_mm, 0)
        self.bridge._last_elevation_at = time.monotonic()
        self.bridge._force_disconnect()
        self.bridge._connected.set()
        with self.assertRaises(ValueError):
            self.bridge.capture_reference_mm()
