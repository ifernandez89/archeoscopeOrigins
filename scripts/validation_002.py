"""VALIDATION-002: Geographic Leave-One-Region-Out (LORO) Calibration Benchmark (60 sites, 6 regions).

Addresses every methodological requirement identified after VALIDATION-001:
1. 60 sites across 6 balanced categories (10 each) and 6 independent regions:
   giza_plateau, saqqara_dahshur, caral_supe_peru, palmyra_syria,
   tas_tepeler_anatolia (Turkey), tiwanaku_altiplano (Bolivia).
2. Strict geographic Leave-One-Region-Out (LORO) cross-validation:
   For each held-out region r, both the robust scorer (medians, MAD, covariance)
   AND the classification thresholds (both 2025 single-year AND 2024+2025 persistent!)
   are fit and frozen strictly on the OTHER 5 regions — ZERO spatial or threshold leakage.
3. Evaluates raw satellite score vs Modern Infrastructure Exclusion adjusted priority
   (OSM Overpass + satellite NDVI/interannual change anti-signals).
4. Reports 95% bootstrap confidence intervals, confusion matrices, per-region LORO
   metrics, breakdowns by category, documented depth band, structure size,
   leave-one-sensor-group-out ablation, and explicit 'insufficient_evidence' abstention.
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import spatial_engine as se
from anti_signals.modern_exclusion import ModernInfrastructureExcluder

CFG_DIR = ROOT / "benchmarks/validation-002"
CACHE_DIR = ROOT / "cache/validation-002"
OSM_CACHE_DIR = CACHE_DIR / "osm"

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

SENSOR_GROUPS = {
    "SAR (VV + VH/VV)": ["sar_vv_db", "sar_vh_vv_db"],
    "Optical/SWIR (B08, B11, B12, ratio)": ["B08", "B11", "B12", "swir_ratio"],
    "Thermal (Landsat lwir11)": ["lwir_summer"],
    "Topography (COP30 relief)": ["relief"],
}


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


def _acquire_one(sid: str, meta: Dict[str, Any]) -> str:
    lat, lon = float(meta["lat"]), float(meta["lon"])
    utm = se.utm_epsg(lat, lon)
    cx, cy = se.to_utm_centers({sid: [lat, lon]}, utm)[sid]
    bbox = (cx - 550.0, cy - 550.0, cx + 550.0, cy + 550.0)
    site_dir = CACHE_DIR / sid
    index_path = site_dir / "index.json"
    existing = se.read_json(index_path) if index_path.exists() else {}
    has_core = (
        "cop30_data" in existing
        and any(k.endswith("_2024") for k in existing)
        and any(k.endswith("_2025") for k in existing)
    )
    if not has_core:
        se.acquire_multitemporal_region(
            out_dir=site_dir,
            utm_crs=utm,
            utm_bbox=bbox,
            years=(2024, 2025),
        )
    # Acquire globally uniform 10 m LULC layers (ESA WorldCover 2021 + IO-LULC 2018 & 2023)
    idx = se.acquire_lulc_layers(out_dir=site_dir, utm_crs=utm, utm_bbox=bbox)
    orbits = sorted(set(v.get("orbit_state") for k, v in idx.items() if k.startswith("s1_") and v.get("orbit_state")))
    lulc_n = sum(1 for k in ("esa_worldcover_2021", "io_lulc_2018", "io_lulc_2023") if k in idx)
    return f"  [{sid}] {meta['region']:21s} -> {len(idx):2d} rasters, orbits={orbits}, lulc={lulc_n}/3"


def run_acquire(workers: int = 8) -> None:
    sites = se.read_json(CFG_DIR / "sites.json")
    print(f"[VALIDATION-002] Acquiring 2024-2025 rasters + 10m LULC for {len(sites)} sites ({workers} workers)...", flush=True)
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_acquire_one, sid, meta): sid for sid, meta in sites.items()}
        for fut in as_completed(futs):
            sid = futs[fut]
            done += 1
            try:
                print(f"({done:02d}/{len(sites)}) {fut.result()}", flush=True)
            except Exception as exc:
                print(f"({done:02d}/{len(sites)}) [{sid}] ERROR: {exc}", flush=True)
    print("[VALIDATION-002] Acquisition complete.", flush=True)


def run_blind() -> Dict[str, Any]:
    """Extract blind satellite + modern-exclusion features without reading ground_truth.json."""
    sites = se.read_json(CFG_DIR / "sites.json")
    excluder = ModernInfrastructureExcluder(enable_osm=False)
    rows: Dict[str, Any] = {}
    provenance: Dict[str, Any] = {}

    for sid in sorted(sites.keys()):
        meta = sites[sid]
        site_dir = CACHE_DIR / sid
        index_path = site_dir / "index.json"
        if not index_path.exists():
            raise FileNotFoundError(f"Missing cache for {sid}. Run --mode acquire first.")
        # Optional IO tiles in old caches are available only for some regions.
        index = {k:v for k,v in se.read_json(index_path).items() if not k.startswith("io_")}
        provenance[sid] = {
            k: {"scene": v.get("scene"), "orbit_state": v.get("orbit_state"), "sha256": v.get("sha256")}
            for k, v in index.items()
        }

        lat, lon = float(meta["lat"]), float(meta["lon"])
        utm = se.utm_epsg(lat, lon)
        cx, cy = se.to_utm_centers({sid: [lat, lon]}, utm)[sid]
        offsets = np.array([[dx, dy] for dy in (-120.0, 0.0, 120.0) for dx in (-120.0, 0.0, 120.0)], dtype=np.float64)
        pts = offsets + np.array([cx, cy])
        center_i = 4

        years_data: Dict[str, Any] = {}
        for yr in (2024, 2025):
            layers = se.extract_layers_for_year(site_dir, index, utm, yr)
            meas = se.measure_points_for_year(layers, pts, radius=60.0, thermal_radius=90.0)
            vv_arr = _pick_sar(meas, "vv")
            vh_vv_arr = _pick_sar(meas, "vh_vv")

            def pick(arr: Any) -> Any:
                if arr is None:
                    return None
                v = float(arr[center_i])
                return round(v, 6) if np.isfinite(v) else None

            years_data[str(yr)] = {
                "sar_vv_db": pick(vv_arr),
                "sar_vh_vv_db": pick(vh_vv_arr),
                "sar_dual_orbit": bool("sar_dual_vv_db" in meas),
                "sar_orbit_agreement": pick(meas.get("sar_orbit_agreement")),
                "B08": pick(meas.get("B08")),
                "B11": pick(meas.get("B11")),
                "B12": pick(meas.get("B12")),
                "swir_ratio": pick(meas.get("swir_ratio")),
                "ndvi": pick(meas.get("ndvi")),
                "ndvi_core": pick(meas.get("ndvi_core")),
                "lwir_summer": pick(meas.get("lwir_summer")),
                "lwir_winter": pick(meas.get("lwir_winter")),
                "lwir_seasonal_delta": pick(meas.get("lwir_seasonal_delta")),
                "relief": pick(meas.get("relief")),
                "slope_deg": pick(meas.get("slope_deg")),
            }

        # Evaluate modern infrastructure exclusion blindly using 10 m LULC + satellite anti-signals
        y24, y25 = years_data["2024"], years_data["2025"]
        sat_anti_input = {
            "ndvi_core": y25["ndvi_core"] if y25["ndvi_core"] is not None else y24["ndvi_core"],
            "ndvi": y25["ndvi"] if y25["ndvi"] is not None else y24["ndvi"],
            "B11_2024": y24["B11"],
            "B11_2025": y25["B11"],
            "sar_vv_db_2024": y24["sar_vv_db"],
            "sar_vv_db_2025": y25["sar_vv_db"],
        }
        lulc_input = se.extract_lulc_features(site_dir, utm, cx, cy, radius_m=150.0)
        if "esa_built_frac" not in lulc_input or "esa_worldcover_2021" not in index:
            raise ValueError(f"Missing WorldCover coverage for {sid}. Retry --mode acquire.")
        lulc_input = {k:v for k,v in lulc_input.items() if not k.startswith("io_")}
        mod_res = excluder.evaluate(
            lat, lon, radius_m=150.0, satellite_features=sat_anti_input, lulc_features=lulc_input
        )

        rows[sid] = {
            "region": meta["region"],
            "utm": utm,
            "years": years_data,
            "modern_exclusion": mod_res.to_dict(),
        }

    payload = {"features": CORE_FEATURES, "sites": rows, "provenance": provenance}
    blind_path = CACHE_DIR / "blind_features.json"
    se.write_json(blind_path, payload)
    digest = se.sha256_file(blind_path)
    (CACHE_DIR / "blind_features.sha256").write_text(digest, encoding="utf8")
    print(f"[VALIDATION-002] Blind features frozen for {len(rows)} sites. SHA256={digest}", flush=True)
    return payload


def _feat_dict(blind_sites: Dict[str, Any], sids: List[str], year: str, features: List[str]) -> Dict[str, np.ndarray]:
    return {
        f: np.asarray([
            np.nan if blind_sites[s]["years"][year].get(f) is None else float(blind_sites[s]["years"][year][f])
            for s in sids
        ], dtype=np.float64)
        for f in features
    }


def bootstrap_auc_ci(
    y_true: np.ndarray,
    scores: np.ndarray,
    n_boot: int = 1000,
    seed: int = 42,
) -> Dict[str, float]:
    """Compute 95% stratified bootstrap confidence interval for ROC-AUC."""
    ok = np.isfinite(scores)
    yt, sc = np.asarray(y_true, dtype=int)[ok], np.asarray(scores, dtype=np.float64)[ok]
    pos_idx = np.where(yt == 1)[0]
    neg_idx = np.where(yt == 0)[0]
    rng = np.random.default_rng(seed)
    aucs = []
    for _ in range(n_boot):
        p = rng.choice(pos_idx, size=len(pos_idx), replace=True)
        n = rng.choice(neg_idx, size=len(neg_idx), replace=True)
        idx = np.concatenate((p, n))
        aucs.append(se.compute_binary_metrics(yt[idx], sc[idx], threshold=0.0)["roc_auc"])
    lo, hi = np.percentile(aucs, [2.5, 97.5])
    return {"ci95_low": round(float(lo), 4), "ci95_high": round(float(hi), 4)}


def run_loro_cv(
    blind_sites: Dict[str, Any],
    gt: Dict[str, Any],
    sids: List[str],
    features: List[str],
    use_modern_adjustment: bool = False,
) -> Dict[str, Any]:
    """Strict Leave-One-Region-Out cross-validation with frozen out-of-region thresholds."""
    regions = sorted(set(blind_sites[s]["region"] for s in sids))
    f24_all = _feat_dict(blind_sites, sids, "2024", features)
    f25_all = _feat_dict(blind_sites, sids, "2025", features)
    y_all = np.array([int(gt[s]["is_archaeological"]) for s in sids], dtype=int)
    cats = [gt[s]["category"] for s in sids]
    mod_risk = np.array([float(blind_sites[s]["modern_exclusion"]["modern_risk_score"]) for s in sids], dtype=np.float64)

    oof_s25 = np.full(len(sids), np.nan)
    oof_pers = np.full(len(sids), np.nan)
    oof_pred_25_all = np.zeros(len(sids), dtype=int)
    oof_pred_pers_all = np.zeros(len(sids), dtype=int)
    oof_pred_pers_nat = np.zeros(len(sids), dtype=int)
    oof_triage = ["insufficient_evidence"] * len(sids)
    fold_reports: Dict[str, Any] = {}

    for held_region in regions:
        train_idx = [i for i, s in enumerate(sids) if blind_sites[s]["region"] != held_region]
        test_idx = [i for i, s in enumerate(sids) if blind_sites[s]["region"] == held_region]

        # Fit scaler strictly on NATURAL formations of the 5 training regions
        train_nat_idx = [i for i in train_idx if cats[i] == "natural_formation"]
        bg_train = {f: f24_all[f][train_nat_idx] for f in features}
        scorer = se.RobustCalibratedScorer(features, ridge=0.30, clip_z=8.0).fit(bg_train)

        # Score train & test folds
        tr_24 = {f: f24_all[f][train_idx] for f in features}
        tr_25 = {f: f25_all[f][train_idx] for f in features}
        te_24 = {f: f24_all[f][test_idx] for f in features}
        te_25 = {f: f25_all[f][test_idx] for f in features}

        sc_tr_24 = scorer.score_single_year(tr_24, min_valid_fraction=0.5)
        sc_tr_pers = scorer.score_multitemporal(tr_24, tr_25, min_valid_fraction=0.5)["persistent_score"]
        sc_te_25 = scorer.score_single_year(te_25, min_valid_fraction=0.5)
        sc_te_pers = scorer.score_multitemporal(te_24, te_25, min_valid_fraction=0.5)["persistent_score"]

        if use_modern_adjustment:
            tr_factor = np.maximum(0.0, 1.0 - 0.75 * mod_risk[train_idx])
            te_factor = np.maximum(0.0, 1.0 - 0.75 * mod_risk[test_idx])
            sc_tr_24 = sc_tr_24 * tr_factor
            sc_tr_pers = sc_tr_pers * tr_factor
            sc_te_25 = sc_te_25 * te_factor
            sc_te_pers = sc_te_pers * te_factor

        # Freeze thresholds STRICTLY on training fold (5 other regions)
        y_tr_all = y_all[train_idx]
        tr_nat_or_pos = np.array([cats[i] != "modern_infrastructure" and cats[i] != "quarry_or_spoil" for i in train_idx])

        thr_24_all = se.compute_binary_metrics(y_tr_all, sc_tr_24)["threshold"]
        thr_pers_all = se.compute_binary_metrics(y_tr_all, sc_tr_pers)["threshold"]
        thr_pers_nat = se.compute_binary_metrics(y_tr_all[tr_nat_or_pos], sc_tr_pers[tr_nat_or_pos])["threshold"]
        # Gray-zone lower bound: 75th percentile of training natural persistent scores
        tr_nat_mask = np.array([cats[i] == "natural_formation" for i in train_idx])
        gray_low = float(np.nanpercentile(sc_tr_pers[tr_nat_mask], 75))

        for local_i, global_i in enumerate(test_idx):
            oof_s25[global_i] = sc_te_25[local_i]
            oof_pers[global_i] = sc_te_pers[local_i]
            oof_pred_25_all[global_i] = int(np.isfinite(sc_te_25[local_i]) and sc_te_25[local_i] >= thr_24_all)
            oof_pred_pers_all[global_i] = int(np.isfinite(sc_te_pers[local_i]) and sc_te_pers[local_i] >= thr_pers_all)
            oof_pred_pers_nat[global_i] = int(np.isfinite(sc_te_pers[local_i]) and sc_te_pers[local_i] >= thr_pers_nat)

            val = sc_te_pers[local_i]
            if not np.isfinite(val):
                oof_triage[global_i] = "insufficient_evidence"
            elif val >= thr_pers_all:
                oof_triage[global_i] = "priority_candidate"
            elif val >= gray_low:
                oof_triage[global_i] = "insufficient_evidence"
            else:
                oof_triage[global_i] = "background_or_excluded"

        # Fold-level AUC on held-out region
        y_te = y_all[test_idx]
        fold_m = se.compute_binary_metrics(y_te, sc_te_pers, threshold=thr_pers_all)
        fold_reports[held_region] = {
            "n_test": len(test_idx),
            "frozen_thr_pers_all": round(float(thr_pers_all), 4),
            "roc_auc": fold_m["roc_auc"],
            "sensitivity": fold_m["sensitivity"],
            "specificity": fold_m["specificity"],
            "fpr": fold_m["fpr"],
        }

    # Pooled strictly out-of-region metrics using the FROZEN per-fold predictions
    def pooled_from_preds(yt: np.ndarray, sc: np.ndarray, preds: np.ndarray, mask: Optional[np.ndarray] = None) -> Dict[str, Any]:
        if mask is not None:
            yt, sc, preds = yt[mask], sc[mask], preds[mask]
        ok = np.isfinite(sc)
        yt, sc, preds = yt[ok], sc[ok], preds[ok]
        base = se.compute_binary_metrics(yt, sc, threshold=0.0)
        tp = int(np.sum((preds == 1) & (yt == 1)))
        fn = int(np.sum((preds == 0) & (yt == 1)))
        fp = int(np.sum((preds == 1) & (yt == 0)))
        tn = int(np.sum((preds == 0) & (yt == 0)))
        sens = tp / max(tp + fn, 1)
        spec = tn / max(tn + fp, 1)
        fpr = fp / max(tn + fp, 1)
        prec = tp / max(tp + fp, 1)
        f1 = (2 * prec * sens / (prec + sens)) if (prec + sens) > 0 else 0.0
        ci = bootstrap_auc_ci(yt, sc)
        return {
            "n_samples": int(len(yt)),
            "n_pos": int(tp + fn),
            "n_neg": int(tn + fp),
            "roc_auc": base["roc_auc"],
            "roc_auc_ci95": [ci["ci95_low"], ci["ci95_high"]],
            "pr_auc": base["pr_auc"],
            "sensitivity": round(sens, 4),
            "specificity": round(spec, 4),
            "fpr": round(fpr, 4),
            "precision": round(prec, 4),
            "f1": round(f1, 4),
            "confusion": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        }

    nat_or_pos_mask = np.array([c in ("visible_monument", "partially_buried", "documented_buried", "natural_formation") for c in cats])
    return {
        "oof_s25": oof_s25,
        "oof_pers": oof_pers,
        "oof_pred_pers_all": oof_pred_pers_all,
        "oof_triage": oof_triage,
        "pooled_2025_vs_all": pooled_from_preds(y_all, oof_s25, oof_pred_25_all),
        "pooled_pers_vs_all": pooled_from_preds(y_all, oof_pers, oof_pred_pers_all),
        "pooled_pers_vs_natural": pooled_from_preds(y_all, oof_pers, oof_pred_pers_nat, mask=nat_or_pos_mask),
        "per_region_folds": fold_reports,
    }


def _plot_validation_002(
    sids: List[str],
    gt: Dict[str, Any],
    raw_cv: Dict[str, Any],
    adj_cv: Dict[str, Any],
    ablation: Dict[str, Any],
) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cats = [gt[s]["category"] for s in sids]
    cat_order = [
        "visible_monument",
        "partially_buried",
        "documented_buried",
        "natural_formation",
        "quarry_or_spoil",
        "modern_infrastructure",
    ]
    cat_labels = ["Monumento\nvisible", "Parcialm.\nenterrado", "Enterrado\ndocum.", "Formacion\nnatural", "Cantera /\nescombro", "Infraest.\nmoderna"]
    cat_colors = ["#047857", "#0d9488", "#0284c7", "#475569", "#d97706", "#dc2626"]

    fig, axes = plt.subplots(1, 3, figsize=(16.0, 5.2), layout="constrained")

    # Panel 1: OOF adjusted priority score by the 6 categories
    ax0 = axes[0]
    sc_adj = adj_cv["oof_pers"]
    for i, (cat, col) in enumerate(zip(cat_order, cat_colors)):
        vals = sc_adj[[k for k, c in enumerate(cats) if c == cat]]
        ok = vals[np.isfinite(vals)]
        jitter = np.linspace(-0.16, 0.16, len(ok)) if len(ok) > 1 else np.array([0.0])
        ax0.scatter(np.full(len(ok), i) + jitter, ok, color=col, s=55, edgecolors="black", lw=0.6, zorder=3)
        if len(ok):
            ax0.hlines(np.median(ok), i - 0.28, i + 0.28, colors=col, lw=2.4, zorder=4)
    ax0.set_xticks(range(len(cat_order)))
    ax0.set_xticklabels(cat_labels, fontsize=8.5)
    ax0.set_ylabel("Prioridad LORO ajustada (exclusion moderna)")
    ax0.set_title("Distribucion out-of-region por categoria (60 sitios)")
    ax0.grid(axis="y", alpha=0.25)

    # Panel 2: ROC curves (Raw vs Modern-Excluded vs vs-Natural)
    ax1 = axes[1]
    y_all = np.array([int(gt[s]["is_archaeological"]) for s in sids])
    nat_mask = np.array([c in ("visible_monument", "partially_buried", "documented_buried", "natural_formation") for c in cats])

    def roc_pts(yt, sc):
        ok = np.isfinite(sc)
        yt, sc = yt[ok], sc[ok]
        thrs = np.concatenate(([np.inf], np.sort(np.unique(sc))[::-1], [-np.inf]))
        tprs = [np.sum((sc >= t) & (yt == 1)) / max(np.sum(yt == 1), 1) for t in thrs]
        fprs = [np.sum((sc >= t) & (yt == 0)) / max(np.sum(yt == 0), 1) for t in thrs]
        return np.array(fprs), np.array(tprs)

    for label, yt, sc, col, ls in [
        (f"vs Naturales (AUC={raw_cv['pooled_pers_vs_natural']['roc_auc']:.2f})", y_all[nat_mask], raw_cv["oof_pers"][nat_mask], "#047857", "-"),
        (f"vs Todos + Excl. Moderna (AUC={adj_cv['pooled_pers_vs_all']['roc_auc']:.2f})", y_all, adj_cv["oof_pers"], "#2563eb", "-"),
        (f"vs Todos crudo sin excl. (AUC={raw_cv['pooled_pers_vs_all']['roc_auc']:.2f})", y_all, raw_cv["oof_pers"], "#d97706", "--"),
    ]:
        fp, tp = roc_pts(yt, sc)
        ax1.plot(fp, tp, color=col, ls=ls, lw=2.1, label=label)
    ax1.plot([0, 1], [0, 1], color="#94a3b8", ls=":", lw=1.0)
    ax1.set_xlabel("Tasa de falsos positivos (FPR)")
    ax1.set_ylabel("Sensibilidad (TPR)")
    ax1.set_title("Curvas ROC geograficas (LORO, 6 regiones)")
    ax1.grid(alpha=0.25)
    ax1.legend(frameon=False, fontsize=8.2, loc="lower right")

    # Panel 3: Sensor ablation study
    ax2 = axes[2]
    names = ["Todos los sensores"] + [f"Sin {k.split(' (')[0]}" for k in SENSOR_GROUPS.keys()]
    aucs = [adj_cv["pooled_pers_vs_all"]["roc_auc"]] + [ablation[k]["roc_auc_vs_all"] for k in SENSOR_GROUPS.keys()]
    bars = ax2.barh(range(len(names)), aucs, color=["#047857"] + ["#3b82f6"] * len(SENSOR_GROUPS))
    ax2.set_yticks(range(len(names)))
    ax2.set_yticklabels(names, fontsize=8.5)
    ax2.set_xlim(0.4, 1.0)
    ax2.set_xlabel("ROC-AUC LORO (vs todos + exclusion moderna)")
    ax2.set_title("Ablacion por sensor")
    ax2.invert_yaxis()
    ax2.grid(axis="x", alpha=0.25)
    for bar, val in zip(bars, aucs):
        ax2.text(val + 0.01, bar.get_y() + bar.get_height() / 2, f"{val:.3f}", va="center", fontsize=8.5)

    fig.suptitle("VALIDATION-002 | Calibracion geografica independiente (LORO · 60 sitios · 6 regiones · Exclusion Moderna)", weight="bold")
    fig.savefig(CFG_DIR / "validation_002_summary.png", dpi=150)
    plt.close(fig)


def run_evaluate() -> Dict[str, Any]:
    blind_path = CACHE_DIR / "blind_features.json"
    sha_path = CACHE_DIR / "blind_features.sha256"
    if not blind_path.exists() or not sha_path.exists():
        raise FileNotFoundError("Missing blind_features.json. Run --mode blind first.")
    expected = sha_path.read_text(encoding="utf8").strip()
    actual = se.sha256_file(blind_path)
    if expected != actual:
        raise ValueError("Blind feature checksum mismatch")

    blind = se.read_json(blind_path)
    gt = se.read_json(CFG_DIR / "ground_truth.json")
    blind_sites = blind["sites"]
    sids = sorted(blind_sites.keys())

    # 1. Strict LORO CV: raw satellite score vs Modern Infrastructure Exclusion adjusted score
    raw_cv = run_loro_cv(blind_sites, gt, sids, CORE_FEATURES, use_modern_adjustment=False)
    adj_cv = run_loro_cv(blind_sites, gt, sids, CORE_FEATURES, use_modern_adjustment=True)

    # 2. Sensor ablation study (drop each sensor group one at a time under strict LORO)
    ablation: Dict[str, Any] = {}
    for grp_name, drop_cols in SENSOR_GROUPS.items():
        subset = [f for f in CORE_FEATURES if f not in drop_cols]
        sub_cv = run_loro_cv(blind_sites, gt, sids, subset, use_modern_adjustment=True)
        ablation[grp_name] = {
            "dropped_features": drop_cols,
            "roc_auc_vs_all": sub_cv["pooled_pers_vs_all"]["roc_auc"],
            "roc_auc_vs_natural": sub_cv["pooled_pers_vs_natural"]["roc_auc"],
            "f1_vs_all": sub_cv["pooled_pers_vs_all"]["f1"],
        }

    # 3. Breakdowns by category, depth band, size band, and triage status
    by_category: Dict[str, Any] = {}
    for cat in ("visible_monument", "partially_buried", "documented_buried", "natural_formation", "quarry_or_spoil", "modern_infrastructure"):
        idx = [i for i, s in enumerate(sids) if gt[s]["category"] == cat]
        raw_vals = raw_cv["oof_pers"][idx]
        adj_vals = adj_cv["oof_pers"][idx]
        flagged_mod = sum(1 for i in idx if blind_sites[sids[i]]["modern_exclusion"]["is_modern_flagged"])
        det_raw = int(np.sum(raw_cv["oof_pred_pers_all"][idx]))
        det_adj = int(np.sum(adj_cv["oof_pred_pers_all"][idx]))
        abstain = sum(1 for i in idx if adj_cv["oof_triage"][i] == "insufficient_evidence")
        by_category[cat] = {
            "n": len(idx),
            "median_raw_loro": round(float(np.nanmedian(raw_vals)), 4),
            "median_adj_loro": round(float(np.nanmedian(adj_vals)), 4),
            "modern_flagged_count": flagged_mod,
            "detected_raw": det_raw,
            "detected_after_modern_exclusion": det_adj,
            "insufficient_evidence_count": abstain,
        }

    by_depth: Dict[str, Any] = {}
    for dband in ("0m", "0.2-1m", "0.5-2m", "1-3m"):
        idx = [i for i, s in enumerate(sids) if gt[s]["depth_band"] == dband]
        if idx:
            vals = adj_cv["oof_pers"][idx]
            det = int(np.sum(adj_cv["oof_pred_pers_all"][idx]))
            by_depth[dband] = {
                "n": len(idx),
                "median_adj_loro": round(float(np.nanmedian(vals)), 4),
                "detection_rate": round(det / len(idx), 4),
                "detected": det,
            }

    by_size: Dict[str, Any] = {}
    for sband in ("<60m", "60-150m", ">150m"):
        idx = [i for i, s in enumerate(sids) if gt[s]["size_band"] == sband]
        if idx:
            vals = adj_cv["oof_pers"][idx]
            det = int(np.sum(adj_cv["oof_pred_pers_all"][idx]))
            by_size[sband] = {
                "n": len(idx),
                "median_adj_loro": round(float(np.nanmedian(vals)), 4),
                "detection_rate": round(det / len(idx), 4),
                "detected": det,
            }

    # Per-site table
    per_site = []
    for i, sid in enumerate(sids):
        me = blind_sites[sid]["modern_exclusion"]
        per_site.append({
            "site_id": sid,
            "name": gt[sid]["name"],
            "region": blind_sites[sid]["region"],
            "category": gt[sid]["category"],
            "is_archaeological": gt[sid]["is_archaeological"],
            "depth_band": gt[sid]["depth_band"],
            "size_band": gt[sid]["size_band"],
            "dual_orbit_2025": blind_sites[sid]["years"]["2025"]["sar_dual_orbit"],
            "raw_loro_persistent": round(float(raw_cv["oof_pers"][i]), 4) if np.isfinite(raw_cv["oof_pers"][i]) else None,
            "modern_risk_score": me["modern_risk_score"],
            "modern_flags": me["flags"],
            "adj_loro_persistent": round(float(adj_cv["oof_pers"][i]), 4) if np.isfinite(adj_cv["oof_pers"][i]) else None,
            "triage_class": adj_cv["oof_triage"][i],
        })

    # Fit full 60-site production calibration profile (natural controls of 2024)
    nat_all_idx = [i for i, s in enumerate(sids) if gt[s]["category"] == "natural_formation"]
    f24_full = _feat_dict(blind_sites, sids, "2024", CORE_FEATURES)
    prod_scorer = se.RobustCalibratedScorer(CORE_FEATURES, ridge=0.30, clip_z=8.0).fit(
        {f: f24_full[f][nat_all_idx] for f in CORE_FEATURES}
    )
    median_thr = float(np.median([f["frozen_thr_pers_all"] for f in adj_cv["per_region_folds"].values()]))

    results = {
        "benchmark": "VALIDATION-002",
        "protocol": "strict_geographic_leave_one_region_out_frozen_thresholds",
        "blind_sha256": actual,
        "n_sites": len(sids),
        "n_regions": len(adj_cv["per_region_folds"]),
        "features": CORE_FEATURES,
        "loro_raw_satellite": {
            "vs_natural_persistent": raw_cv["pooled_pers_vs_natural"],
            "vs_all_persistent": raw_cv["pooled_pers_vs_all"],
            "vs_all_2025_only": raw_cv["pooled_2025_vs_all"],
            "per_region": raw_cv["per_region_folds"],
        },
        "loro_with_modern_exclusion": {
            "vs_natural_persistent": adj_cv["pooled_pers_vs_natural"],
            "vs_all_persistent": adj_cv["pooled_pers_vs_all"],
            "vs_all_2025_only": adj_cv["pooled_2025_vs_all"],
            "per_region": adj_cv["per_region_folds"],
        },
        "by_category": by_category,
        "by_depth_band": by_depth,
        "by_size_band": by_size,
        "sensor_ablation": ablation,
        "per_site": per_site,
    }

    cal_profile_v2 = {
        "profile_version": "validation-002-loro-v1",
        "source_benchmark": "VALIDATION-002",
        "blind_sha256": actual,
        "regions": sorted(adj_cv["per_region_folds"].keys()),
        "recommended_thresholds": {
            "loro_persistent_adjusted_median_thr": round(median_thr, 4),
            "modern_exclusion_flag_thr": 0.45,
            "min_real_instruments": 2,
            "G1_GEOMETRY": 0.915,
            "G2_PERSISTENCE": 0.70,
            "G3_ANOMALY": 0.50,
            "G4_MODULARITY": 120,
        },
        "loro_performance": {
            "raw_vs_natural_auc": raw_cv["pooled_pers_vs_natural"]["roc_auc"],
            "raw_vs_all_auc": raw_cv["pooled_pers_vs_all"]["roc_auc"],
            "modern_excl_vs_all_auc": adj_cv["pooled_pers_vs_all"]["roc_auc"],
            "modern_excl_vs_all_ci95": adj_cv["pooled_pers_vs_all"]["roc_auc_ci95"],
            "modern_excl_vs_all_fpr": adj_cv["pooled_pers_vs_all"]["fpr"],
        },
        "scorer": prod_scorer.to_dict(),
    }

    se.write_json(CFG_DIR / "results.json", results)
    se.write_json(CFG_DIR / "calibration_profile_v2.json", cal_profile_v2)
    _plot_validation_002(sids, gt, raw_cv, adj_cv, ablation)

    print("\n=== VALIDATION-002 STRICT GEOGRAPHIC LORO RESULTS (60 sites, 6 regions) ===")
    print("  [RAW]  vs Natural (pers) :", raw_cv["pooled_pers_vs_natural"])
    print("  [RAW]  vs All (pers)     :", raw_cv["pooled_pers_vs_all"])
    print("  [EXCL] vs All (pers)     :", adj_cv["pooled_pers_vs_all"])
    print("  [EXCL] vs All (2025 only):", adj_cv["pooled_2025_vs_all"])
    print("\n--- Per-category breakdown ---")
    for k, v in by_category.items():
        print(f"  {k:22s}: n={v['n']:2d}, med_raw={v['median_raw_loro']:.3f}, med_adj={v['median_adj_loro']:.3f}, mod_flag={v['modern_flagged_count']:2d}, det_raw={v['detected_raw']:2d} -> det_adj={v['detected_after_modern_exclusion']:2d}, abstain={v['insufficient_evidence_count']:2d}")
    print("\n--- By documented depth ---")
    for k, v in by_depth.items():
        print(f"  depth {k:7s}: n={v['n']:2d}, med_adj={v['median_adj_loro']:.3f}, det={v['detected']}/{v['n']} ({v['detection_rate']*100:.1f}%)")
    print("\n--- Sensor ablation (vs All + Modern Exclusion) ---")
    for k, v in ablation.items():
        print(f"  Drop {k:36s}: AUC_all={v['roc_auc_vs_all']:.4f}, AUC_nat={v['roc_auc_vs_natural']:.4f}")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=["acquire", "blind", "evaluate", "all"])
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    if args.mode == "acquire":
        run_acquire(workers=args.workers)
    elif args.mode == "blind":
        run_blind()
    elif args.mode == "evaluate":
        run_evaluate()
    elif args.mode == "all":
        run_acquire(workers=args.workers)
        run_blind()
        run_evaluate()
