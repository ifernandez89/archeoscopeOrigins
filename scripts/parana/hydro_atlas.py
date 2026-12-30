#!/usr/bin/env python3
"""
Phase 2 (HYDRO-DYNAMIC): Empirical Multi-Stage Satellite Flood Atlas + DEM Ordering.

Estimates river water expansion (or recession) between the latest satellite capture
height (e.g., 5.16 m) and the current daily INA hydrometric height (e.g., 5.81 m)
without relying on naive SRTM bathtub flooding:

1. Builds (and caches) an empirical multi-stage flood atlas from ~9-10 real cloud-free
   10 m Sentinel-2 L2A scenes spanning 2.7 m to 6.13 m (2016-2026) via Planetary Computer
   COG HTTP range requests (zero credentials / anonymous SAS).
2. Loads Copernicus DEM GLO-30 (single COG tile over Parana-Santa Fe) for two strict tasks:
   - High-ground / bluff exclusion (guarantees zero false flooding on Parque Urquiza bluffs).
   - Smooth sub-bracket elevation ordering when interpolating between two observed stages.
3. Enforces 8-connected hydraulic connectivity rooted in the currently observed water mask
   so isolated inland depressions never light up.
4. Strictly separates estimated outputs (`hydro_dynamic`) from observed satellite layers
   and observed km2 metrics, and runs leave-one-stage-out self-validation (IoU/F1).
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image
from scipy import ndimage

ATLAS_VERSION = "v1"
ATLAS_MIN_DELTA_M = 0.15
HIGH_GROUND_MARGIN_M = 10.0

# Target stage ladder (meters on Puerto Parana PNA gauge) spanning normal waters through
# extreme flood (2016-2026). Prefers recent 2023-2026 scenes when available in a bin,
# falling back to 2016 high-water passes only for stages above recent maxima (> 5.45 m).
TARGET_STAGE_BINS = (2.70, 3.50, 4.05, 4.85, 5.12, 5.44, 5.60, 5.96, 6.13)
BIN_TOLERANCE_M = 0.22

PC_STAC_SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
PC_SAS_S2 = "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-2-l2a"
PC_SAS_COP30 = "https://planetarycomputer.microsoft.com/api/sas/v1/token/cop-dem-glo-30"


def _signed_url(href: str, token: str) -> str:
    sep = "&" if "?" in href else "?"
    return f"{href}{sep}{token}"


def _pc_s2_offset(asset: dict[str, Any], item: dict[str, Any]) -> tuple[float, float, int | None]:
    """Resolve exact radiometric scale/offset across pre-2022 (offset=0) and PB04+ (offset=-0.1) S2 L2A."""
    bands = asset.get("raster:bands") or []
    if bands:
        b0 = bands[0]
        scale = float(b0.get("scale", 0.0001))
        offset = float(b0.get("offset", 0.0))
        nodata = b0.get("nodata", 0)
        return scale, offset, nodata
    pb_raw = item.get("properties", {}).get("s2:processing_baseline")
    try:
        pb = float(pb_raw) if pb_raw is not None else 0.0
    except (TypeError, ValueError):
        pb = 0.0
    dt_str = str(item.get("properties", {}).get("datetime", ""))[:10]
    offset = -0.1 if (pb >= 4.0 or dt_str >= "2022-01-25") else 0.0
    return 0.0001, offset, 0


def build_empirical_onset_grid(
    stage_masks: list[tuple[float, np.ndarray, np.ndarray]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Convert a list of (stage_m, water_mask, valid_mask) tuples into:
      - sorted_heights: 1D float32 array of stages
      - min_wet_stage: 2D float32 array with empirically consistent onset stage (NaN if never wet)
      - wet_count: 2D uint8 count of stages where pixel was observed wet

    Uses monotonic consistency: a pixel's onset stage h_k is accepted only if it is wet at h_k
    AND wet in at least half of all valid higher-stage observations (or if h_k is the top stage).
    This suppresses single-scene cloud-shadow or agricultural-pond false positives.
    """
    if not stage_masks:
        raise ValueError("stage_masks must not be empty")

    ordered = sorted(stage_masks, key=lambda x: x[0])
    heights = np.array([float(x[0]) for x in ordered], dtype=np.float32)
    shape = ordered[0][1].shape

    k = len(ordered)
    wet_stack = np.zeros((k, shape[0], shape[1]), dtype=bool)
    val_stack = np.zeros((k, shape[0], shape[1]), dtype=bool)
    for i, (_, w, v) in enumerate(ordered):
        wet_stack[i] = w & v
        val_stack[i] = v

    wet_count = wet_stack.sum(axis=0).astype(np.uint8)
    min_wet_stage = np.full(shape, np.nan, dtype=np.float32)

    for i in range(k):
        cand = np.isnan(min_wet_stage) & wet_stack[i]
        if not cand.any():
            continue
        if i == k - 1:
            min_wet_stage[cand] = heights[i]
        else:
            higher_val = val_stack[i + 1 :].sum(axis=0)
            higher_wet = wet_stack[i + 1 :].sum(axis=0)
            # Consistent if no higher valid observation contradicts it, or >= 50% of higher stages are wet
            consistent = (higher_val == 0) | (higher_wet * 2 >= higher_val)
            min_wet_stage[cand & consistent] = heights[i]

    return heights, min_wet_stage, wet_count


