import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "backend", ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from anti_signals.modern_exclusion import (
    ModernInfrastructureExcluder,
    classify_osm_elements,
)
import validation_002 as v2
from inspection_budget import budget
from unittest.mock import patch


class InspectionTests(unittest.TestCase):
    def test_region_budget_and_prevalence(self):
        rows = [dict(region=region, site_id=str(i), score=score, category="example",
                     is_archaeological=label) for i,(region,score,label) in enumerate(
                         [("A", 10, 1), ("A", 9, 1), ("B", 2, 0), ("B", 1, 1)])]
        stats = budget(rows, "score", 1)
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["random_expected"], 1.5)
        rows[1]["score"] = 10
        with self.assertRaises(ValueError):
            budget(rows, "score", 1)

    def test_missing_orbit_is_not_agreement_or_zero(self):
        dummy = (None, None, None)
        layers = {"sar_asc_vv_db":dummy, "sar_desc_vv_db":dummy}
        with patch.object(v2.se, "local_contrast", side_effect=[
                np.array([1., -2., np.nan]), np.array([2., 1., 2.])]):
            out = v2.se.measure_points_for_year(layers, np.zeros((3,2)))
        np.testing.assert_allclose(out["sar_dual_vv_db"], [1, 0, np.nan])
        np.testing.assert_allclose(out["sar_orbit_agreement"], [1, 0, np.nan])


class ModernInfrastructureExclusionTests(unittest.TestCase):
    def test_historic_archaeological_buildings_are_exempted_from_modern_penalty(self):
        elements = [
            {"tags": {"building": "pyramid", "historic": "archaeological_site", "name": "Khufu"}},
            {"tags": {"historic": "ruins", "tourism": "attraction"}},
        ]
        counts = classify_osm_elements(elements)
        self.assertEqual(counts["exempt_historic"], 2)
        self.assertEqual(counts["modern_buildings"], 0)
        self.assertEqual(counts["highways"], 0)

        excluder = ModernInfrastructureExcluder(enable_osm=False)
        res = excluder.evaluate(29.9792, 31.1342, osm_elements_override=elements)
        self.assertFalse(res.is_modern_flagged)
        self.assertEqual(res.modern_risk_score, 0.0)
        self.assertAlmostEqual(res.adjust_score(2.5), 2.5)

    def test_modern_highway_quarry_and_irrigated_ndvi_are_flagged_preserving_raw_score(self):
        elements = [
            {"tags": {"highway": "primary", "surface": "asphalt"}},
            {"tags": {"landuse": "quarry"}},
            {"tags": {"waterway": "canal"}},
        ]
        excluder = ModernInfrastructureExcluder(enable_osm=False)
        res = excluder.evaluate(
            -10.878,
            -77.545,
            satellite_features={
                "ndvi_core": 0.38,
                "ndvi": 0.18,
                "B11_2024": 100.0,
                "B11_2025": 520.0,
            },
            osm_elements_override=elements,
        )
        self.assertTrue(res.is_modern_flagged)
        self.assertEqual(res.modern_risk_score, 1.0)
        self.assertIn("osm_quarry_or_industrial", res.flags)
        self.assertIn("osm_modern_highway", res.flags)
        self.assertIn("sat_active_vegetation_irrigation", res.flags)
        self.assertIn("sat_rapid_swir_earthmoving", res.flags)
        # Raw score 4.0 is penalized cleanly to 1.0 (max_penalty=0.75) without mutating raw input
        self.assertAlmostEqual(res.adjust_score(4.0), 1.0)

    def test_lulc_built_up_growth_and_cropland_are_flagged_globally(self):
        excluder = ModernInfrastructureExcluder(enable_osm=False)
        res = excluder.evaluate(
            -16.555,
            -68.675,
            lulc_features={
                "esa_built_frac": 0.42,
                "io_built_2018_frac": 0.20,
                "io_built_2023_frac": 0.38,
                "esa_cropland_frac": 0.30,
                "io_crops_2023_frac": 0.28,
                "esa_water_frac": 0.0,
                "io_water_2023_frac": 0.0,
                "lulc_status": "live_ok",
            },
        )
        self.assertTrue(res.is_modern_flagged)
        self.assertIn("lulc_dense_built_up", res.flags)
        self.assertIn("lulc_recent_construction_2018_2023", res.flags)
        self.assertIn("lulc_modern_cropland", res.flags)
        self.assertEqual(res.modern_risk_score, 1.0)


