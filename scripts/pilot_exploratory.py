"""Exploratory Multi-Sensor Pilot Scanner: Gobekli Tepe, Karahan Tepe, and Tiwanaku/Puma Punku.

Runs a 600x600m (20m step, 961-cell) calibrated spatial scan around each target and
its matched geological natural control using:
- Dual-orbit Sentinel-1 RTC (ascending + descending in dB + VH/VV depolarization)
- Sentinel-2 L2A (B08, B11, B12, mineral ratio B11/B12, NDVI)
- Landsat-8/9 thermal contrast (May-August, both hemispheres)
- COP30 plane-detrended relief + slope
- Modern Infrastructure Exclusion (WorldCover + satellite NDVI/interannual change)
- Local thresholds from control scores across both years.

Usage:
  bun run benchmark:pilot -- --site GOBEKLI_TEPE --acquire
  bun run benchmark:pilot -- --site all --acquire
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import spatial_engine as se
from anti_signals.modern_exclusion import ModernInfrastructureExcluder

PILOT_DIR = ROOT / "benchmarks/pilot-anatolia-tiwanaku"
CACHE_DIR = ROOT / "cache/pilot-anatolia-tiwanaku"

CORE_FEATURES = [
    "sar_vv_db",
    "sar_vh_vv_db",
    "B08",
    "B11",
    "B12",
    "swir_ratio",
    "lwir_summer",
    "relief",
]


def _pick_sar(measured: Dict[str, np.ndarray], kind: str) -> np.ndarray:
    keys = (
        ("sar_dual_vv_db", "sar_asc_vv_slope_corr_db", "sar_asc_vv_db", "sar_desc_vv_db")
        if kind == "vv"
        else ("sar_dual_vh_vv_db", "sar_asc_vh_vv_db", "sar_desc_vh_vv_db")
    )
    for k in keys:
        if k in measured and np.isfinite(measured[k]).any():
            return measured[k]
    n = len(next(iter(measured.values()))) if measured else 1
    return np.full(n, np.nan, dtype=np.float64)


def make_grid(limit: int = 300, step: int = 20) -> np.ndarray:
    a = np.arange(-limit, limit + 1, step, dtype=np.float64)
    return np.stack(np.meshgrid(a, a), axis=-1).reshape(-1, 2)


def run_pilot_site(site_key: str, cfg: Dict[str, Any], acquire: bool = False) -> Dict[str, Any]:
    target = cfg["targets"][site_key]
    gcfg = cfg["grid_config"]
    utm = target["utm"]
    years = tuple(gcfg["years"])
    offsets = make_grid(gcfg["half_width_m"], gcfg["step_m"])

    # Prepare both target and matched local natural control
    zones = {
        "target": (float(target["lat"]), float(target["lon"])),
        "natural_control": (float(target["natural_control"]["lat"]), float(target["natural_control"]["lon"])),
    }

    per_zone_24: Dict[str, Dict[str, np.ndarray]] = {}
    per_zone_25: Dict[str, Dict[str, np.ndarray]] = {}
    zone_orbits: Dict[str, List[str]] = {}
    provenance = {}

    for zname, (zlat, zlon) in zones.items():
        zdir = CACHE_DIR / site_key / zname
        cx, cy = se.to_utm_centers({zname: [zlat, zlon]}, utm)[zname]
        bbox = (cx - 650.0, cy - 650.0, cx + 650.0, cy + 650.0)
        if acquire or not (zdir / "index.json").exists():
            print(f"[PILOT:{site_key}] Acquiring {zname} ({zlat:.4f}, {zlon:.4f})...", flush=True)
            idx = se.acquire_multitemporal_region(zdir, utm, bbox, years=years)
            idx = se.acquire_lulc_layers(zdir, utm, bbox)
        else:
            idx = se.read_json(zdir / "index.json")

        for key, meta in idx.items():
            if se.sha256_file(zdir / meta["file"]) != meta["sha256"]:
                raise ValueError(f"Checksum mismatch: {site_key}/{zname}/{key}")
        provenance[zname] = {k: {field:v.get(field) for field in ("scene", "sha256")} for k,v in idx.items()}
        zone_orbits[zname] = sorted(set(v.get("orbit_state") for k, v in idx.items() if k.startswith("s1_") and v.get("orbit_state")))
        pts = offsets + np.array([cx, cy])
        l24 = se.extract_layers_for_year(zdir, idx, utm, years[0])
        l25 = se.extract_layers_for_year(zdir, idx, utm, years[1])
        m24 = se.measure_points_for_year(l24, pts, radius=gcfg["disk_radius_m"], thermal_radius=gcfg["thermal_radius_m"])
        m25 = se.measure_points_for_year(l25, pts, radius=gcfg["disk_radius_m"], thermal_radius=gcfg["thermal_radius_m"])
        m24["sar_vv_db"] = _pick_sar(m24, "vv")
        m24["sar_vh_vv_db"] = _pick_sar(m24, "vh_vv")
        m25["sar_vv_db"] = _pick_sar(m25, "vv")
        m25["sar_vh_vv_db"] = _pick_sar(m25, "vh_vv")
        per_zone_24[zname] = m24
        per_zone_25[zname] = m25

    # Calibrate strictly on the local matched natural control (2024) — zero target leakage!
    bg = {f: per_zone_24["natural_control"][f] for f in CORE_FEATURES}
    scorer = se.RobustCalibratedScorer(CORE_FEATURES, ridge=0.30, clip_z=8.0).fit(bg)

    ctrl_sc = scorer.score_multitemporal(per_zone_24["natural_control"], per_zone_25["natural_control"], min_valid_fraction=1)
    tgt_sc = scorer.score_multitemporal(per_zone_24["target"], per_zone_25["target"], min_valid_fraction=1)

    ctrl_p = ctrl_sc["persistent_score"]
    ctrl_ok = ctrl_p[np.isfinite(ctrl_p)]
    if len(ctrl_ok) < 100:
        raise ValueError("Too few complete control cells")
    p95 = float(np.percentile(ctrl_ok, 95))
    p98 = float(np.percentile(ctrl_ok, 98))

    tgt_p = tgt_sc["persistent_score"]
    tgt_ok = np.isfinite(tgt_p)
    if not tgt_ok.any():
        raise ValueError("No complete target cells")
    # Test whether each peak still clears a recalibrated P98 after removing one family.
    stable = {}
    for family, drop in {"sar": CORE_FEATURES[:2], "optical": CORE_FEATURES[2:6],
                         "thermal": ["lwir_summer"], "terrain": ["relief"]}.items():
        reduced = se.RobustCalibratedScorer([k for k in CORE_FEATURES if k not in drop],
                                            ridge=.30, clip_z=8.).fit(bg)
        def reduced_score(zone):
            return reduced.score_multitemporal(per_zone_24[zone], per_zone_25[zone], 1.)["persistent_score"]
        stable[family] = reduced_score("target") >= np.percentile(
            reduced_score("natural_control")[np.isfinite(ctrl_p)], 98)

    # Top-5 local hotspot candidates (separated by >= 80 m) audited with Modern Infrastructure Exclusion (10 m LULC + sat anti-signals)
    excluder = ModernInfrastructureExcluder(enable_osm=False)
    target_dir = CACHE_DIR / site_key / "target"
    cx_t, cy_t = se.to_utm_centers({"t": [target["lat"], target["lon"]]}, utm)["t"]
    order = np.argsort(-np.where(tgt_ok, tgt_p, -1.0))
    hotspots: List[Dict[str, Any]] = []
    chosen_xy: List[np.ndarray] = []

    for idx_cell in order:
        if len(hotspots) >= 5 or not tgt_ok[idx_cell]:
            break
        xy = offsets[idx_cell]
        if any(np.hypot(*(xy - prev)) < 80.0 for prev in chosen_xy):
            continue
        chosen_xy.append(xy)
        lon_h, lat_h = se.transform(utm, se.WGS, [cx_t + xy[0]], [cy_t + xy[1]])
        lat_f, lon_f = float(lat_h[0]), float(lon_h[0])
        sat_anti = {
            "ndvi_core": float(per_zone_25["target"]["ndvi_core"][idx_cell]) if "ndvi_core" in per_zone_25["target"] else None,
            "ndvi": float(per_zone_25["target"]["ndvi"][idx_cell]) if "ndvi" in per_zone_25["target"] else None,
            "B11_2024": float(per_zone_24["target"]["B11"][idx_cell]),
            "B11_2025": float(per_zone_25["target"]["B11"][idx_cell]),
            "sar_vv_db_2024": float(per_zone_24["target"]["sar_vv_db"][idx_cell]),
            "sar_vv_db_2025": float(per_zone_25["target"]["sar_vv_db"][idx_cell]),
        }
        lulc_anti = se.extract_lulc_features(target_dir, utm, cx_t + xy[0], cy_t + xy[1], radius_m=120.0)
        mod = excluder.evaluate(lat_f, lon_f, radius_m=120.0, satellite_features=sat_anti, lulc_features=lulc_anti)
        raw_val = float(tgt_p[idx_cell])
        hotspots.append({
            "rank": len(hotspots) + 1,
            "offset_east_m": float(xy[0]),
            "offset_north_m": float(xy[1]),
            "lat": round(lat_f, 6),
            "lon": round(lon_f, 6),
            "raw_persistent_score": round(raw_val, 4),
            "exceeds_ctrl_p98": bool(raw_val >= p98),
            "modern_risk_score": mod.modern_risk_score,
            "modern_flags": mod.flags,
            "contrast_b11_change_dn": round(abs(sat_anti["B11_2025"]-sat_anti["B11_2024"]), 2),
            "landcover": lulc_anti,
            "passes_p98_without": {k:bool(v[idx_cell]) for k,v in stable.items()},
            "adjusted_priority_score": mod.adjust_score(raw_val),
        })

    out = {
        "site_key": site_key,
        "name": target["name"],
        "orbits": zone_orbits,
        "valid_control_cells": len(ctrl_ok),
        "provenance": provenance,
        "natural_control_thresholds": {"p95": round(p95, 4), "p98": round(p98, 4)},
        "target_stats": {
            "valid_cells": int(np.sum(tgt_ok)),
            "median_score": round(float(np.nanmedian(tgt_p)), 4),
            "max_score": round(float(np.nanmax(tgt_p)), 4),
            "pct_above_ctrl_p95": round(100.0 * float(np.sum(tgt_p >= p95)) / max(int(np.sum(tgt_ok)), 1), 2),
            "pct_above_ctrl_p98": round(100.0 * float(np.sum(tgt_p >= p98)) / max(int(np.sum(tgt_ok)), 1), 2),
        },
        "top_hotspots_audited": hotspots,
    }
    se.write_json(PILOT_DIR / f"result_{site_key.lower()}.json", out)
    np.savetxt(PILOT_DIR / f"grid_{site_key.lower()}.csv",
               np.column_stack([offsets, tgt_p, ctrl_p]), delimiter=",", fmt="%.8g",
               header="east_m,north_m,target,control", comments="")
    print(f"[PILOT:{site_key}] Done -> max={out['target_stats']['max_score']}, >=P98={out['target_stats']['pct_above_ctrl_p98']}%", flush=True)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", default="all", choices=["all", "GOBEKLI_TEPE", "KARAHAN_TEPE", "TIWANAKU_PUMA_PUNKU"])
    parser.add_argument("--acquire", action="store_true")
    args = parser.parse_args()
    cfg = se.read_json(PILOT_DIR / "pilot_targets.json")
    keys = list(cfg["targets"].keys()) if args.site == "all" else [args.site]
    for k in keys:
        run_pilot_site(k, cfg, acquire=args.acquire)