def _connected_to_seed(
    candidates: np.ndarray,
    seed: np.ndarray,
    bridge_px: int = 2,
) -> np.ndarray:
    """Keep only candidate pixels 8-connected to the observed water seed (via small culvert/canopy bridge)."""
    if not candidates.any() or not seed.any():
        return np.zeros_like(candidates, dtype=bool)

    struct = np.ones((3, 3), dtype=bool)
    seed_reach = ndimage.binary_dilation(seed, structure=struct, iterations=bridge_px) if bridge_px > 0 else seed
    domain = candidates | seed_reach
    labeled, n = ndimage.label(domain, structure=struct)
    if n == 0:
        return np.zeros_like(candidates, dtype=bool)

    seed_labels = np.unique(labeled[seed])
    seed_labels = seed_labels[seed_labels > 0]
    if seed_labels.size == 0:
        return np.zeros_like(candidates, dtype=bool)

    keep_lut = np.zeros(n + 1, dtype=bool)
    keep_lut[seed_labels] = True
    return candidates & keep_lut[labeled]


def _remove_small_components(mask: np.ndarray, min_pixels: int = 6) -> np.ndarray:
    labeled, n = ndimage.label(mask)
    if n == 0:
        return mask
    counts = np.bincount(labeled.ravel())
    keep = counts >= min_pixels
    keep[0] = False
    return keep[labeled]


