import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from hydro_atlas import (
    _pc_s2_offset,
    backtest_atlas,
    build_continuous_onset_surface,
    build_empirical_onset_grid,
    estimate_water_change,
    render_estimated_png,
    render_onset_surface_png,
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

        # Target above DEM extension ceiling (6.80m > 6.50m) caps honestly
        _, meta_cap = estimate_water_change(
            curr_516, valid, 5.16, 6.80, heights, min_wet, dem, dem_river, 0.001
        )
        self.assertTrue(meta_cap["extrapolated_capped"])

        # Target slightly above empirical max (6.15m > 6.00m) extends smoothly via DEM without touching bluffs
        est_ext, meta_ext = estimate_water_change(
            curr_516, valid, 5.16, 6.15, heights, min_wet, dem, dem_river, 0.001
        )
        self.assertTrue(meta_ext.get("dem_extended_above_atlas"))
        self.assertFalse(est_ext[:, 28:].any())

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
            # Literal Paraná water tone (ochre-brown/teal, NOT pink coral R=244 G=63 B=94)
            self.assertLess(int(arr[15, 15, 0]), 190)

    def test_isolated_moisture_cannot_seed_flooding(self):
        stages = np.array([2.7, 5.0])
        water = np.full((12, 12), np.nan)
        water[:, 0] = 2.7
        moisture = np.full_like(water, np.nan)
        moisture[:, 1] = moisture[:, 10] = 2.7
        onset, canopy = build_continuous_onset_surface(stages, water, moisture, None, None)
        self.assertTrue(canopy[:, 1].all())
        self.assertFalse(canopy[:, 10].any())
        self.assertTrue(np.isnan(onset[:, 10]).all())

    def test_continuous_onset_surface_turbidity_and_canopy_encoding(self):
        stages, dem, dem_river = _synthetic_stage_ladder()
        heights, min_wet, _ = build_empirical_onset_grid(stages)
        # Add under-canopy saturated strip just inland of floodplain (cols 26..27) at 6.00m
        canopy = min_wet.copy()
        canopy[:, 26:28] = 6.00
        onset, canopy_only = build_continuous_onset_surface(heights, min_wet, canopy, dem, dem_river)

        # Permanent river channel starts at h_min (2.70m)
        self.assertAlmostEqual(float(onset[10, 4]), 2.70, places=2)
        # Onset increases monotonically inland across the floodplain
        self.assertLess(float(onset[10, 12]), float(onset[10, 20]))
        self.assertLess(float(onset[10, 20]), float(onset[10, 25]))
        # High bluff (cols >= 28) never floods
        self.assertTrue(np.isnan(onset[:, 28:]).all())
        # Under-canopy strip flagged cleanly
        self.assertTrue(canopy_only[10, 26])
        self.assertFalse(canopy_only[10, 4])

        turb = np.full(onset.shape, 200, dtype=np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            surf_path = Path(tmp) / "onset_surface.png"
            w, h = render_onset_surface_png(onset, turb, canopy_only, 2.70, 6.00, surf_path, max_width=40)
            self.assertEqual((w, h), (40, 40))
            with Image.open(surf_path) as img:
                arr = np.array(img)
            # Channel is encoded R=1, G=200, B=0, A=255
            self.assertEqual(int(arr[10, 4, 0]), 1)
            self.assertEqual(int(arr[10, 4, 1]), 200)
            self.assertEqual(int(arr[10, 4, 2]), 0)
            self.assertEqual(int(arr[10, 4, 3]), 255)
            # Canopy strip has B=200
            self.assertEqual(int(arr[10, 26, 2]), 200)
            # Bluff has A=0
            self.assertEqual(int(arr[10, 35, 3]), 0)


if __name__ == "__main__":
    unittest.main()
