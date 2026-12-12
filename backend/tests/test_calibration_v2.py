import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT / "backend"
SCRIPTS_DIR = ROOT / "scripts"
for p in (BACKEND_DIR, SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import spatial_engine as se
from etp_generator import ETProfileGenerator
from pipeline.universal_classifier_v2 import (
    ArchaeologicalClassification,
    UniversalClassifierV2,
    UniversalMetrics,
    estimate_msf,
)


class SpatialEngineCalibrationTests(unittest.TestCase):
    def test_sign_agnostic_mahalanobis_detects_both_pit_and_mound_signs(self):
        rng = np.random.default_rng(42)
        bg = {
            "vv": rng.normal(0.0, 1.0, 200),
            "b11": rng.normal(0.0, 1.0, 200),
            "lwir": rng.normal(0.0, 1.0, 200),
        }
        scorer = se.RobustCalibratedScorer(["vv", "b11", "lwir"]).fit(bg)

        # Two symmetric anomalies: one mound-like (+4, -4, +3), one pit-like (-4, +4, -3), plus sign-flipping noise
        y1 = {"vv": np.array([4.0, -4.0, 2.0]), "b11": np.array([-4.0, 4.0, -2.0]), "lwir": np.array([3.0, -3.0, 2.0])}
        y2 = {"vv": np.array([3.8, -3.8, -2.0]), "b11": np.array([-3.9, 3.9, 2.0]), "lwir": np.array([2.9, -2.9, -2.0])}
        res = scorer.score_multitemporal(y1, y2)

        # Both opposite-sign persistent anomalies score high and nearly identically; sign-flipping noise scores 0
        self.assertGreater(res["persistent_score"][0], 2.5)
        self.assertGreater(res["persistent_score"][1], 2.5)
        self.assertAlmostEqual(res["persistent_score"][0], res["persistent_score"][1], delta=0.35)
        self.assertEqual(res["sign_agreement"][2], 0.0)
        self.assertEqual(res["persistent_score"][2], 0.0)

    def test_binary_metrics_perfect_and_random_separation(self):
        m = se.compute_binary_metrics([1, 1, 1, 0, 0, 0], [3.2, 2.8, 2.5, 0.9, 0.6, 0.2])
        self.assertEqual(m["roc_auc"], 1.0)
        self.assertEqual(m["pr_auc"], 1.0)
        self.assertEqual(m["sensitivity"], 1.0)
        self.assertEqual(m["specificity"], 1.0)
        self.assertEqual(m["fpr"], 0.0)


class BackendETPCalibrationTests(unittest.TestCase):
    def setUp(self):
        self.gen = ETProfileGenerator(None)

    def test_normalization_does_not_saturate_normal_physical_readings(self):
        # Raw 298K or 20C thermal, -11.4dB normal desert SAR, and 250m elevation must NOT saturate to 1.0
        self.assertLess(self.gen._normalize_instrument_value("landsat_thermal", 300.0, {"unit": "K"}), 0.2)
        self.assertLess(self.gen._normalize_instrument_value("viirs_thermal", 15.0, {"unit": "C"}), 0.35)
        self.assertLess(self.gen._normalize_instrument_value("modis_lst", 10.0, {"unit": "C"}), 0.55)
        self.assertLess(self.gen._normalize_instrument_value("sentinel_1_sar", -11.4, {"unit": "dB"}), 0.15)
        self.assertLess(self.gen._normalize_instrument_value("srtm_elevation", 250.0, {"unit": "meters"}), 0.25)

    def test_surface_ess_excludes_derived_synthetic_fallbacks(self):
        surface_data = {
            "sentinel_2_ndvi": {"value": 0.10, "confidence": 1.0, "status": "SUCCESS", "is_derived": False},
            "viirs_thermal": {
                "value": 15.0,
                "confidence": 0.5,
                "status": "DEGRADED",
                "reason": "Derived using: fallback estimate",
                "is_derived": True,
                "data_mode": "DERIVED",
            },
            "modis_lst": {
                "value": 10.0,
                "confidence": 0.6,
                "status": "DEGRADED",
                "data_mode": "DERIVED",
            },
        }
        ess = self.gen._calculate_surface_ess(surface_data, quiet=True)
        # Only sentinel_2_ndvi (0.10 * 1.0 = 0.10) should contribute
        self.assertAlmostEqual(ess, 0.10, places=4)


class UniversalClassifierCalibrationTests(unittest.TestCase):
    def test_flat_desert_without_anomaly_does_not_classify_anthropic(self):
        clf = UniversalClassifierV2(calibration_path=Path("nonexistent_profile.json"))
        # High coherence + high temporal persistence, but near-zero real anomaly
        metrics = UniversalMetrics(
            g1_geometry=0.97,
            g2_stratigraphy=1.0,
            g3_anomaly=0.03,
            g4_modularity=0,
            msf=estimate_msf("desert", "sedimentary"),
            surface_ess=0.12,
            real_instruments_count=3,
            derived_instruments_count=2,
        )
        res = clf.classify(metrics)
        self.assertFalse(res["is_anthropic"])
        self.assertEqual(res["veredicto"], ArchaeologicalClassification.UNCERTAIN.value)
        self.assertEqual(res["data_quality"]["note"], "high_coherence_without_anomaly_support")

    def test_insufficient_real_instruments_prevents_anthropic_verdict(self):
        clf = UniversalClassifierV2(calibration_path=Path("nonexistent_profile.json"))
        metrics = UniversalMetrics(
            g1_geometry=0.95,
            g2_stratigraphy=0.85,
            g3_anomaly=0.65,
            g4_modularity=0,
            msf=1.0,
            surface_ess=0.60,
            real_instruments_count=1,
            derived_instruments_count=3,
        )
        res = clf.classify(metrics)
        self.assertFalse(res["is_anthropic"])
        self.assertEqual(res["data_quality"]["note"], "insufficient_real_instruments")

    def test_strong_real_monument_anomaly_classifies_anthropic_stone(self):
        clf = UniversalClassifierV2(calibration_path=Path("nonexistent_profile.json"))
        metrics = UniversalMetrics(
            g1_geometry=0.94,
            g2_stratigraphy=0.82,
            g3_anomaly=0.62,
            g4_modularity=0,
            msf=estimate_msf("desert", "limestone"),
            surface_ess=0.55,
            real_instruments_count=4,
            derived_instruments_count=0,
        )
        res = clf.classify(metrics)
        self.assertTrue(res["is_anthropic"])
        self.assertEqual(res["veredicto"], ArchaeologicalClassification.ANTHROPIC_STONE.value)

    def test_classifier_loads_external_calibration_profile(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cal.json"
            p.write_text(json.dumps({
                "profile_version": "test-cal-v9",
                "recommended_thresholds": {"G3_ANOMALY": 0.42, "min_real_instruments": 3},
            }), encoding="utf8")
            clf = UniversalClassifierV2(calibration_path=p)
            self.assertEqual(clf.calibration_source, "test-cal-v9")
            self.assertAlmostEqual(clf.THRESHOLDS["G3_ANOMALY"], 0.42)
            self.assertEqual(clf.THRESHOLDS["MIN_REAL_INSTRUMENTS"], 3)


if __name__ == "__main__":
    unittest.main()