def estimate_water_change(
    current_water: np.ndarray,
    valid_mask: np.ndarray,
    h_sat: float,
    h_target: float,
    heights: np.ndarray,
    min_wet_stage: np.ndarray,
    dem_m: np.ndarray | None,
    dem_river_m: float | None,
    px_area_km2: float,
) -> tuple[np.ndarray, dict[str, Any]]:
    """
    Pure computational core of Phase 2 HYDRO-DYNAMIC estimation.

    Returns:
      - est_mask: 2D bool mask of estimated additional flood (expansion) or drained area (recession).
      - meta: dictionary with mode, delta_m, brackets, estimated_area_km2, confidence notes.
    """
    delta_m = round(float(h_target) - float(h_sat), 2)
    h_min = float(heights.min())
    h_max = float(heights.max())

    base_meta: dict[str, Any] = {
        "mode": "aligned",
        "reference_height_m": round(float(h_sat), 2),
        "target_height_m": round(float(h_target), 2),
        "delta_m": delta_m,
        "atlas_min_m": round(h_min, 2),
        "atlas_max_m": round(h_max, 2),
        "extrapolated_capped": False,
        "bracket_low_m": None,
        "bracket_high_m": None,
        "estimated_area_km2": 0.0,
        "confirmed_substage_km2": 0.0,
        "interpolated_band_km2": 0.0,
    }

    if abs(delta_m) < ATLAS_MIN_DELTA_M:
        return np.zeros_like(current_water, dtype=bool), base_meta

    has_dem = dem_m is not None and dem_river_m is not None
    if has_dem:
        lowland_guard = (~np.isfinite(dem_m)) | (dem_m <= float(dem_river_m) + HIGH_GROUND_MARGIN_M)
    else:
        lowland_guard = np.ones_like(current_water, dtype=bool)

    if delta_m > 0:
        # RISING WATER (EXPANSION)
        h_eff = min(float(h_target), h_max)
        base_meta["mode"] = "expansion"
        base_meta["extrapolated_capped"] = float(h_target) > h_max + 0.02

        below = heights[heights <= h_eff + 1e-4]
        above = heights[heights > h_eff + 1e-4]
        h_low = float(below[-1]) if below.size > 0 else h_min
        h_high = float(above[0]) if above.size > 0 else h_max
        base_meta["bracket_low_m"] = round(h_low, 2)
        base_meta["bracket_high_m"] = round(h_high, 2)

        dry_now = (~current_water) & valid_mask & lowland_guard & np.isfinite(min_wet_stage)

        # Tier 1: Pixels empirically observed wet at or below h_low (already confirmed <= target)
        confirmed = dry_now & (min_wet_stage <= h_low + 1e-4)

        # Tier 2: Pixels inside transition bracket (h_low < onset <= h_high), ordered by DEM + proximity
        interpolated = np.zeros_like(current_water, dtype=bool)
        if h_high > h_low + 0.02 and h_eff > h_low + 0.01:
            frac = float(np.clip((h_eff - h_low) / (h_high - h_low), 0.0, 1.0))
            band = dry_now & (min_wet_stage > h_low + 1e-4) & (min_wet_stage <= h_high + 1e-4)
            band_idx = np.flatnonzero(band)
            if band_idx.size > 0 and frac > 0.0:
                seed_for_dist = current_water | confirmed
                dist = ndimage.distance_transform_edt(~seed_for_dist).astype(np.float32)
                dist_vals = dist.ravel()[band_idx]
                dist_norm = dist_vals / max(float(np.percentile(dist_vals, 95)), 1.0)
                if has_dem:
                    dem_vals = np.nan_to_num(dem_m.ravel()[band_idx], nan=float(dem_river_m) + 3.0)
                    d_lo = float(np.percentile(dem_vals, 5))
                    d_hi = float(np.percentile(dem_vals, 95))
                    dem_norm = np.clip((dem_vals - d_lo) / max(d_hi - d_lo, 0.5), 0.0, 1.5)
                    score = 0.65 * dem_norm + 0.35 * dist_norm
                else:
                    score = dist_norm
                k_take = max(1, int(round(band_idx.size * frac)))
                chosen = band_idx[np.argpartition(score, min(k_take - 1, band_idx.size - 1))[:k_take]]
                interpolated.ravel()[chosen] = True

        raw_est = confirmed | interpolated
        connected = _connected_to_seed(raw_est, current_water, bridge_px=2)
        cleaned = _remove_small_components(connected, min_pixels=6)

        conf_clean = cleaned & confirmed
        interp_clean = cleaned & (~confirmed)
        base_meta["estimated_area_km2"] = round(float(cleaned.sum()) * px_area_km2, 2)
        base_meta["confirmed_substage_km2"] = round(float(conf_clean.sum()) * px_area_km2, 2)
        base_meta["interpolated_band_km2"] = round(float(interp_clean.sum()) * px_area_km2, 2)
        return cleaned, base_meta

    # FALLING WATER (RECESSION)
    h_eff = max(float(h_target), h_min)
    base_meta["mode"] = "recession"
    base_meta["extrapolated_capped"] = float(h_target) < h_min - 0.02

    below = heights[heights <= h_eff + 1e-4]
    above = heights[heights > h_eff + 1e-4]
    h_low = float(below[-1]) if below.size > 0 else h_min
    h_high = float(above[0]) if above.size > 0 else h_max
    base_meta["bracket_low_m"] = round(h_low, 2)
    base_meta["bracket_high_m"] = round(h_high, 2)

    # Pixels currently wet whose empirical onset stage is strictly higher than current lowered level
    wet_now = current_water & valid_mask & np.isfinite(min_wet_stage)
    receding = wet_now & (min_wet_stage > h_eff + 1e-4)
    cleaned = _remove_small_components(receding, min_pixels=6)
    base_meta["estimated_area_km2"] = round(float(cleaned.sum()) * px_area_km2, 2)
    return cleaned, base_meta


