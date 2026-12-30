import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from hydro_atlas import (
    _pc_s2_offset,
    backtest_atlas,
    build_empirical_onset_grid,
    estimate_water_change,
    render_estimated_png,
)


def _synthetic_stage_ladder():
    """Create a 40x40 river + floodplain + bluff synthetic terrain with 5 observed stages."""
    h, w = 40, 40
    valid = np.ones((h, w), dtype=bool)
    # Columns 0..9: permanent river channel (dem=12m)
    # Columns 10..27: gently sloping floodplain (dem=12.5..18m)
    # Columns 28..39: high Parana bluff (dem=45m, must never flood)
    xx = np.broadcast_to(np.arange(w, dtype=np.float32), (h, w))
    dem = np.where(xx < 10, 12.0, np.where(xx < 28, 12.5 + (xx - 10) * 0.3, 45.0)).astype(np.float32)

    stages = []
    for stage_h, max_col in ((2.70, 10), (4.50, 14), (5.16, 18), (5.60, 22), (6.00, 26)):
        mask = xx < max_col
        if stage_h == 4.50:
            # Inject an isolated noisy puddle far inland that disappears at higher stages
            mask = mask.copy()
            mask[30:35, 32:37] = True
        stages.append((stage_h, mask, valid))
    return stages, dem, 12.0


class HydroAtlasTests(unittest.TestCase):
    def test_pc_s2_radiometric_offset_handles_2016_vs_2026(self):
        item_2016 = {"properties": {"datetime": "2016-01-10T14:01:12Z"}}
        scale, offset, nodata = _pc_s2_offset({}, item_2016)
        self.assertAlmostEqual(scale, 0.0001)
        self.assertAlmostEqual(offset, 0.0)
        self.assertEqual(nodata, 0)

        item_2026 = {"properties": {"datetime": "2026-11-28T14:01:01Z", "s2:processing_baseline": "05.13"}}
        asset_2026 = {"raster:bands": [{"scale": 0.0001, "offset": -0.1, "nodata": 0}]}
        scale2, offset2, _ = _pc_s2_offset(asset_2026, item_2026)
        self.assertAlmostEqual(scale2, 0.0001)
        self.assertAlmostEqual(offset2, -0.1)

    def test_empirical_onset_suppresses_inconsistent_noise(self):
        stages, _, _ = _synthetic_stage_ladder()
        heights, min_wet, wet_count = build_empirical_onset_grid(stages)
        self.assertEqual(len(heights), 5)
        # Permanent channel wet since 2.70m
        self.assertAlmostEqual(float(min_wet[10, 4]), 2.70, places=2)
        self.assertEqual(int(wet_count[10, 4]), 5)
        # Floodplain column 20 becomes wet at 5.60m and stays wet at 6.00m
        self.assertAlmostEqual(float(min_wet[10, 20]), 5.60, places=2)
        # Isolated noise blotch at (32, 34) only wet at 4.50m (not at 5.16/5.60/6.00) must be suppressed
        self.assertTrue(np.isnan(min_wet[32, 34]))

    def test_estimate_expansion_connectivity_bluff_guard_and_cap(self):
        stages, dem, dem_river = _synthetic_stage_ladder()
        heights, min_wet, _ = build_empirical_onset_grid(stages)
        valid = np.ones((40, 40), dtype=bool)
        curr_516 = stages[2][1]  # columns < 18

        # Small delta (< 0.15m) stays aligned with zero estimated pixels
        est_aligned, meta_aligned = estimate_water_change(
            curr_516, valid, 5.16, 5.25, heights, min_wet, dem, dem_river, 0.001
        )
        self.assertEqual(meta_aligned["mode"], "aligned")
        self.assertFalse(est_aligned.any())

        # Rising +0.65m (5.16 -> 5.81): fills confirmed 5.60m strip + partial 5.60..6.00 band
        est_rise, meta_rise = estimate_water_change(
            curr_516, valid, 5.16, 5.81, heights, min_wet, dem, dem_river, 0.001
        )
        self.assertEqual(meta_rise["mode"], "expansion")
        self.assertAlmostEqual(meta_rise["delta_m"], 0.65, places=2)
        self.assertEqual(meta_rise["bracket_low_m"], 5.6)
        self.assertEqual(meta_rise["bracket_high_m"], 6.0)
        self.assertFalse(meta_rise["extrapolated_capped"])
        self.assertGreater(meta_rise["estimated_area_km2"], 0.0)
        # Never overlaps already-observed water, never touches high bluff (cols >= 28)
        self.assertFalse((est_rise & curr_516).any())
        self.assertFalse(est_rise[:, 28:].any())
        # Confirmed 5.60m cols (18..21) are flooded
        self.assertTrue(est_rise[20, 19])

        # Target above atlas max (6.50m > 6.00m) caps honestly
        _, meta_cap = estimate_water_change(
            curr_516, valid, 5.16, 6.50, heights, min_wet, dem, dem_river, 0.001
        )
        self.assertTrue(meta_cap["extrapolated_capped"])

    def test_estimate_recession_when_river_drops(self):
        stages, dem, dem_river = _synthetic_stage_ladder()
        heights, min_wet, _ = build_empirical_onset_grid(stages)
        valid = np.ones((40, 40), dtype=bool)
        curr_560 = stages[3][1]  # cols < 22

        est_rec, meta_rec = estimate_water_change(
            curr_560, valid, 5.60, 4.90, heights, min_wet, dem, dem_river, 0.001
        )
        self.assertEqual(meta_rec["mode"], "recession")
        self.assertTrue(est_rec[:, 18:22].all())
        self.assertFalse(est_rec[:, :10].any())

    def test_backtest_and_png_rendering(self):
        stages, dem, dem_river = _synthetic_stage_ladder()
        val = backtest_atlas(stages, dem, dem_river, 0.001)
        self.assertIsNotNone(val)
        self.assertGreater(val["total_water_iou"], 0.85)
        self.assertGreater(val["expansion_f1"], 0.5)

        mask = np.zeros((32, 32), dtype=bool)
        mask[6:26, 6:26] = True
        with tempfile.TemporaryDirectory() as tmp:
            out_exp = Path(tmp) / "exp.png"
            render_estimated_png(mask, "expansion", out_exp)
            with Image.open(out_exp) as img:
                arr = np.array(img)
            self.assertEqual(arr.shape, (32, 32, 4))
            self.assertGreater(int(arr[15, 15, 3]), 0)
            self.assertEqual(int(arr[0, 0, 3]), 0)


if __name__ == "__main__":
    unittest.main()
