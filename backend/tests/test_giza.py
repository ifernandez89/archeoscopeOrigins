import unittest
from unittest.mock import patch

import numpy as np

from scripts import benchmark_giza as giza


class GizaTests(unittest.TestCase):
    def setUp(self):
        self.x, self.y = np.meshgrid(np.arange(-10, 10), np.arange(-10, 10))
        self.values = np.where(np.maximum(abs(self.x), abs(self.y)) < 5, 8., 3.)

    def test_ring_excludes_core(self):
        row = giza.contrast(self.values, self.x, self.y, 10)
        self.assertEqual(row["delta"], 5)
        self.assertEqual(row["core"]["n"], 81)
        self.assertEqual(row["ring"]["n"], 280)

    def test_missing_is_not_zero(self):
        self.values[self.x < 0] = np.nan
        self.assertIsNone(giza.contrast(self.values, self.x, self.y, 10)["delta"])

    def test_insufficient_samples(self):
        self.assertIsNone(giza.contrast(self.values, self.x, self.y, 2)["delta"])

    def test_missing_band(self):
        with patch.object(giza, "read", side_effect=[{}, {"collection": ["id", "vv"]}]):
            with self.assertRaisesRegex(ValueError, "Missing bands"):
                giza.validate()

    def test_wrong_scene(self):
        with patch.object(giza, "read", side_effect=[{"vv": {"scene": "wrong"}},
                                                     {"collection": ["id", "vv"]}]):
            with self.assertRaisesRegex(ValueError, "Invalid provenance"):
                giza.validate()