def backtest_atlas(
    stage_masks: list[tuple[float, np.ndarray, np.ndarray]],
    dem_m: np.ndarray | None,
    dem_river_m: float | None,
    px_area_km2: float,
) -> dict[str, Any] | None:
    """
    Leave-one-stage-out honest self-validation:
    Predict a real high-water scene from a lower-water scene using the remaining atlas stages
    and report actual IoU, precision, recall, and F1 on the flood expansion + total water IoU.
    """
    ordered = sorted(stage_masks, key=lambda x: x[0])
    if len(ordered) < 4:
        return None

    # Pick a high-water target stage with at least one stage above and one ~0.3-0.7 m below
    best_pair: tuple[int, int] | None = None
    for tgt_idx in range(len(ordered) - 2, 0, -1):
        h_tgt = ordered[tgt_idx][0]
        if h_tgt < 4.5:
            continue
        for ref_idx in range(tgt_idx - 1, -1, -1):
            delta = h_tgt - ordered[ref_idx][0]
            if 0.25 <= delta <= 1.2:
                best_pair = (ref_idx, tgt_idx)
                break
        if best_pair:
            break

    if best_pair is None:
        return None

    ref_idx, tgt_idx = best_pair
    h_ref, w_ref, v_ref = ordered[ref_idx]
    h_tgt, w_tgt, v_tgt = ordered[tgt_idx]
    train = [item for idx, item in enumerate(ordered) if idx != tgt_idx]
    heights, min_wet, _ = build_empirical_onset_grid(train)

    valid = v_ref & v_tgt
    est_exp, _ = estimate_water_change(
        w_ref, valid, h_ref, h_tgt, heights, min_wet, dem_m, dem_river_m, px_area_km2
    )
    true_exp = w_tgt & (~w_ref) & valid

    tp = int((est_exp & true_exp).sum())
    fp = int((est_exp & (~true_exp)).sum())
    fn = int(((~est_exp) & true_exp).sum())
    union_exp = tp + fp + fn
    iou_exp = round(tp / union_exp, 3) if union_exp > 0 else 0.0
    precision = round(tp / (tp + fp), 3) if (tp + fp) > 0 else 0.0
    recall = round(tp / (tp + fn), 3) if (tp + fn) > 0 else 0.0
    f1 = round(2 * precision * recall / (precision + recall), 3) if (precision + recall) > 0 else 0.0

    pred_total = (w_ref | est_exp) & valid
    true_total = w_tgt & valid
    tot_inter = int((pred_total & true_total).sum())
    tot_union = int((pred_total | true_total).sum())
    total_iou = round(tot_inter / tot_union, 3) if tot_union > 0 else 0.0

    return {
        "method": "leave-one-stage-out",
        "from_height_m": round(float(h_ref), 2),
        "to_height_m": round(float(h_tgt), 2),
        "delta_m": round(float(h_tgt - h_ref), 2),
        "expansion_iou": iou_exp,
        "expansion_f1": f1,
        "expansion_precision": precision,
        "expansion_recall": recall,
        "total_water_iou": total_iou,
    }


def render_estimated_png(mask: np.ndarray, mode: str, out_path: Path) -> None:
    """
    Render estimated expansion/recession as a distinct translucent hatched veil with a crisp rim.
    International cartographic convention: hatching distinguishes estimated vs solid observed water.
    """
    h, w = mask.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    if not mask.any():
        out_path.parent.mkdir(parents=True, exist_ok=True)
        temp = out_path.with_suffix(".tmp")
        Image.fromarray(rgba).save(temp, format="PNG", optimize=True)
        temp.replace(out_path)
        return

    # 1-2 px inner perimeter rim for unmistakable visual boundary
    eroded = ndimage.binary_erosion(mask, iterations=2)
    rim = mask & (~eroded)
    interior = mask & eroded

    yy, xx = np.indices((h, w))
    hatch = ((xx + yy) % 8) < 2

    if mode == "recession":
        # Soft violet-slate hatching for estimated drained zones
        rgba[interior] = (148, 163, 184, 78)
        rgba[interior & hatch] = (196, 181, 253, 150)
        rgba[rim] = (167, 139, 250, 215)
    else:
        # Warm coral-vermilion translucent veil + subtle diagonal hatch + crisp rim
        # Clearly distinct from brown/ochre Híbrido HD water AND cyan analytical masks
        rgba[interior] = (244, 63, 94, 96)
        rgba[interior & hatch] = (255, 138, 101, 178)
        rgba[rim] = (251, 113, 133, 232)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp = out_path.with_suffix(".tmp")
    Image.fromarray(rgba).save(temp, format="PNG", optimize=True)
    temp.replace(out_path)


