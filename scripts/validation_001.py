"""VALIDATION-001: Blind Multi-Site Out-of-Time Archaeological Calibration Benchmark.

Protocol:
1. --mode acquire : Reads ONLY sites.json (no labels), downloads 2024 & 2025 native COG
   mini-stacks (COP30, S1 RTC asc+desc when available, S2 B04/B08/B11/B12/SCL,
   Landsat summer+winter lwir11) with SHA-256 provenance.
2. --mode blind   : Computes multi-sensor local contrasts (R=60m, thermal R=90m) strictly
   without reading ground_truth.json; freezes blind_features.json + SHA-256 checksum.
3. --mode evaluate: Verifies SHA-256, loads ground_truth.json, calibrates scorer & threshold
   strictly on 2024, evaluates blindly on held-out 2025 (and multi-temporal 2024+2025),
   compares legacy GIZA-003 fixed-sign rule vs calibrated sign-agnostic Mahalanobis scorer,
   and exports calibration_profile.json + roc_and_distributions.png + results.json.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

import spatial_engine as se

ROOT = Path(__file__).resolve().parents[1]
CFG_DIR = ROOT / "benchmarks/validation-001"
CACHE_DIR = ROOT / "cache/validation-001"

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


def _pick_sar_feature(measured: Dict[str, np.ndarray], kind: str) -> np.ndarray:
    """Use dual-orbit SAR when both asc & desc exist, otherwise slope-corrected ascending (or descending)."""
    if kind == "vv":
        for k in ("sar_dual_vv_db", "sar_asc_vv_slope_corr_db", "sar_asc_vv_db", "sar_desc_vv_db"):
            if k in measured and np.isfinite(measured[k]).any():
                return measured[k]
    elif kind == "vh_vv":
        for k in ("sar_dual_vh_vv_db", "sar_asc_vh_vv_db", "sar_desc_vh_vv_db"):
            if k in measured and np.isfinite(measured[k]).any():
                return measured[k]
    n = len(next(iter(measured.values()))) if measured else 1
    return np.full(n, np.nan, dtype=np.float64)


def _acquire_one_site(sid: str, meta: Dict[str, Any]) -> str:
    lat, lon = float(meta["lat"]), float(meta["lon"])
    utm = se.utm_epsg(lat, lon)
    cx, cy = se.to_utm_centers({sid: [lat, lon]}, utm)[sid]
    bbox = (cx - 550.0, cy - 550.0, cx + 550.0, cy + 550.0)
    site_dir = CACHE_DIR / sid
    idx = se.acquire_multitemporal_region(
        out_dir=site_dir,
        utm_crs=utm,
        utm_bbox=bbox,
        years=(2024, 2025),
    )
    orbits = sorted(set(v.get("orbit_state") for k, v in idx.items() if k.startswith("s1_") and v.get("orbit_state")))
    return f"  [{sid}] region={meta['region']} -> {len(idx)} assets cached, SAR orbits={orbits}"


def run_acquire() -> None:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    sites = se.read_json(CFG_DIR / "sites.json")
    print(f"[VALIDATION-001] Acquiring 2024-2025 mini-stacks for {len(sites)} sites (6 workers)...", flush=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(_acquire_one_site, sid, meta): sid for sid, meta in sites.items()}
        for fut in as_completed(futures):
            sid = futures[fut]
            try:
                print(fut.result(), flush=True)
            except Exception as exc:
                print(f"  [{sid}] ERROR: {exc}", flush=True)
    print("[VALIDATION-001] Acquisition complete.", flush=True)


def run_blind() -> Dict[str, Any]:
    """Extract blind feature vectors for 2024 and 2025 without touching ground_truth.json."""
    sites = se.read_json(CFG_DIR / "sites.json")
    rows: Dict[str, Any] = {}
    provenance: Dict[str, Any] = {}

    for sid, meta in sites.items():
        site_dir = CACHE_DIR / sid
        index_path = site_dir / "index.json"
        if not index_path.exists():
            raise FileNotFoundError(f"Missing acquired cache for {sid}. Run --mode acquire first.")
        index = se.read_json(index_path)
        provenance[sid] = {
            k: {"scene": v.get("scene"), "orbit_state": v.get("orbit_state"), "sha256": v.get("sha256")}
            for k, v in index.items()
        }

        lat, lon = float(meta["lat"]), float(meta["lon"])
        utm = se.utm_epsg(lat, lon)
        cx, cy = se.to_utm_centers({sid: [lat, lon]}, utm)[sid]
        # Sample center + 3x3 local 100m ring to estimate local slope-SAR trend cleanly
        offsets = np.array([[dx, dy] for dy in (-120.0, 0.0, 120.0) for dx in (-120.0, 0.0, 120.0)], dtype=np.float64)
        pts = offsets + np.array([cx, cy])
        center_i = 4  # (0, 0)

        site_entry: Dict[str, Any] = {"region": meta["region"], "utm": utm, "years": {}}
        for yr in (2024, 2025):
            layers = se.extract_layers_for_year(site_dir, index, utm, yr)
            meas = se.measure_points_for_year(layers, pts, radius=60.0, thermal_radius=90.0)
            vv_arr = _pick_sar_feature(meas, "vv")
            vh_vv_arr = _pick_sar_feature(meas, "vh_vv")
            raw_vv = meas.get("sar_asc_vv_db", meas.get("sar_desc_vv_db", np.full(len(pts), np.nan)))
            raw_vh = meas.get("sar_asc_vh_db", meas.get("sar_desc_vh_db", np.full(len(pts), np.nan)))

            def pick(arr: Any) -> Any:
                if arr is None:
                    return None
                v = float(arr[center_i])
                return round(v, 6) if np.isfinite(v) else None

            feat_row = {
                "sar_vv_db": pick(vv_arr),
                "sar_vh_vv_db": pick(vh_vv_arr),
                "sar_raw_vv_db": pick(raw_vv),
                "sar_raw_vh_db": pick(raw_vh),
                "sar_dual_orbit": bool("sar_dual_vv_db" in meas),
                "sar_orbit_agreement": pick(meas.get("sar_orbit_agreement")),
                "B08": pick(meas.get("B08")),
                "B11": pick(meas.get("B11")),
                "B12": pick(meas.get("B12")),
                "swir_ratio": pick(meas.get("swir_ratio")),
                "ndvi": pick(meas.get("ndvi")),
                "lwir_summer": pick(meas.get("lwir_summer")),
                "lwir_winter": pick(meas.get("lwir_winter")),
                "lwir_seasonal_delta": pick(meas.get("lwir_seasonal_delta")),
                "relief": pick(meas.get("relief")),
                "slope_deg": pick(meas.get("slope_deg")),
            }
            site_entry["years"][str(yr)] = feat_row
        rows[sid] = site_entry

    blind_payload = {"features_used": CORE_FEATURES, "sites": rows, "provenance": provenance}
    blind_path = CACHE_DIR / "blind_features.json"
    se.write_json(blind_path, blind_payload)
    digest = se.sha256_file(blind_path)
    (CACHE_DIR / "blind_features.sha256").write_text(digest, encoding="utf8")
    print(f"[VALIDATION-001] Blind features frozen. SHA256={digest}", flush=True)
    return blind_payload


def _extract_feature_dict(blind_sites: Dict[str, Any], sids: List[str], year: str, features: List[str]) -> Dict[str, np.ndarray]:
    out: Dict[str, np.ndarray] = {}
    for feat in features:
        vals = []
        for s in sids:
            v = blind_sites[s]["years"][year].get(feat)
            vals.append(np.nan if v is None else float(v))
        out[feat] = np.asarray(vals, dtype=np.float64)
    return out


def _legacy_fixed_sign_scores(blind_sites: Dict[str, Any], sids: List[str]) -> np.ndarray:
    """Replicate GIZA-003 fixed-sign rule (VV+, VH+, B08-, B11- in 2024 & 2025) for fair comparison."""
    keys = [("sar_raw_vv_db", 1.0), ("sar_raw_vh_db", 1.0), ("B08", -1.0), ("B11", -1.0)]
    scaled = []
    for yr in ("2024", "2025"):
        for k, sign in keys:
            arr = np.asarray([
                np.nan if blind_sites[s]["years"][yr].get(k) is None else float(blind_sites[s]["years"][yr][k])
                for s in sids
            ], dtype=np.float64)
            med = float(np.nanmedian(np.abs(arr))) or 1.0
            scaled.append(sign * arr / med)
    return np.nanmin(np.vstack(scaled), axis=0)


def _plot_validation(
    sids: List[str],
    gt: Dict[str, Any],
    scores_2025: np.ndarray,
    scores_persist: np.ndarray,
    thr_nat: float,
    thr_all: float,
    metrics_nat_25: Dict[str, Any],
    metrics_all_25: Dict[str, Any],
    metrics_legacy_nat: Dict[str, Any],
) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    classes = [gt[s]["class"] for s in sids]
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.2), layout="constrained")

    # Left: Score distributions by ground-truth class (2025 held-out & persistent)
    order = ["archaeological_positive", "modern_confounder", "natural_control"]
    labels = ["Arqueologico\nconocido", "Confusor\nmoderno", "Control\nnatural"]
    colors = ["#0b7a75", "#d97706", "#475569"]
    ax0 = axes[0]
    for i, (cls, col) in enumerate(zip(order, colors)):
        idx = [k for k, c in enumerate(classes) if c == cls]
        vals = scores_persist[idx]
        ok = vals[np.isfinite(vals)]
        jitter = np.linspace(-0.12, 0.12, len(ok)) if len(ok) > 1 else np.array([0.0])
        ax0.scatter(np.full(len(ok), i) + jitter, ok, color=col, s=75, edgecolors="black", linewidths=0.8, zorder=3)
        if len(ok):
            ax0.hlines(np.median(ok), i - 0.25, i + 0.25, colors=col, lw=2.5, zorder=4)
    ax0.axhline(thr_nat, color="#0b7a75", ls="--", lw=1.3, label=f"Umbral cal. 2024 vs natural ({thr_nat:.2f})")
    ax0.axhline(thr_all, color="#b91c1c", ls=":", lw=1.3, label=f"Umbral cal. 2024 vs todos ({thr_all:.2f})")
    ax0.set_xticks(range(3))
    ax0.set_xticklabels(labels)
    ax0.set_ylabel("Score persistente calibrado (2024-2025)")
    ax0.set_title("Separacion ciega por clase (VALIDATION-001)")
    ax0.grid(axis="y", alpha=0.25)
    ax0.legend(frameon=False, fontsize=8.5)

    # Right: Empirical ROC curves (held-out 2025 vs legacy GIZA-003 fixed-sign)
    ax1 = axes[1]
    def roc_curve_pts(yt: np.ndarray, sc: np.ndarray):
        ok = np.isfinite(sc)
        yt, sc = yt[ok], sc[ok]
        thrs = np.concatenate(([np.inf], np.sort(np.unique(sc))[::-1], [-np.inf]))
        tprs, fprs = [], []
        for t in thrs:
            p = (sc >= t).astype(int)
            tprs.append(np.sum((p == 1) & (yt == 1)) / max(np.sum(yt == 1), 1))
            fprs.append(np.sum((p == 1) & (yt == 0)) / max(np.sum(yt == 0), 1))
        return np.array(fprs), np.array(tprs)

    y_nat_idx = [k for k, c in enumerate(classes) if c in ("archaeological_positive", "natural_control")]
    y_nat = np.array([1 if classes[k] == "archaeological_positive" else 0 for k in y_nat_idx])
    y_all = np.array([1 if c == "archaeological_positive" else 0 for c in classes])

    f1, t1 = roc_curve_pts(y_nat, scores_2025[y_nat_idx])
    f2, t2 = roc_curve_pts(y_all, scores_2025)
    ax1.plot(f1, t1, color="#0b7a75", lw=2.2, label=f"Calibrado 2025 vs natural (AUC={metrics_nat_25['roc_auc']:.2f})")
    ax1.plot(f2, t2, color="#2563eb", lw=2.0, label=f"Calibrado 2025 vs todos (AUC={metrics_all_25['roc_auc']:.2f})")
    ax1.plot([0, 1], [0, 1], color="#94a3b8", ls="--", lw=1.0, label=f"Azar (0.50) · Regla fija GIZA-003 AUC={metrics_legacy_nat['roc_auc']:.2f}")
    ax1.set_xlabel("Tasa de falsos positivos (FPR)")
    ax1.set_ylabel("Sensibilidad (TPR)")
    ax1.set_title("Curva ROC out-of-time (calibrado en 2024, evaluado en 2025)")
    ax1.grid(alpha=0.25)
    ax1.legend(frameon=False, fontsize=8.5, loc="lower right")

    fig.suptitle("VALIDATION-001 | Calibracion arqueologica ciega multi-sitio (18 sitios aridos)", weight="bold")
    fig.savefig(CFG_DIR / "roc_and_distributions.png", dpi=150)
    plt.close(fig)


def run_evaluate() -> Dict[str, Any]:
    blind_path = CACHE_DIR / "blind_features.json"
    sha_path = CACHE_DIR / "blind_features.sha256"
    if not blind_path.exists() or not sha_path.exists():
        raise FileNotFoundError("Missing frozen blind_features.json. Run --mode blind first.")
    expected = sha_path.read_text(encoding="utf8").strip()
    actual = se.sha256_file(blind_path)
    if expected != actual:
        raise ValueError(f"Blind feature integrity check failed: {actual} != {expected}")

    blind = se.read_json(blind_path)
    gt = se.read_json(CFG_DIR / "ground_truth.json")
    blind_sites = blind["sites"]
    sids = sorted(blind_sites.keys())

    f24 = _extract_feature_dict(blind_sites, sids, "2024", CORE_FEATURES)
    f25 = _extract_feature_dict(blind_sites, sids, "2025", CORE_FEATURES)

    # Fit scorer strictly on 2024 natural controls (unsupervised background distribution!)
    nat_mask = np.array([gt[s]["class"] == "natural_control" for s in sids])
    bg_24 = {feat: arr[nat_mask] for feat, arr in f24.items()}
    scorer = se.RobustCalibratedScorer(CORE_FEATURES, ridge=0.30, clip_z=8.0).fit(bg_24)

    # Single-year 2024 (calibration) & held-out 2025 (evaluation) + multi-temporal persistent
    s24 = scorer.score_single_year(f24, min_valid_fraction=0.5)
    s25 = scorer.score_single_year(f25, min_valid_fraction=0.5)
    mt = scorer.score_multitemporal(f24, f25, min_valid_fraction=0.5)
    sp = mt["persistent_score"]
    legacy_sc = _legacy_fixed_sign_scores(blind_sites, sids)

    y_all = np.array([1 if gt[s]["class"] == "archaeological_positive" else 0 for s in sids])
    nat_or_pos_idx = np.array([gt[s]["class"] in ("archaeological_positive", "natural_control") for s in sids])
    y_nat_only = np.array([1 if gt[s]["class"] == "archaeological_positive" else 0 for s in np.array(sids)[nat_or_pos_idx]])

    # 1. Calibrate thresholds strictly on 2024
    cal_24_vs_nat = se.compute_binary_metrics(y_nat_only, s24[nat_or_pos_idx])
    cal_24_vs_all = se.compute_binary_metrics(y_all, s24)
    thr_nat = cal_24_vs_nat["threshold"]
    thr_all = cal_24_vs_all["threshold"]

    # 2. Evaluate out-of-time on 2025 using FROZEN 2024 thresholds
    eval_25_vs_nat = se.compute_binary_metrics(y_nat_only, s25[nat_or_pos_idx], threshold=thr_nat)
    eval_25_vs_all = se.compute_binary_metrics(y_all, s25, threshold=thr_all)

    # 3. Multi-temporal persistent evaluation (2024+2025)
    eval_persist_vs_nat = se.compute_binary_metrics(y_nat_only, sp[nat_or_pos_idx])
    eval_persist_vs_all = se.compute_binary_metrics(y_all, sp)

    # 4. Baseline comparison: legacy GIZA-003 fixed-sign rule (threshold = 0.0)
    legacy_vs_nat = se.compute_binary_metrics(y_nat_only, legacy_sc[nat_or_pos_idx], threshold=0.0)
    legacy_vs_all = se.compute_binary_metrics(y_all, legacy_sc, threshold=0.0)

    # Per-site table
    per_site = []
    for i, sid in enumerate(sids):
        per_site.append({
            "site_id": sid,
            "name": gt[sid]["name"],
            "class": gt[sid]["class"],
            "morphology": gt[sid]["morphology"],
            "region": blind_sites[sid]["region"],
            "dual_orbit_2025": blind_sites[sid]["years"]["2025"]["sar_dual_orbit"],
            "score_2024": round(float(s24[i]), 4) if np.isfinite(s24[i]) else None,
            "score_2025": round(float(s25[i]), 4) if np.isfinite(s25[i]) else None,
            "sign_agreement": round(float(mt["sign_agreement"][i]), 4) if np.isfinite(mt["sign_agreement"][i]) else None,
            "persistent_score": round(float(sp[i]), 4) if np.isfinite(sp[i]) else None,
            "legacy_fixed_sign_score": round(float(legacy_sc[i]), 4) if np.isfinite(legacy_sc[i]) else None,
        })

    # Per-class median summary
    class_summary = {}
    for cls in ("archaeological_positive", "modern_confounder", "natural_control"):
        vals_25 = [r["score_2025"] for r in per_site if r["class"] == cls and r["score_2025"] is not None]
        vals_p = [r["persistent_score"] for r in per_site if r["class"] == cls and r["persistent_score"] is not None]
        class_summary[cls] = {
            "count": len(vals_25),
            "median_2025": round(float(np.median(vals_25)), 4) if vals_25 else None,
            "median_persistent": round(float(np.median(vals_p)), 4) if vals_p else None,
            "min_persistent": round(float(np.min(vals_p)), 4) if vals_p else None,
            "max_persistent": round(float(np.max(vals_p)), 4) if vals_p else None,
        }

    results = {
        "benchmark": "VALIDATION-001",
        "blind_sha256": actual,
        "features": CORE_FEATURES,
        "calibration_2024": {
            "vs_natural_control": cal_24_vs_nat,
            "vs_all_non_archaeological": cal_24_vs_all,
        },
        "held_out_2025": {
            "vs_natural_control": eval_25_vs_nat,
            "vs_all_non_archaeological": eval_25_vs_all,
        },
        "multitemporal_2024_2025": {
            "vs_natural_control": eval_persist_vs_nat,
            "vs_all_non_archaeological": eval_persist_vs_all,
        },
        "legacy_giza003_fixed_sign_baseline": {
            "vs_natural_control": legacy_vs_nat,
            "vs_all_non_archaeological": legacy_vs_all,
        },
        "class_summary": class_summary,
        "per_site": per_site,
    }

    # Export calibration profile consumable by backend/pipeline/universal_classifier_v2.py
    calibration_profile = {
        "profile_version": "validation-001-v1",
        "source_benchmark": "VALIDATION-001",
        "blind_sha256": actual,
        "biome": "arid_plateau",
        "recommended_thresholds": {
            "mahalanobis_vs_natural": thr_nat,
            "mahalanobis_vs_all": thr_all,
            "persistent_vs_natural": eval_persist_vs_nat["threshold"],
            "persistent_vs_all": eval_persist_vs_all["threshold"],
            "min_real_instruments": 2,
            "G1_GEOMETRY": 0.915,
            "G2_PERSISTENCE": 0.70,
            "G3_ANOMALY": 0.50,
            "G4_MODULARITY": 120,
        },
        "empirical_performance_2025": {
            "roc_auc_vs_natural": eval_25_vs_nat["roc_auc"],
            "pr_auc_vs_natural": eval_25_vs_nat["pr_auc"],
            "sensitivity_vs_natural": eval_25_vs_nat["sensitivity"],
            "specificity_vs_natural": eval_25_vs_nat["specificity"],
            "fpr_vs_natural": eval_25_vs_nat["fpr"],
            "roc_auc_vs_all": eval_25_vs_all["roc_auc"],
            "fpr_vs_all": eval_25_vs_all["fpr"],
        },
        "scorer": scorer.to_dict(),
    }

    se.write_json(CFG_DIR / "results.json", results)
    se.write_json(CFG_DIR / "calibration_profile.json", calibration_profile)
    _plot_validation(sids, gt, s25, sp, thr_nat, thr_all, eval_25_vs_nat, eval_25_vs_all, legacy_vs_nat)

    print("\n=== VALIDATION-001 HELD-OUT 2025 RESULTS (calibrated strictly on 2024) ===")
    print(f"  vs Natural Controls       : ROC-AUC={eval_25_vs_nat['roc_auc']}, PR-AUC={eval_25_vs_nat['pr_auc']}, Sens={eval_25_vs_nat['sensitivity']}, Spec={eval_25_vs_nat['specificity']}, FPR={eval_25_vs_nat['fpr']}")
    print(f"  vs All (Nat + Modern Conf): ROC-AUC={eval_25_vs_all['roc_auc']}, PR-AUC={eval_25_vs_all['pr_auc']}, Sens={eval_25_vs_all['sensitivity']}, Spec={eval_25_vs_all['specificity']}, FPR={eval_25_vs_all['fpr']}")
    print(f"  Persistent 2024+2025 vs N : ROC-AUC={eval_persist_vs_nat['roc_auc']}, PR-AUC={eval_persist_vs_nat['pr_auc']}, Sens={eval_persist_vs_nat['sensitivity']}, Spec={eval_persist_vs_nat['specificity']}")
    print(f"  Legacy GIZA-003 Fixed-Sign: ROC-AUC={legacy_vs_nat['roc_auc']}, Sens={legacy_vs_nat['sensitivity']}, Spec={legacy_vs_nat['specificity']}, FPR={legacy_vs_nat['fpr']}")
    print("\n--- Per-class medians ---")
    for cls, cs in class_summary.items():
        print(f"  {cls:25s}: n={cs['count']}, med_2025={cs['median_2025']}, med_persist={cs['median_persistent']} [{cs['min_persistent']}..{cs['max_persistent']}]")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=["acquire", "blind", "evaluate", "all"])
    args = parser.parse_args()
    if args.mode == "acquire":
        run_acquire()
    elif args.mode == "blind":
        run_blind()
    elif args.mode == "evaluate":
        run_evaluate()
    elif args.mode == "all":
        run_acquire()
        run_blind()
        run_evaluate()