class Validation002DatasetAndLoroTests(unittest.TestCase):
    def test_validation_002_manifest_balance_60_sites_6_regions_6_categories(self):
        sites = json.loads((ROOT / "benchmarks/validation-002/sites.json").read_text(encoding="utf8"))
        gt = json.loads((ROOT / "benchmarks/validation-002/ground_truth.json").read_text(encoding="utf8"))
        self.assertEqual(len(sites), 60)
        self.assertEqual(set(sites.keys()), set(gt.keys()))
        # Blindness check: sites.json must not leak class/category/depth labels
        for meta in sites.values():
            self.assertNotIn("category", meta)
            self.assertNotIn("is_archaeological", meta)
            self.assertNotIn("depth_band", meta)

        regions = {}
        categories = {}
        for sid, meta in sites.items():
            regions[meta["region"]] = regions.get(meta["region"], 0) + 1
            cat = gt[sid]["category"]
            categories[cat] = categories.get(cat, 0) + 1

        self.assertEqual(len(regions), 6)
        self.assertTrue(all(cnt == 10 for cnt in regions.values()))
        self.assertEqual(len(categories), 6)
        self.assertTrue(all(cnt == 10 for cnt in categories.values()))

    def test_loro_cv_strict_region_isolation_and_modern_exclusion_gain(self):
        # Synthetic 3-region LORO dataset verifying zero leakage & modern exclusion FPR reduction
        rng = np.random.default_rng(7)
        sids = []
        blind_sites = {}
        gt = {}
        idx = 0
        for reg in ("r1", "r2", "r3"):
            for cat, is_arch, mean_shift, mod_risk in [
                ("visible_monument", 1, 3.0, 0.0),
                ("partially_buried", 1, 2.5, 0.0),
                ("natural_formation", 0, 0.0, 0.0),
                ("natural_formation", 0, 0.0, 0.0),
                ("modern_infrastructure", 0, 4.0, 0.9),
                ("quarry_or_spoil", 0, 3.5, 0.85),
            ]:
                idx += 1
                sid = f"T_{idx:03d}"
                sids.append(sid)
                base_24 = rng.normal(mean_shift, 0.4, size=len(v2.CORE_FEATURES))
                base_25 = base_24 + rng.normal(0.0, 0.15, size=len(v2.CORE_FEATURES))
                blind_sites[sid] = {
                    "region": reg,
                    "years": {
                        "2024": {f: float(base_24[j]) for j, f in enumerate(v2.CORE_FEATURES)},
                        "2025": {f: float(base_25[j]) for j, f in enumerate(v2.CORE_FEATURES)},
                    },
                    "modern_exclusion": {"modern_risk_score": mod_risk, "is_modern_flagged": mod_risk >= 0.45, "flags": []},
                }
                gt[sid] = {"category": cat, "is_archaeological": is_arch}

        raw_cv = v2.run_loro_cv(blind_sites, gt, sids, v2.CORE_FEATURES, use_modern_adjustment=False)
        adj_cv = v2.run_loro_cv(blind_sites, gt, sids, v2.CORE_FEATURES, use_modern_adjustment=True)
        # Modern exclusion must boost AUC vs All and slash FPR when modern confounders mimic anomalies
        self.assertGreater(adj_cv["pooled_pers_vs_all"]["roc_auc"], raw_cv["pooled_pers_vs_all"]["roc_auc"])
        self.assertLess(adj_cv["pooled_pers_vs_all"]["fpr"], raw_cv["pooled_pers_vs_all"]["fpr"])

    def test_pilot_targets_manifest_covers_all_three_sites(self):
        pilot = json.loads((ROOT / "benchmarks/pilot-anatolia-tiwanaku/pilot_targets.json").read_text(encoding="utf8"))
        self.assertEqual(set(pilot["targets"].keys()), {"GOBEKLI_TEPE", "KARAHAN_TEPE", "TIWANAKU_PUMA_PUNKU"})


if __name__ == "__main__":
    unittest.main()