def _fetch_long_ina_history(
    http_json: Callable[..., Any],
    ina_obs_url: str,
    arg_tz: Any,
) -> dict[str, float]:
    """Fetch 2015-present INA daily heights for building the multi-stage empirical atlas."""
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    by_date: dict[str, float] = {}
    for start_y, end_y in (("2015-10-01", "2017-06-30"), ("2022-01-01", now_str)):
        try:
            raw = http_json("GET", ina_obs_url, params={"timestart": start_y, "timeend": end_y})
            rows = raw if isinstance(raw, list) else raw.get("observaciones", [])
            for r in rows:
                val, ts = r.get("valor"), r.get("timestart")
                if val is None or not ts:
                    continue
                try:
                    fval = float(val)
                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        continue
                    day = dt.astimezone(arg_tz).date().isoformat()
                    if -2.0 <= fval <= 12.0:
                        by_date[day] = round(fval, 2)
                except (TypeError, ValueError):
                    continue
        except Exception as exc:  # noqa: BLE001
            print(f"[ATLAS] INA history slice {start_y}..{end_y} warning: {exc}")
    return by_date


def _compute_pc_s2_water(
    item: dict[str, Any],
    sas_token: str,
    read_cog_to_grid: Callable[..., np.ndarray],
    clean_binary_mask: Callable[..., np.ndarray],
    resampling_bilinear: Any,
    resampling_nearest: Any,
) -> tuple[np.ndarray, np.ndarray, float]:
    assets = item["assets"]
    scl = read_cog_to_grid(_signed_url(assets["SCL"]["href"], sas_token), resampling_nearest)
    cloud_or_nodata = np.isin(scl, [0, 1, 3, 8, 9, 10])
    aoi_cloud_pct = float(cloud_or_nodata.mean() * 100.0)
    if aoi_cloud_pct > 10.0:
        empty = np.zeros_like(cloud_or_nodata, dtype=bool)
        return empty, empty, round(aoi_cloud_pct, 1)

    raw_g = read_cog_to_grid(_signed_url(assets["B03"]["href"], sas_token), resampling_bilinear)
    raw_nir = read_cog_to_grid(_signed_url(assets["B08"]["href"], sas_token), resampling_bilinear)
    raw_swir = read_cog_to_grid(_signed_url(assets["B11"]["href"], sas_token), resampling_bilinear)

    def scale(raw: np.ndarray, key: str) -> tuple[np.ndarray, np.ndarray]:
        sc, off, nd = _pc_s2_offset(assets[key], item)
        valid = raw != nd if nd is not None else np.ones(raw.shape, dtype=bool)
        return np.clip(raw.astype(np.float32) * sc + off, 0.0, 1.5), valid

    green, vg = scale(raw_g, "B03")
    nir, vn = scale(raw_nir, "B08")
    swir, vs = scale(raw_swir, "B11")
    valid = vg & vn & vs & (~cloud_or_nodata)

    mndwi = (green - swir) / (green + swir + 1e-5)
    ndwi = (green - nir) / (green + nir + 1e-5)
    water_raw = valid & (
        ((mndwi > 0.04) & (swir < 0.16))
        | ((ndwi > 0.02) & (mndwi > -0.06) & (swir < 0.13))
        | ((scl == 6) & (mndwi > -0.10) & (swir < 0.15))
    )
    water = clean_binary_mask(water_raw, min_pixels=6, close_holes_max=4)
    return water, valid, round(aoi_cloud_pct, 1)


