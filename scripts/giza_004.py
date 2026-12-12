"""GIZA-004: Calibrated Spatial Engine v2 over Giza Plateau (4 zones + Sectors A/B/C audit).

Upgrades over GIZA-003:
- Sentinel-1 RTC in dB (ascending + descending where available) + VH/VV depolarization
- Topographic slope / radar look-facing detrending for single-orbit SAR (Track 58 over Giza)
- Sentinel-2 B12 + mineralogical SWIR ratio (B11/B12) + NDVI
- Landsat-8/9 seasonal thermal contrast (summer vs winter lwir11 in Kelvin)
- Sign-agnostic, MAD-standardized Mahalanobis persistent anomaly score (no post-hoc sign bias)
- Explicit audit of GIZA-003 Sectors A, B, C, the 5 geometric predictions, and the real Great Sphinx.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from scipy.spatial import cKDTree

import spatial_engine as se

ROOT = Path(__file__).resolve().parents[1]
GIZA1_CFG = ROOT / "benchmarks/giza-001"
GIZA2_CFG = ROOT / "benchmarks/giza-002"
OUT_BENCH = ROOT / "benchmarks/giza-004"
OUT_CACHE = ROOT / "cache/giza-004"
UTM = "EPSG:32636"
TARGET = "GIZA_003"

# Pinned cloud-free scenes matching GIZA-001..003 plus winter/summer Landsat for thermal inertia
PINNED_SCENES = {
    "s1_ascending_2024": "S1A_IW_GRDH_1SDV_20240618T155706_20240618T155731_054380_069DB6_rtc",
    "s1_ascending_2025": "S1A_IW_GRDH_1SDV_20250625T155657_20250625T155722_059805_076D72_rtc",
    "s2_2024": "S2B_MSIL2A_20240621T082559_R021_T36RUU_20240621T124529",
    "s2_2025": "S2B_MSIL2A_20250626T082559_R021_T36RUU_20250626T112545",
    "ls_winter_2024": "LC09_L2SP_177039_20240206_02_T1",
    "ls_summer_2024": "LC09_L2SP_176039_20240724_02_T1",
    "ls_winter_2025": "LC09_L2SP_176039_20250217_02_T1",
    "ls_summer_2025": "LC09_L2SP_176039_20250625_02_T1",
}

CORE_FEATURES = [
    "sar_asc_vv_slope_corr_db",
    "sar_asc_vh_vv_db",
    "B08",
    "B11",
    "B12",
    "swir_ratio",
    "lwir_summer",
    "lwir_seasonal_delta",
]

SECTORS = {
    "Sector_A_SW": (-260.0, -140.0),
    "Sector_B_North": (0.0, 200.0),
    "Sector_C_SE": (180.0, -100.0),
    "Target_Center": (0.0, 0.0),
}


def make_grid(limit: int = 300, step: int = 20) -> np.ndarray:
    a = np.arange(-limit, limit + 1, step, dtype=np.float64)
    return np.stack(np.meshgrid(a, a), axis=-1).reshape(-1, 2)


def _nullable(x: Any) -> Any:
    if x is None:
        return None
    val = float(x)
    return round(val, 6) if np.isfinite(val) else None


def run_acquire() -> Dict[str, Any]:
    sites = se.read_json(GIZA1_CFG / "sites.json")
    centers = se.to_utm_centers(sites, UTM)
    xs, ys = zip(*centers.values())
    utm_bbox = (min(xs) - 650.0, min(ys) - 650.0, max(xs) + 650.0, max(ys) + 650.0)
    print("[GIZA-004] Acquiring multi-sensor 2024-2025 layers over Giza...", flush=True)
    index = se.acquire_multitemporal_region(
        out_dir=OUT_CACHE,
        utm_crs=UTM,
        utm_bbox=utm_bbox,
        years=(2024, 2025),
        pinned_scenes=PINNED_SCENES,
    )
    print(f"[GIZA-004] Acquired/verified {len(index)} GeoTIFF assets.", flush=True)
    return index


def plot_giza004(
    target_24: Dict[str, np.ndarray],
    target_25: Dict[str, np.ndarray],
    target_scores: Dict[str, np.ndarray],
    sphinx_scores: Dict[str, np.ndarray],
    pred_xy: np.ndarray,
    thr_p95: float,
    thr_p98: float,
) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    offsets = make_grid(300, 20)
    fig, axes = plt.subplots(2, 3, figsize=(14.5, 9.2), layout="constrained")

    panels = [
        ("SAR VV pendiente-corregida (dB)", 0.5 * (target_24["sar_asc_vv_slope_corr_db"] + target_25["sar_asc_vv_slope_corr_db"]), "RdBu_r", True),
        ("SAR despolarizacion VH/VV (dB)", 0.5 * (target_24["sar_asc_vh_vv_db"] + target_25["sar_asc_vh_vv_db"]), "RdBu_r", True),
        ("Ratio mineral SWIR B11/B12", 0.5 * (target_24["swir_ratio"] + target_25["swir_ratio"]), "RdBu_r", True),
        ("Contraste termico estacional (K)", 0.5 * (target_24["lwir_seasonal_delta"] + target_25["lwir_seasonal_delta"]), "RdBu_r", True),
        ("Score calibrado · Candidato (GIZA_003)", target_scores["persistent_score"], "viridis", False),
        ("Score calibrado · Gran Esfinge (GIZA_004)", sphinx_scores["persistent_score"], "viridis", False),
    ]

    for idx_ax, (ax, (title, arr, cmap, sym)) in enumerate(zip(axes.flat, panels)):
        grid_img = arr.reshape(31, 31)
        if sym:
            vlim = float(np.nanpercentile(np.abs(arr), 98)) or 1.0
            im = ax.imshow(grid_img, origin="lower", extent=(-310, 310, -310, 310),
                           cmap=cmap, vmin=-vlim, vmax=vlim, interpolation="nearest")
        else:
            vmax = float(np.nanpercentile(arr, 99.5)) or 3.0
            im = ax.imshow(grid_img, origin="lower", extent=(-310, 310, -310, 310),
                           cmap=cmap, vmin=0.0, vmax=max(vmax, thr_p98 * 1.1), interpolation="nearest")
        fig.colorbar(im, ax=ax, shrink=0.75)

        if idx_ax < 5:
            ax.scatter(*pred_xy.T, s=42, facecolors="none", edgecolors="black", linewidths=1.1, label="Predicciones GEO")
            for sname, (sx, sy) in SECTORS.items():
                if sname != "Target_Center":
                    short = sname.split("_")[1]
                    ax.scatter([sx], [sy], marker="s", s=55, facecolors="none", edgecolors="#ffdd00", linewidths=1.5)
                    ax.text(sx + 10, sy + 10, short, color="#111111", fontsize=8, weight="bold",
                            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.75))
        if idx_ax == 4:
            high = offsets[arr >= thr_p98]
            if len(high):
                ax.scatter(*high.T, marker="+", s=26, color="#ff4444", linewidths=1.2)
        if idx_ax == 5:
            ax.scatter([0], [0], marker="*", s=160, color="#ffdd00", edgecolors="black", linewidths=0.9)
            high = offsets[arr >= thr_p98]
            if len(high):
                ax.scatter(*high.T, marker="+", s=26, color="#ff4444", linewidths=1.2)

        ax.set_title(title, fontsize=10, weight="bold")
        ax.set(xlim=(-300, 300), ylim=(-300, 300), xlabel="Este (m)", ylabel="Norte (m)")

    fig.suptitle(
        f"GIZA-004 | Motor Calibrado v2 (sin sesgo de signo · B12 · lwir11 estacional · SAR dB/pendiente) · P95={thr_p95:.2f}, P98={thr_p98:.2f}",
        weight="bold",
        fontsize=11,
    )
    OUT_BENCH.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_BENCH / "mapa_giza004.png", dpi=150)
    plt.close(fig)


def run_analysis(acquire_first: bool = False) -> Dict[str, Any]:
    if acquire_first or not (OUT_CACHE / "index.json").exists():
        index = run_acquire()
    else:
        index = se.read_json(OUT_CACHE / "index.json")

    sites = se.read_json(GIZA1_CFG / "sites.json")
    labels = se.read_json(GIZA1_CFG / "ground_truth.json")
    centers = se.to_utm_centers(sites, UTM)
    site_names = list(centers.keys())

    # Check orbit coverage explicitly
    orbits_24 = sorted(set(
        v.get("orbit_state") for k, v in index.items() if k.startswith("s1_") and k.endswith("_2024") and v.get("orbit_state")
    ))
    orbits_25 = sorted(set(
        v.get("orbit_state") for k, v in index.items() if k.startswith("s1_") and k.endswith("_2025") and v.get("orbit_state")
    ))

    layers_24 = se.extract_layers_for_year(OUT_CACHE, index, UTM, 2024)
    layers_25 = se.extract_layers_for_year(OUT_CACHE, index, UTM, 2025)

    offsets = make_grid(300, 20)
    n_grid = len(offsets)
    all_points = np.vstack([offsets + np.array(centers[s]) for s in site_names])

    print(f"[GIZA-004] Measuring {len(all_points)} grid points for 2024 & 2025...", flush=True)
    meas_24_all = se.measure_points_for_year(layers_24, all_points, radius=60.0, thermal_radius=90.0)
    meas_25_all = se.measure_points_for_year(layers_25, all_points, radius=60.0, thermal_radius=90.0)

    # Split back per site
    per_site_24: Dict[str, Dict[str, np.ndarray]] = {}
    per_site_25: Dict[str, Dict[str, np.ndarray]] = {}
    for idx_s, s in enumerate(site_names):
        sl = slice(idx_s * n_grid, (idx_s + 1) * n_grid)
        per_site_24[s] = {k: v[sl] for k, v in meas_24_all.items()}
        per_site_25[s] = {k: v[sl] for k, v in meas_25_all.items()}

    # Fit RobustCalibratedScorer strictly on 2024 reference zones (excluding target GIZA_003!)
    ref_sites = [s for s in site_names if s != TARGET]
    ref_24_concat = {
        feat: np.concatenate([per_site_24[s][feat] for s in ref_sites])
        for feat in CORE_FEATURES
    }
    scorer = se.RobustCalibratedScorer(CORE_FEATURES, ridge=0.25, clip_z=8.0).fit(ref_24_concat)

    scores_by_site = {
        s: scorer.score_multitemporal(per_site_24[s], per_site_25[s])
        for s in site_names
    }

    # Background magnitude thresholds from the 3 reference zones (non-circular)
    ref_scores = np.concatenate([scores_by_site[s]["persistent_score"] for s in ref_sites])
    ref_scores_ok = ref_scores[np.isfinite(ref_scores)]
    thr_p95 = float(np.percentile(ref_scores_ok, 95))
    thr_p98 = float(np.percentile(ref_scores_ok, 98))

    # Load Biondi geometric predictions
    geo_models = se.read_json(GIZA2_CFG / "geometry.json")["models"]
    pred_lats = [v["lat"] for v in geo_models.values()]
    pred_lons = [v["lon"] for v in geo_models.values()]
    px, py = se.transform(se.WGS, UTM, pred_lons, pred_lats)
    pred_xy = np.column_stack((px, py)) - np.array(centers[TARGET])

    # Site summary
    site_summaries: Dict[str, Any] = {}
    center_idx = int(np.argmin(np.hypot(offsets[:, 0], offsets[:, 1])))
    for s in site_names:
        ps = scores_by_site[s]["persistent_score"]
        sa = scores_by_site[s]["sign_agreement"]
        ok = np.isfinite(ps)
        best_i = int(np.nanargmax(ps))
        within_60 = np.hypot(offsets[:, 0], offsets[:, 1]) <= 60.0
        site_summaries[s] = {
            "label": labels.get(s, s),
            "valid_cells": int(np.sum(ok)),
            "center_score": _nullable(ps[center_idx]),
            "center_sign_agreement": _nullable(sa[center_idx]),
            "center_60m_max_score": _nullable(np.nanmax(ps[within_60])),
            "median_score": _nullable(np.nanmedian(ps)),
            "p95_score": _nullable(np.nanpercentile(ps[ok], 95)),
            "max_score": _nullable(ps[best_i]),
            "max_xy_m": offsets[best_i].tolist(),
            "cells_above_ref_p95": int(np.sum(ps >= thr_p95)),
            "pct_above_ref_p95": round(100.0 * float(np.sum(ps >= thr_p95)) / max(int(np.sum(ok)), 1), 2),
            "cells_above_ref_p98": int(np.sum(ps >= thr_p98)),
            "pct_above_ref_p98": round(100.0 * float(np.sum(ps >= thr_p98)) / max(int(np.sum(ok)), 1), 2),
        }

    # Audit Sectors A, B, C, and Target Center in GIZA_003
    tree_off = cKDTree(offsets)
    sector_audit: Dict[str, Any] = {}
    t24, t25, tsc = per_site_24[TARGET], per_site_25[TARGET], scores_by_site[TARGET]
    for sname, (sx, sy) in SECTORS.items():
        _, idx_pt = tree_off.query([sx, sy])
        idx_pt = int(idx_pt)
        vv_raw_avg = 0.5 * (t24["sar_asc_vv_db"][idx_pt] + t25["sar_asc_vv_db"][idx_pt])
        vv_corr_avg = 0.5 * (t24["sar_asc_vv_slope_corr_db"][idx_pt] + t25["sar_asc_vv_slope_corr_db"][idx_pt])
        sector_audit[sname] = {
            "xy_m": offsets[idx_pt].tolist(),
            "persistent_score": _nullable(tsc["persistent_score"][idx_pt]),
            "exceeds_ref_p95": bool(np.isfinite(tsc["persistent_score"][idx_pt]) and tsc["persistent_score"][idx_pt] >= thr_p95),
            "exceeds_ref_p98": bool(np.isfinite(tsc["persistent_score"][idx_pt]) and tsc["persistent_score"][idx_pt] >= thr_p98),
            "sign_agreement": _nullable(tsc["sign_agreement"][idx_pt]),
            "relief_m": _nullable(t25["relief"][idx_pt]),
            "slope_deg": _nullable(t25["slope_deg"][idx_pt]),
            "look_facing": _nullable(t25["look_facing"][idx_pt]),
            "sar_vv_raw_db_avg": _nullable(vv_raw_avg),
            "sar_vv_slope_corr_db_avg": _nullable(vv_corr_avg),
            "sar_vh_vv_db_avg": _nullable(0.5 * (t24["sar_asc_vh_vv_db"][idx_pt] + t25["sar_asc_vh_vv_db"][idx_pt])),
            "B11_avg": _nullable(0.5 * (t24["B11"][idx_pt] + t25["B11"][idx_pt])),
            "B12_avg": _nullable(0.5 * (t24["B12"][idx_pt] + t25["B12"][idx_pt])),
            "swir_ratio_avg": _nullable(0.5 * (t24["swir_ratio"][idx_pt] + t25["swir_ratio"][idx_pt])),
            "lwir_summer_K_avg": _nullable(0.5 * (t24["lwir_summer"][idx_pt] + t25["lwir_summer"][idx_pt])),
            "lwir_winter_K_avg": _nullable(0.5 * (t24["lwir_winter"][idx_pt] + t25["lwir_winter"][idx_pt])),
            "lwir_seasonal_delta_K_avg": _nullable(0.5 * (t24["lwir_seasonal_delta"][idx_pt] + t25["lwir_seasonal_delta"][idx_pt])),
        }

    # Exact evaluation on the 5 geometric predictions at R=60m
    pred_utm = pred_xy + np.array(centers[TARGET])
    p24 = se.measure_points_for_year(layers_24, pred_utm, radius=60.0, thermal_radius=90.0)
    p25 = se.measure_points_for_year(layers_25, pred_utm, radius=60.0, thermal_radius=90.0)
    psc = scorer.score_multitemporal(p24, p25)
    geo_audit: Dict[str, Any] = {}
    for i, label in enumerate(geo_models.keys()):
        geo_audit[label] = {
            "xy_m": [round(float(pred_xy[i, 0]), 2), round(float(pred_xy[i, 1]), 2)],
            "persistent_score": _nullable(psc["persistent_score"][i]),
            "sign_agreement": _nullable(psc["sign_agreement"][i]),
            "exceeds_ref_p95": bool(np.isfinite(psc["persistent_score"][i]) and psc["persistent_score"][i] >= thr_p95),
            "exceeds_ref_p98": bool(np.isfinite(psc["persistent_score"][i]) and psc["persistent_score"][i] >= thr_p98),
            "relief_m": _nullable(p25["relief"][i]),
            "swir_ratio_avg": _nullable(0.5 * (p24["swir_ratio"][i] + p25["swir_ratio"][i])),
            "lwir_seasonal_delta_K_avg": _nullable(0.5 * (p24["lwir_seasonal_delta"][i] + p25["lwir_seasonal_delta"][i])),
        }

    # Slope-SAR correlation diagnostic across GIZA_003
    ok_sl = np.isfinite(t25["sar_asc_vv_db"]) & np.isfinite(t25["look_facing"])
    vv_look_corr = float(np.corrcoef(t25["sar_asc_vv_db"][ok_sl], t25["look_facing"][ok_sl])[0, 1]) if np.sum(ok_sl) > 10 else 0.0

    summary = {
        "benchmark": "GIZA-004",
        "method": "sign_agnostic_mahalanobis_mad_multitemporal",
        "orbit_coverage": {"2024": orbits_24, "2025": orbits_25},
        "features": CORE_FEATURES,
        "thresholds_from_references": {"ref_p95": round(thr_p95, 4), "ref_p98": round(thr_p98, 4)},
        "diagnostics": {
            "giza003_vv_vs_look_facing_r": round(vv_look_corr, 4),
            "note_single_orbit": "Sentinel-1 RTC over Giza (2024-2025) only acquires ascending track 58; slope/look-facing regression applied to suppress escarpment incidence-angle artifacts.",
        },
        "sites": site_summaries,
        "sectors": sector_audit,
        "geometric_predictions": geo_audit,
        "scorer": scorer.to_dict(),
    }

    OUT_BENCH.mkdir(parents=True, exist_ok=True)
    se.write_json(OUT_BENCH / "manifest.json", {
        k: {fk: v[fk] for fk in ("scene", "collection", "datetime", "orbit_state", "relative_orbit", "cloud_cover", "sha256") if fk in v}
        for k, v in index.items()
    })
    se.write_json(OUT_BENCH / "summary.json", summary)
    se.write_json(OUT_BENCH / "sectors.json", sector_audit)
    plot_giza004(t24, t25, tsc, scores_by_site["GIZA_004"], pred_xy, thr_p95, thr_p98)

    print("\n=== GIZA-004 RESULTS ===")
    print(f"Reference thresholds: P95={thr_p95:.3f}, P98={thr_p98:.3f}")
    print(f"GIZA_003 SAR VV vs terrain look-facing r = {vv_look_corr:.3f}")
    for s, info in site_summaries.items():
        print(f"  {s} ({info['label']}): center={info['center_score']}, center60m_max={info['center_60m_max_score']}, max={info['max_score']} @ {info['max_xy_m']}, >=P98={info['pct_above_ref_p98']}%")
    print("\n--- Sectors in GIZA_003 ---")
    for sname, sdata in sector_audit.items():
        print(f"  {sname:15s}: score={sdata['persistent_score']} (P95={sdata['exceeds_ref_p95']}, P98={sdata['exceeds_ref_p98']}), relief={sdata['relief_m']}m, slope={sdata['slope_deg']}deg, VVraw={sdata['sar_vv_raw_db_avg']}dB -> VVcorr={sdata['sar_vv_slope_corr_db_avg']}dB, B11/B12={sdata['swir_ratio_avg']}, dT_seas={sdata['lwir_seasonal_delta_K_avg']}K")
    print("\n--- 5 Geometric Predictions ---")
    for gname, gdata in geo_audit.items():
        print(f"  {gname:14s}: score={gdata['persistent_score']} (P95={gdata['exceeds_ref_p95']}, P98={gdata['exceeds_ref_p98']}), sign_agr={gdata['sign_agreement']}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--acquire", action="store_true", help="Force re-acquisition/verification from Planetary Computer")
    args = parser.parse_args()
    run_analysis(acquire_first=args.acquire)
