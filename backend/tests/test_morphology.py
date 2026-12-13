import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
from morphology_engine import describe
from validation_003 import pct, expected_hits, regional_scores, sensitivity


class MorphologyTests(unittest.TestCase):
    def test_slope_is_not_an_object(self):
        y,x = np.indices((30,30))
        self.assertLess(describe(100.+y*2+x)["score"],1e-6)

    def test_missing_data(self):
        z = np.ones((30,30))
        z[:8] = np.nan
        self.assertIsNone(describe(z))
        with self.assertRaises(ValueError):
            describe(z[:20])

    def test_square_symmetry_and_shape(self):
        z = np.zeros((30,30))
        z[8:22,8:22] = 1.
        r = describe(z)
        self.assertGreater(r["symmetry"],.95)
        self.assertGreater(r["orthogonality"],.4)
        self.assertGreater(r["rectangularity"],.8)
        self.assertAlmostEqual(r["score"],describe(10*z+70)["score"],places=5)

    def test_periodicity(self):
        _,x = np.indices((30,30))
        self.assertGreater(describe(np.cos(2*np.pi*x/7))["repetition"],.8)

    def test_fractional_credit(self):
        z = np.array([1.,1.,1.,0.])
        y = np.array([1,0,1,0])
        self.assertAlmostEqual(expected_hits(z,y,2),4/3)
        self.assertEqual(expected_hits(np.zeros(4),y,2),1)
        np.testing.assert_allclose(pct([0,0,1,np.nan]),[1/3,1/3,5/6,np.nan])

    def test_missing_shape_preserves_rank(self):
        fields = dict(B08=1,B11=2,B12=3,swir_ratio=1,relief=1,sar_vv_db=2,sar_vh_vv_db=1)
        rows = [{"years":{"2024":fields,"2025":fields}}]*2
        scores = regional_scores(rows,["a","b"],{"a":{"2024":None},"b":{"2024":{"score":.4}}},
                                 {"a":.1,"b":.2})
        self.assertEqual(scores["M5"][0],.25)

    def test_region_resampling_preserves_pairs(self):
        same = {"regions":{"one":{"hits":[0,1]},"two":{"hits":[1,2]}}}
        self.assertEqual(sensitivity({"M5":same,"M1":same},"M1")["paired_region_interval"],[0,0])