def ensure_empirical_atlas(
    out_dir: Path,
    bbox_wgs84: tuple[float, float, float, float],
    http_json: Callable[..., Any],
    read_cog_to_grid: Callable[..., np.ndarray],
    clean_binary_mask: Callable[..., np.ndarray],
    bbox_contains: Callable[..., bool],
    ina_obs_url: str,
    arg_tz: Any,
    px_area_km2: float,
    resampling_bilinear: Any,
    resampling_nearest: Any,
    skip_build: bool = False,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Load cached empirical atlas or build it once from Planetary Computer Sentinel-2 + COP-DEM."""
    atlas_dir = out_dir / "atlas"
    npz_path = atlas_dir / f"parana_atlas_{ATLAS_VERSION}.npz"
    meta_path = atlas_dir / f"parana_atlas_{ATLAS_VERSION}.json"

    if npz_path.is_file() and meta_path.is_file():
        try:
            loaded = np.load(npz_path)
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            arrays = {
                "heights": loaded["heights"],
                "min_wet_stage": loaded["min_wet_stage"],
                "wet_count": loaded["wet_count"],
                "dem_m": loaded["dem_m"],
                "dem_river_m": float(loaded["dem_river_m"]),
            }
            print(f"[ATLAS] Loaded cached atlas ({len(arrays['heights'])} stages, max={arrays['heights'].max():.2f}m)")
            return arrays, meta
        except Exception as exc:  # noqa: BLE001
            print(f"[ATLAS] Cached atlas unreadable, rebuilding: {exc}")

    if skip_build:
        print("[ATLAS] No cached atlas available during INA-only run.")
        return None, None

    t0 = time.monotonic()
    print("[ATLAS] Building Phase 2 empirical multi-stage flood atlas (one-time cached build)...")
    by_date = _fetch_long_ina_history(http_json, ina_obs_url, arg_tz)
    if len(by_date) < 50:
        print("[ATLAS] Insufficient INA historical series to build atlas.")
        return None, None

    sas_s2 = http_json("GET", PC_SAS_S2).get("token")
    sas_dem = http_json("GET", PC_SAS_COP30).get("token")
    if not sas_s2:
        raise RuntimeError("Planetary Computer did not return SAS token for sentinel-2-l2a")

    # 1. Read Copernicus DEM GLO-30 (single COG tile over Parana-Santa Fe)
    dem_m: np.ndarray | None = None
    dem_item_id = None
    if sas_dem:
        try:
            dem_res = http_json(
                "POST",
                PC_STAC_SEARCH,
                json={"collections": ["cop-dem-glo-30"], "bbox": list(bbox_wgs84), "limit": 3},
            )
            dem_feat = (dem_res.get("features") or [None])[0]
            if dem_feat and "data" in dem_feat.get("assets", {}):
                dem_item_id = dem_feat["id"]
                dem_raw = read_cog_to_grid(
                    _signed_url(dem_feat["assets"]["data"]["href"], sas_dem),
                    resampling_bilinear,
                ).astype(np.float32)
                dem_m = np.where(np.isfinite(dem_raw) & (dem_raw > -50.0) & (dem_raw < 500.0), dem_raw, np.nan)
                print(f"[ATLAS] Loaded Copernicus DEM GLO-30 ({dem_item_id})")
        except Exception as exc:  # noqa: BLE001
            print(f"[ATLAS] WARNING: COP-DEM load failed, continuing with empirical atlas only: {exc}")

    # 2. Search clean Sentinel-2 L2A 20HQK scenes across 2022-2026 AND 2016 high-water peak
    candidates: list[dict[str, Any]] = []
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT23:59:59Z")
    for dt_range, max_cloud, lim in (
        (f"2024-07-01T00:00:00Z/{now_iso}", 10, 150),
        ("2022-01-01T00:00:00Z/2024-06-30T23:59:59Z", 10, 150),
        ("2015-12-15T00:00:00Z/2016-05-15T23:59:59Z", 10, 60),
    ):
        res = http_json(
            "POST",
            PC_STAC_SEARCH,
            json={
                "collections": ["sentinel-2-l2a"],
                "bbox": list(bbox_wgs84),
                "datetime": dt_range,
                "query": {"eo:cloud_cover": {"lt": max_cloud}},
                "limit": lim,
            },
        )
        for f in res.get("features", []):
            if "20HQK" not in f.get("id", ""):
                continue
            if not bbox_contains(f.get("bbox", [0, 0, 0, 0]), bbox_wgs84):
                continue
            dt_str = f["properties"]["datetime"]
            local_day = datetime.fromisoformat(dt_str.replace("Z", "+00:00")).astimezone(arg_tz).date().isoformat()
            h = by_date.get(local_day)
            if h is None:
                continue
            candidates.append(
                {
                    "item": f,
                    "date": local_day,
                    "year": int(local_day[:4]),
                    "height_m": h,
                    "cloud": float(f["properties"].get("eo:cloud_cover", 100.0)),
                }
            )

    # Pick the best scene per target stage bin (strongly preferring recent 2023-2026 over 2016)
    selected_bins: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    for target_h in TARGET_STAGE_BINS:
        in_bin = [
            c
            for c in candidates
            if abs(c["height_m"] - target_h) <= BIN_TOLERANCE_M and c["item"]["id"] not in used_ids
        ]
        if not in_bin:
            continue
        # Score: prefer modern era (2023-2026), closeness to bin target, and minimal cloud
        in_bin.sort(
            key=lambda c: (
                0 if c["year"] >= 2023 else 1,
                abs(c["height_m"] - target_h) + 0.015 * c["cloud"],
            )
        )
        for pick in in_bin[:3]:
            try:
                w_mask, v_mask, aoi_cloud = _compute_pc_s2_water(
                    pick["item"],
                    sas_s2,
                    read_cog_to_grid,
                    clean_binary_mask,
                    resampling_bilinear,
                    resampling_nearest,
                )
                if aoi_cloud <= 8.0 and v_mask.mean() > 0.85:
                    used_ids.add(pick["item"]["id"])
                    selected_bins.append(
                        {
                            "item_id": pick["item"]["id"],
                            "date": pick["date"],
                            "year": pick["year"],
                            "height_m": pick["height_m"],
                            "aoi_cloud_pct": aoi_cloud,
                            "water": w_mask,
                            "valid": v_mask,
                        }
                    )
                    print(
                        f"[ATLAS] Stage {pick['height_m']:.2f}m <- {pick['date']} "
                        f"({pick['item']['id'][:26]}..., cloud={aoi_cloud:.1f}%)"
                    )
                    break
            except Exception as exc:  # noqa: BLE001
                print(f"[ATLAS] Skipping candidate {pick['item']['id']}: {exc}")

    if len(selected_bins) < 4:
        print(f"[ATLAS] Only {len(selected_bins)} clean stages obtained; skipping Phase 2 atlas.")
        return None, None

    stage_tuples = [(s["height_m"], s["water"], s["valid"]) for s in selected_bins]
    heights, min_wet_stage, wet_count = build_empirical_onset_grid(stage_tuples)

    # Estimate median river elevation on DEM using the lowest-stage permanent channel
    lowest_stage = min(selected_bins, key=lambda s: s["height_m"])
    if dem_m is not None:
        river_elevs = dem_m[lowest_stage["water"] & np.isfinite(dem_m)]
        dem_river_m = float(np.median(river_elevs)) if river_elevs.size > 100 else 13.0
    else:
        dem_m = np.full(min_wet_stage.shape, np.nan, dtype=np.float32)
        dem_river_m = 13.0

    validation = backtest_atlas(stage_tuples, dem_m if np.isfinite(dem_m).any() else None, dem_river_m, px_area_km2)

    atlas_dir.mkdir(parents=True, exist_ok=True)
    tmp_npz = atlas_dir / f"parana_atlas_{ATLAS_VERSION}.tmp.npz"
    np.savez_compressed(
        tmp_npz,
        heights=heights,
        min_wet_stage=min_wet_stage,
        wet_count=wet_count,
        dem_m=dem_m,
        dem_river_m=np.float32(dem_river_m),
    )
    tmp_npz.replace(npz_path)

    meta = {
        "version": ATLAS_VERSION,
        "built_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dem_source": f"Copernicus DEM GLO-30 ({dem_item_id})" if dem_item_id else None,
        "dem_river_median_m": round(dem_river_m, 2),
        "stage_count": len(selected_bins),
        "min_stage_m": round(float(heights.min()), 2),
        "max_stage_m": round(float(heights.max()), 2),
        "uses_historical_2016": any(s["year"] < 2022 for s in selected_bins),
        "stages": [
            {
                "date": s["date"],
                "year": s["year"],
                "height_m": s["height_m"],
                "aoi_cloud_pct": s["aoi_cloud_pct"],
                "item_id": s["item_id"],
            }
            for s in sorted(selected_bins, key=lambda x: x["height_m"])
        ],
        "validation": validation,
    }
    tmp_meta = meta_path.with_suffix(".tmp")
    tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_meta.replace(meta_path)

    print(
        f"[ATLAS] Built {len(selected_bins)}-stage atlas ({heights.min():.2f}..{heights.max():.2f}m) "
        f"in {time.monotonic() - t0:.1f}s | validation={validation}"
    )
    arrays = {
        "heights": heights,
        "min_wet_stage": min_wet_stage,
        "wet_count": wet_count,
        "dem_m": dem_m,
        "dem_river_m": dem_river_m,
    }
    return arrays, meta


def _load_alpha_bool(path: Path) -> np.ndarray | None:
    if not path.is_file():
        return None
    with Image.open(path) as img:
        alpha = np.array(img.convert("RGBA").getchannel("A"))
    return alpha > 0


def compute_hydro_dynamic_for_archive(
    out_dir: Path,
    latest_sats: dict[str, dict[str, Any] | None],
    latest_hydrometry: dict[str, Any],
    atlas_arrays: dict[str, Any] | None,
    atlas_meta: dict[str, Any] | None,
    px_area_km2: float,
) -> dict[str, Any] | None:
    """
    Generate Phase 2 estimated water change PNGs & metadata for each sensor's latest snapshot.
    Strictly separated from observed scene files and observed area metrics.
    """
    if not atlas_arrays or not atlas_meta:
        return None

    h_target = float(latest_hydrometry["height_m"])
    target_date = latest_hydrometry["date"]
    hd_dir = out_dir / "hydro_dynamic"
    hd_dir.mkdir(parents=True, exist_ok=True)

    dem_m = atlas_arrays["dem_m"]
    has_dem = dem_m is not None and np.isfinite(dem_m).any()
    by_sensor: dict[str, Any] = {}

    for sensor, scene in latest_sats.items():
        if not scene:
            continue
        h_sat = scene.get("current", {}).get("river_height_at_capture_m")
        files = scene.get("files") or {}
        if h_sat is None or "permanent_png" not in files or "flood_png" not in files:
            continue

        perm = _load_alpha_bool(out_dir / files["permanent_png"].removeprefix("data/"))
        flood = _load_alpha_bool(out_dir / files["flood_png"].removeprefix("data/"))
        if perm is None or flood is None:
            continue
        unk = _load_alpha_bool(out_dir / files["unknown_png"].removeprefix("data/")) if files.get("unknown_png") else None
        current_water = perm | flood
        valid_mask = (~unk) if unk is not None else np.ones_like(current_water, dtype=bool)

        est_mask, est_meta = estimate_water_change(
            current_water=current_water,
            valid_mask=valid_mask,
            h_sat=float(h_sat),
            h_target=h_target,
            heights=atlas_arrays["heights"],
            min_wet_stage=atlas_arrays["min_wet_stage"],
            dem_m=dem_m if has_dem else None,
            dem_river_m=atlas_arrays["dem_river_m"] if has_dem else None,
            px_area_km2=px_area_km2,
        )

        out_png = hd_dir / f"estimated_{sensor}.png"
        render_estimated_png(est_mask, est_meta["mode"], out_png)

        bracket_hi = est_meta.get("bracket_high_m") or 0.0
        uses_2016 = any(
            s["year"] < 2022 and s["height_m"] <= max(h_target, bracket_hi) + 0.05
            for s in atlas_meta.get("stages", [])
        )

        entry = {
            **est_meta,
            "sensor": sensor,
            "snapshot_id": scene.get("snapshot_id"),
            "reference_scene_date": scene["current"].get("date"),
            "reference_scene_datetime": scene["current"].get("datetime"),
            "target_date": target_date,
            "uses_historical_2016": uses_2016,
            "estimated_png": "data/" + out_png.relative_to(out_dir).as_posix()
            if est_meta["mode"] != "aligned" and est_meta["estimated_area_km2"] > 0
            else None,
        }
        by_sensor[sensor] = entry
        print(
            f"[HYDRO-DYNAMIC] {sensor}: {h_sat:.2f}m -> {h_target:.2f}m (delta={est_meta['delta_m']:+.2f}m) "
            f"| mode={est_meta['mode']} | est_area={est_meta['estimated_area_km2']:.2f} km2"
        )

    if not by_sensor:
        return None

    return {
        "version": ATLAS_VERSION,
        "status": "ready",
        "method": "Atlas empírico multi-pasada Sentinel-2 (2016–2026) + ordenamiento Copernicus DEM GLO-30 + conectividad hidráulica",
        "atlas": atlas_meta,
        "by_sensor": by_sensor,
    }
