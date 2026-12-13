import sys
from pathlib import Path
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
from discovery_freeze import grid, select
from discovery_evaluate import decision, matches
from retrospective import pair


class DiscoveryTests(unittest.TestCase):
    def test_spacing_and_grid(self):
        xy = grid("clare")
        self.assertEqual(xy.shape,(10000,2))
        self.assertEqual(select(xy,range(len(xy)),3,250),[0,5,10])

    def test_no_double_credit(self):
        pts = np.array([[0,0],[90,0]])
        self.assertEqual(len(matches(pts, np.array([[30,0]]),100)),1)
        self.assertEqual(len(matches(pts, np.array([[30,0],[-100,0]]),100)),2)

    def test_gate(self):
        r = {n:dict(coverage=.8,references=10,methods=dict(
            fusion=dict(hits=5),terrain=dict(hits=4),random=dict(hits=0)))
             for n in range(3)}
        self.assertEqual(decision(r)["status"],"pending_external_review")
        r[0]["methods"]["fusion"]["hits"]=4
        self.assertEqual(decision(r)["status"],"stop")
        r[1]["coverage"]=.69
        self.assertEqual(decision(r)["status"],"incomplete")

    def test_month_boundary(self):
        event=dict(months=[8,9],start_month="2019-09",selection_years=[],id="A")
        rows=[dict(scene=f"S2A_MSIL2A_2019{m:02d}01T081010",year=2019,delta_dn=1.,
                   absolute_percentile=50) for m in (8,9)]
        self.assertEqual([r["period"] for r in pair(event,rows)],["prior","since_start"])
