import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import giza_scan as scan


class ScanTests(unittest.TestCase):
    def test_flat_residual_on_slope(self):
        xy = scan.grid(160)
        z = xy @ [.15, -.07] + 70
        self.assertAlmostEqual(scan.local(z, xy, [[0,0]], plane=True)[0], 0)

    def test_missing_coverage(self):
        xy = scan.grid(160)
        z = np.where(xy[:,0] < 0, np.nan, 1.)
        self.assertTrue(np.isnan(scan.local(z, xy, [[0,0]])[0]))

    def test_all_eight_signs_required(self):
        fields = {f"{band}_{year}": np.full(3, 1. if band.startswith("v") else -1.)
                  for band in scan.BANDS for year in (2024,2025)}
        fields["B11_2024"][1:] = [1, np.nan]
        scores, _ = scan.score(fields)
        np.testing.assert_allclose(scores, [1, -1, np.nan])

    def test_translation_keeps_footprint(self):
        xy = scan.grid(300)
        scores = np.where(np.all(xy == [40,0], axis=1), 1., -1.)
        stats = scan.compare({"score": scores}, np.array([[0,0]]))
        self.assertEqual(stats["near_hits"], 1)
        self.assertEqual(stats["matching_shifts"], 13)
        self.assertEqual(stats["valid_shifts"], 361)
