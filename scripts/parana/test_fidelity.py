import ast
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from snapshot_archive import load_archive, preserve_snapshot, refresh_archive

# Exercise the actual ingestion functions without requiring raster libraries.
source = Path(__file__).with_name("update_parana_water.py")
tree = ast.parse(source.read_text(encoding="utf-8"))
functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
             and node.name in ("fetch_ina_data", "lookup_height")]
ns = dict(datetime=datetime, timedelta=timedelta, timezone=timezone, Any=Any,
          ARG_TZ=ZoneInfo("America/Argentina/Buenos_Aires"),
          INA_STATION_URL="station", INA_OBS_URL="obs", INA_STATION_ID=29, INA_SERIES_ID=29)
exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), "exec"), ns)


class HydrometryTests(unittest.TestCase):
    def test_dedup_local_date_missing_delta_and_no_future(self):
        rows = [
            {"valor": 5.71, "timestart": "2025-12-29T03:00:00Z"},
            {"valor": 5.88, "timestart": "2025-12-30T02:00:00Z"},
            {"valor": 5.50, "timestart": "2025-12-26T03:00:00Z"},
            {"valor": 5.20, "timestart": "2025-12-29T03:00:00Z"},
            {"valor": 7.0, "timestart": "2099-01-01T03:00:00Z"},
        ]
        ns["http_json"] = Mock(side_effect=[{}, rows])
        h, days = ns["fetch_ina_data"]()
        self.assertEqual(h["latest"]["date"], "2025-12-29")
        self.assertEqual(days["2025-12-29"], 5.88)
        self.assertIsNone(h["latest"]["delta_24h_m"])
        self.assertEqual(h["latest"]["delta_72h_m"], 0.38)
        self.assertEqual(h["latest"]["trend"], "sin_datos")
        self.assertIsNone(ns["lookup_height"](days, "2025-12-28T12:00:00Z"))
        self.assertEqual(ns["lookup_height"](days, "2025-12-30T02:00:00Z"), 5.88)


class ArchiveTests(unittest.TestCase):
    def test_preserve_reload_trend_and_prune(self):
        with tempfile.TemporaryDirectory() as target, tempfile.TemporaryDirectory() as scratch:
            out, tmp = Path(target), Path(scratch)
            (tmp / "mask.png").write_bytes(b"test")
            archive = load_archive(out)
            for day in range(1, 11):
                meta = {"current": {"item_id": str(day), "datetime": f"2025-12-{day:02}T12:00:00Z",
                                    "river_height_at_capture_m": 5.00},
                        "baseline": {"item_id": "base", "datetime": "2025-07-01T12:00:00Z"},
                        "files": {"flood_png": "data/mask.png"}}
                preserve_snapshot(out, tmp, archive, "sentinel1", meta)
            archive = refresh_archive(out, archive, {"height_m": 5.88}, {"2025-12-10": 5.71})
            self.assertEqual(len(archive["sentinel1"]), 8)
            self.assertEqual(archive["sentinel1"][0]["current"]["delta_vs_latest_m"], 0.17)
            self.assertEqual(len(list((out / "scenes/sentinel1").iterdir())), 8)
            (out / "parana_status.json").write_text(json.dumps({"satellite_history": archive}))
            self.assertEqual(load_archive(out), archive)
            with self.assertRaises(ValueError):
                preserve_snapshot(out, tmp, archive, "sentinel1", {
                    **meta, "files": {"flood_png": "data/missing.png"}})
            self.assertEqual(len(archive["sentinel1"]), 8)


if __name__ == "__main__":
    unittest.main()
