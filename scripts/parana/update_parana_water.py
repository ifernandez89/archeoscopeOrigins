#!/usr/bin/env python3
"""
Parana River Real-Time Hydrometry + Satellite Water Extent Pipeline.

Fetches completely open, zero-credential data:
1. INA Alerta5 (SIyAH / Prefectura Naval Argentina) station 29 (Puerto Parana).
2. Sentinel-2 L2A Cloud-Optimized GeoTIFFs via Element 84 Earth Search STAC (AWS Open Data)
   using HTTP range requests restricted to the Parana-Santa Fe AOI.
3. Sentinel-1 RTC SAR Cloud-Optimized GeoTIFFs via Microsoft Planetary Computer STAC
   using anonymous SAS signing and HTTP range requests (cloud-penetrating radar).

Outputs static JSON + georeferenced EPSG:3857 PNG layers ready for GitHub Pages (Leaflet).
"""

from __future__ import annotations

import argparse
import tempfile
import json
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from hybrid_water import prepare_hybrid
from hydro_atlas import compute_hydro_dynamic_for_archive, ensure_empirical_atlas
from snapshot_archive import load_archive, preserve_snapshot, refresh_archive

import numpy as np
import rasterio
import requests
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds
from scipy import ndimage

# Area of Interest matching Parana (Parque Urquiza, Isla Curupi, Puerto Nuevo,
# Costanera Baja, Bajada Grande) and the Santa Fe alluvial floodplain opposite.
BBOX_WGS84 = (-60.62, -31.78, -60.46, -31.66)  # (west, south, east, north)
OUT_WIDTH = 1400

ARG_TZ = ZoneInfo("America/Argentina/Buenos_Aires")
INA_STATION_ID = 29
INA_SERIES_ID = 29
INA_STATION_URL = f"https://alerta.ina.gob.ar/a5/obs/puntual/estaciones/{INA_STATION_ID}"
INA_OBS_URL = f"https://alerta.ina.gob.ar/a5/obs/puntual/series/{INA_SERIES_ID}/observaciones"

E84_STAC_SEARCH = "https://earth-search.aws.element84.com/v1/search"
PC_STAC_SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
PC_SAS_S1_RTC = "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-1-rtc"

USER_AGENT = "ArcheoscopeParanaMonitor/1.0 (+https://github.com/ifernandez89/archeoscopeOrigins)"

# Precomputed Web Mercator (EPSG:3857) target grid so Leaflet L.imageOverlay
# maps with sub-pixel geometric accuracy.
XMIN, YMIN, XMAX, YMAX = transform_bounds("EPSG:4326", "EPSG:3857", *BBOX_WGS84)
OUT_HEIGHT = int(round(OUT_WIDTH * (YMAX - YMIN) / (XMAX - XMIN)))
DST_TRANSFORM = from_bounds(XMIN, YMIN, XMAX, YMAX, OUT_WIDTH, OUT_HEIGHT)

MID_LAT_RAD = math.radians((BBOX_WGS84[1] + BBOX_WGS84[3]) / 2.0)
PX_AREA_KM2 = (
    ((XMAX - XMIN) / OUT_WIDTH) * math.cos(MID_LAT_RAD)
    * ((YMAX - YMIN) / OUT_HEIGHT) * math.cos(MID_LAT_RAD)
) / 1e6

GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "GDAL_HTTP_MULTIRANGE": "YES",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "GDAL_HTTP_MAX_RETRY": "4",
    "GDAL_HTTP_RETRY_DELAY": "2",
    "GDAL_HTTP_USERAGENT": USER_AGENT,
    "AWS_NO_SIGN_REQUEST": "YES",
    "VSI_CACHE": "TRUE",
    "VSI_CACHE_SIZE": "67108864",
}

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT})


def http_json(method: str, url: str, retries: int = 3, **kwargs: Any) -> Any:
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = SESSION.request(method, url, timeout=30, **kwargs)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries:
                time.sleep(2 * attempt)
    raise RuntimeError(f"HTTP {method} failed for {url}: {last_err}") from last_err


def bbox_contains(outer: list[float], inner: tuple[float, float, float, float]) -> bool:
    return (
        outer[0] <= inner[0] + 0.005
        and outer[1] <= inner[1] + 0.005
        and outer[2] >= inner[2] - 0.005
        and outer[3] >= inner[3] - 0.005
    )


def fetch_ina_data() -> tuple[dict[str, Any], dict[str, float]]:
    """Fetch live station metadata and 18-month daily water level series from INA Alerta5."""
    print("[INA] Fetching Puerto Parana station metadata and series...")
    station = http_json("GET", INA_STATION_URL)
    now_utc = datetime.now(timezone.utc)
    start_str = (now_utc - timedelta(days=560)).strftime("%Y-%m-%d")
    end_str = (now_utc + timedelta(days=2)).strftime("%Y-%m-%d")

    raw_obs = http_json(
        "GET",
        INA_OBS_URL,
        params={"timestart": start_str, "timeend": end_str},
    )
    rows = raw_obs if isinstance(raw_obs, list) else raw_obs.get("observaciones", [])

    cleaned: list[dict[str, Any]] = []
    for r in rows:
        val = r.get("valor")
        ts = r.get("timestart")
        if val is None or not ts:
            continue
        try:
            fval = float(val)
        except (TypeError, ValueError):
            continue
        if not (-2.0 <= fval <= 12.0):
            continue
        try:
            obs_time = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if obs_time.tzinfo is None or obs_time > now_utc:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        day = obs_time.astimezone(ARG_TZ).date().isoformat()
        cleaned.append(
            {
                "date": day,
                "timestart": ts,
                "timeupdate": r.get("timeupdate"),
                "valor": round(fval, 2),
            }
        )

    cleaned.sort(key=lambda x: (
        datetime.fromisoformat(x["timestart"].replace("Z", "+00:00")),
        x["timeupdate"] or "",
    ))
    if not cleaned:
        raise RuntimeError("INA Alerta5 returned zero valid observations for station 29")

    # Deduplicate by date keeping the latest reading per day
    dedup_map: dict[str, dict[str, Any]] = {}
    for item in cleaned:
        dedup_map[item["date"]] = item
    daily = [dedup_map[d] for d in sorted(dedup_map.keys())]

    by_date = {item["date"]: item["valor"] for item in daily}
    latest = daily[-1]
    cero_ign = float(station.get("cero_ign") or 9.432)
    alerta = float(station.get("nivel_alerta") or 4.70)
    evacuacion = float(station.get("nivel_evacuacion") or 5.00)
    aguas_bajas = float(station.get("nivel_aguas_bajas") or 1.61)

    def value_days_ago(days: int) -> float | None:
        target = datetime.fromisoformat(latest["date"]) - timedelta(days=days)
        return by_date.get(target.date().isoformat())

    h_now = latest["valor"]
    prev_1d = value_days_ago(1)
    prev_3d = value_days_ago(3)
    prev_7d = value_days_ago(7)

    delta_24h = round(h_now - prev_1d, 2) if prev_1d is not None else None
    delta_72h = round(h_now - prev_3d, 2) if prev_3d is not None else None
    delta_7d = round(h_now - prev_7d, 2) if prev_7d is not None else None

    if delta_24h is not None:
        if delta_24h > 0.015:
            trend = "ascenso"
        elif delta_24h < -0.015:
            trend = "descenso"
        else:
            trend = "estacionario"
    else:
        trend = "sin_datos"

    if h_now >= evacuacion:
        stage = "evacuacion"
    elif h_now >= alerta:
        stage = "alerta"
    elif h_now <= aguas_bajas:
        stage = "aguas_bajas"
    else:
        stage = "normal"

    # Keep last 90 days for chart
    history_90d = [
        {
            "date": item["date"],
            "valor": item["valor"],
            "cota_ign": round(item["valor"] + cero_ign, 2),
        }
        for item in daily if item["date"] >= (datetime.fromisoformat(latest["date"]) - timedelta(days=89)).date().isoformat()
    ]

    hydrometry = {
        "source": "INA Alerta5 (SIyAH) / Prefectura Naval Argentina",
        "retrieved_at_utc": now_utc.isoformat(),
        "cadence": "daily",
        "station_id": INA_STATION_ID,
        "series_id": INA_SERIES_ID,
        "station_name": station.get("nombre", "Paraná"),
        "coordinates": station.get("geom", {}).get("coordinates", [-60.52257, -31.71824]),
        "cero_ign_m": round(cero_ign, 3),
        "thresholds": {
            "aguas_bajas_m": aguas_bajas,
            "alerta_m": alerta,
            "evacuacion_m": evacuacion,
        },
        "latest": {
            "height_m": h_now,
            "cota_ign_m": round(h_now + cero_ign, 2),
            "date": latest["date"],
            "timestart": latest["timestart"],
            "timeupdate": latest["timeupdate"],
            "trend": trend,
            "stage": stage,
            "delta_24h_m": delta_24h,
            "delta_72h_m": delta_72h,
            "delta_7d_m": delta_7d,
        },
        "history_90d": history_90d,
    }
    print(
        f"[INA] Latest: {h_now:.2f} m ({h_now + cero_ign:.2f} m IGN) on {latest['date']} "
        f"| stage={stage} | trend={trend} (24h: {delta_24h})"
    )
    return hydrometry, by_date


def lookup_height(by_date: dict[str, float], iso_date: str) -> float | None:
    # Satellite scenes are timestamped in UTC; INA daily dates are Argentina local.
    dt = datetime.fromisoformat(iso_date.replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone(ARG_TZ)
    return by_date.get(dt.date().isoformat())


def read_cog_to_grid(
    href: str,
    resampling: Resampling = Resampling.bilinear,
    indexes: list[int] | None = None,
    retries: int = 3,
) -> np.ndarray:
    """Read only the AOI window from a remote COG via HTTP range requests into EPSG:3857 grid."""
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with rasterio.Env(**GDAL_ENV):
                with rasterio.open(href) as src:
                    with WarpedVRT(
                        src,
                        crs="EPSG:3857",
                        transform=DST_TRANSFORM,
                        width=OUT_WIDTH,
                        height=OUT_HEIGHT,
                        resampling=resampling,
                    ) as vrt:
                        if indexes is None:
                            return vrt.read(1)
                        return vrt.read(indexes)
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries:
                time.sleep(2 * attempt)
    raise RuntimeError(f"COG read failed for {href}: {last_err}") from last_err


def scale_s2_band(raw: np.ndarray, asset: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    bands_meta = asset.get("raster:bands") or [{}]
    b0 = bands_meta[0] if bands_meta else {}
    scale = float(b0.get("scale", 0.0001))
    offset = float(b0.get("offset", -0.1))
    nodata = b0.get("nodata", 0)
    valid = raw != nodata if nodata is not None else np.ones(raw.shape, dtype=bool)
    refl = np.clip(raw.astype(np.float32) * scale + offset, 0.0, 1.5)
    return refl, valid


def clean_binary_mask(mask: np.ndarray, min_pixels: int = 6, close_holes_max: int = 4) -> np.ndarray:
    """Remove tiny isolated noise specks and pinholes while keeping 10m shorelines crisp."""
    labeled, n = ndimage.label(mask)
    if n > 0:
        counts = np.bincount(labeled.ravel())
        keep = counts >= min_pixels
        keep[0] = False
        mask = keep[labeled]

    if close_holes_max > 0:
        inv = ~mask
        inv_lab, inv_n = ndimage.label(inv)
        if inv_n > 0:
            inv_counts = np.bincount(inv_lab.ravel())
            fill = inv_counts <= close_holes_max
            fill[0] = False
            mask = mask | fill[inv_lab]
    return mask


def save_mask_png(mask: np.ndarray, rgba: tuple[int, int, int, int], out_path: Path) -> None:
    arr = np.zeros((mask.shape[0], mask.shape[1], 4), dtype=np.uint8)
    arr[mask] = rgba
    Image.fromarray(arr).save(out_path, optimize=True)


def save_rgb_png(rgb_chw: np.ndarray, out_path: Path) -> None:
    rgb = np.transpose(rgb_chw, (1, 2, 0)).astype(np.uint8)
    Image.fromarray(rgb).save(out_path, optimize=True)


def save_vegetation_png(rgb_chw: np.ndarray, ndvi: np.ndarray, valid: np.ndarray, out_path: Path) -> None:
    rgb = np.transpose(rgb_chw, (1, 2, 0)).astype(np.uint8)
    alpha = np.clip((ndvi - 0.15) / 0.35, 0.0, 1.0)
    alpha = np.where(valid & np.isfinite(ndvi), alpha, 0.0)
    rgba = np.dstack((rgb, (alpha * 235).astype(np.uint8)))
    # Quantize to 256-color RGBA palette (FASTOCTREE) to cut PNG size ~4x with clean foliage edges
    img = Image.fromarray(rgba, mode="RGBA").quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    img.save(out_path, optimize=True)


def compute_s2_water(item: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, float]:
    """Compute MNDWI/NDWI/SCL water mask on EPSG:3857 grid for a Sentinel-2 L2A STAC item."""
    assets = item["assets"]
    scl = read_cog_to_grid(assets["scl"]["href"], Resampling.nearest)
    # SCL cloud/shadow/nodata classes: 0=nodata, 1=saturated, 3=cloud shadow, 8=med cloud, 9=high cloud, 10=cirrus
    cloud_or_nodata = np.isin(scl, [0, 1, 3, 8, 9, 10])
    aoi_cloud_pct = float(cloud_or_nodata.mean() * 100.0)

    raw_g = read_cog_to_grid(assets["green"]["href"], Resampling.bilinear)
    raw_nir = read_cog_to_grid(assets["nir"]["href"], Resampling.bilinear)
    raw_swir = read_cog_to_grid(assets["swir16"]["href"], Resampling.bilinear)

    green, vg = scale_s2_band(raw_g, assets["green"])
    nir, vn = scale_s2_band(raw_nir, assets["nir"])
    swir, vs = scale_s2_band(raw_swir, assets["swir16"])

    valid = vg & vn & vs & (~cloud_or_nodata)

    mndwi = (green - swir) / (green + swir + 1e-5)
    ndwi = (green - nir) / (green + nir + 1e-5)

    # Tuned for sediment-rich Rio Parana water while suppressing urban building shadows
    water_raw = valid & (
        ((mndwi > 0.04) & (swir < 0.16))
        | ((ndwi > 0.02) & (mndwi > -0.06) & (swir < 0.13))
        | ((scl == 6) & (mndwi > -0.10) & (swir < 0.15))
    )
    water = clean_binary_mask(water_raw, min_pixels=6, close_holes_max=4)
    return water, valid, round(aoi_cloud_pct, 1)


def process_sentinel2(
    out_dir: Path,
    by_date: dict[str, float],
    latest_height: float,
) -> dict[str, Any] | None:
    print("[S2] Searching Element 84 Earth Search STAC (Sentinel-2 L2A)...")
    now_utc = datetime.now(timezone.utc)

    # 1. Find most recent scene with low cloud cover RIGHT OVER the Parana AOI
    recent_start = (now_utc - timedelta(days=140)).strftime("%Y-%m-%dT00:00:00Z")
    recent_end = (now_utc + timedelta(days=1)).strftime("%Y-%m-%dT23:59:59Z")
    res_recent = http_json(
        "POST",
        E84_STAC_SEARCH,
        json={
            "collections": ["sentinel-2-l2a"],
            "bbox": list(BBOX_WGS84),
            "datetime": f"{recent_start}/{recent_end}",
            "limit": 45,
            "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        },
    )

    candidates = [
        f
        for f in res_recent.get("features", [])
        if bbox_contains(f.get("bbox", [0, 0, 0, 0]), BBOX_WGS84)
        and float(f.get("properties", {}).get("eo:cloud_cover", 100.0)) < 85.0
    ]

    chosen_curr: dict[str, Any] | None = None
    chosen_curr_cloud = 100.0
    fallback_curr: tuple[float, dict[str, Any]] | None = None

    for item in candidates[:18]:
        dt = item["properties"]["datetime"][:10]
        try:
            scl = read_cog_to_grid(item["assets"]["scl"]["href"], Resampling.nearest)
            aoi_cloud = float(np.isin(scl, [0, 1, 3, 8, 9, 10]).mean() * 100.0)
        except Exception as exc:  # noqa: BLE001
            print(f"[S2] Skipping {item['id']} SCL check error: {exc}")
            continue
        print(f"[S2] Candidate {item['id']} ({dt}): tile_cloud={item['properties'].get('eo:cloud_cover', 0):.1f}% | aoi_cloud={aoi_cloud:.1f}%")
        if fallback_curr is None or aoi_cloud < fallback_curr[0]:
            fallback_curr = (aoi_cloud, item)
        if aoi_cloud <= 12.0:
            chosen_curr = item
            chosen_curr_cloud = aoi_cloud
            break

    if chosen_curr is None and fallback_curr is not None and fallback_curr[0] <= 30.0:
        chosen_curr_cloud, chosen_curr = fallback_curr

    if chosen_curr is None:
        print("[S2] No clear Sentinel-2 scene found in the last 140 days.")
        return None

    # 2. Find clean normal-water baseline (target Parana height ~2.5 m, between 2.0 and 3.1 m)
    base_start = (now_utc - timedelta(days=540)).strftime("%Y-%m-%dT00:00:00Z")
    base_end = (now_utc - timedelta(days=30)).strftime("%Y-%m-%dT23:59:59Z")
    res_base = http_json(
        "POST",
        E84_STAC_SEARCH,
        json={
            "collections": ["sentinel-2-l2a"],
            "bbox": list(BBOX_WGS84),
            "datetime": f"{base_start}/{base_end}",
            "query": {"eo:cloud_cover": {"lt": 8}},
            "limit": 40,
            "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        },
    )

    base_scored: list[tuple[float, dict[str, Any], float]] = []
    for f in res_base.get("features", []):
        if not bbox_contains(f.get("bbox", [0, 0, 0, 0]), BBOX_WGS84):
            continue
        dt = f["properties"]["datetime"]
        h = lookup_height(by_date, dt)
        if h is None:
            continue
        if 1.9 <= h <= 3.15:
            score = abs(h - 2.55) + 0.05 * float(f["properties"].get("eo:cloud_cover", 0.0))
            base_scored.append((score, f, h))

    base_scored.sort(key=lambda x: x[0])
    chosen_base: dict[str, Any] | None = None
    for _, f, _ in base_scored[:6]:
        try:
            scl = read_cog_to_grid(f["assets"]["scl"]["href"], Resampling.nearest)
            aoi_cloud = float(np.isin(scl, [0, 1, 3, 8, 9, 10]).mean() * 100.0)
            if aoi_cloud <= 4.0:
                chosen_base = f
                break
        except Exception:  # noqa: BLE001
            continue

    if chosen_base is None:
        print("[S2] No baseline scene found.")
        return None

    curr_dt = chosen_curr["properties"]["datetime"]
    base_dt = chosen_base["properties"]["datetime"]
    curr_h = lookup_height(by_date, curr_dt)
    base_h = lookup_height(by_date, base_dt)
    print(f"[S2] Processing current={chosen_curr['id']} ({curr_dt[:10]}, h={curr_h}m) vs baseline={chosen_base['id']} ({base_dt[:10]}, h={base_h}m)")

    curr_water, curr_valid, curr_cloud = compute_s2_water(chosen_curr)
    base_water, base_valid, base_cloud = compute_s2_water(chosen_base)

    both_valid = curr_valid & base_valid
    if not both_valid.any():
        raise RuntimeError("No common valid pixels for Sentinel-2")
    permanent = curr_water & base_water & both_valid
    new_flood = curr_water & (~base_water) & both_valid
    receded = (~curr_water) & base_water & both_valid

    # Save georeferenced RGBA water layers + true-color RGB comparisons
    save_mask_png(permanent, (28, 109, 196, 138), out_dir / "s2_water_permanent.png")
    save_mask_png(new_flood, (0, 229, 255, 212), out_dir / "s2_water_flood.png")
    save_mask_png(receded, (245, 158, 11, 185), out_dir / "s2_water_receded.png")
    save_mask_png(~both_valid, (163, 163, 163, 135), out_dir / "s2_unknown.png")

    curr_rgb = read_cog_to_grid(chosen_curr["assets"]["visual"]["href"], Resampling.bilinear, indexes=[1, 2, 3])
    base_rgb = read_cog_to_grid(chosen_base["assets"]["visual"]["href"], Resampling.bilinear, indexes=[1, 2, 3])
    save_rgb_png(curr_rgb, out_dir / "s2_current_rgb.png")
    save_rgb_png(base_rgb, out_dir / "s2_baseline_rgb.png")

    raw_red = read_cog_to_grid(chosen_curr["assets"]["red"]["href"], Resampling.bilinear)
    raw_nir = read_cog_to_grid(chosen_curr["assets"]["nir"]["href"], Resampling.bilinear)
    red, valid_red = scale_s2_band(raw_red, chosen_curr["assets"]["red"])
    nir, valid_nir = scale_s2_band(raw_nir, chosen_curr["assets"]["nir"])
    ndvi = (nir - red) / (nir + red + 1e-5)
    save_vegetation_png(
        curr_rgb,
        ndvi,
        curr_valid & valid_red & valid_nir,
        out_dir / "s2_vegetation.png",
    )

    curr_area = round(float(curr_water[both_valid].sum()) * PX_AREA_KM2, 2)
    base_area = round(float(base_water[both_valid].sum()) * PX_AREA_KM2, 2)
    new_area = round(float(new_flood.sum()) * PX_AREA_KM2, 2)
    rec_area = round(float(receded.sum()) * PX_AREA_KM2, 2)
    net_change = round(curr_area - base_area, 2)
    pct_change = round(((curr_area - base_area) / base_area) * 100.0, 1) if base_area > 0 else 0.0

    return {
        "sensor": "Sentinel-2 L2A (Óptico MNDWI/NDWI, 10–20 m)",
        "provider": "Element 84 Earth Search STAC (AWS Open Data)",
        "current": {
            "item_id": chosen_curr["id"],
            "datetime": curr_dt,
            "date": curr_dt[:10],
            "aoi_cloud_pct": curr_cloud,
            "river_height_at_capture_m": curr_h,
            "delta_vs_latest_m": round(latest_height - curr_h, 2) if curr_h is not None else None,
        },
        "baseline": {
            "item_id": chosen_base["id"],
            "datetime": base_dt,
            "date": base_dt[:10],
            "aoi_cloud_pct": base_cloud,
            "river_height_at_capture_m": base_h,
        },
        "metrics": {
            "aoi_area_km2": round(OUT_WIDTH * OUT_HEIGHT * PX_AREA_KM2, 1),
            "valid_comparison_pct": round(float(both_valid.mean()) * 100, 1),
            "current_water_km2": curr_area,
            "baseline_water_km2": base_area,
            "new_flood_km2": new_area,
            "receded_km2": rec_area,
            "net_change_km2": net_change,
            "pct_change": pct_change,
        },
        "files": {
            "permanent_png": "data/s2_water_permanent.png",
            "flood_png": "data/s2_water_flood.png",
            "receded_png": "data/s2_water_receded.png",
            "unknown_png": "data/s2_unknown.png",
            "current_rgb_png": "data/s2_current_rgb.png",
            "baseline_rgb_png": "data/s2_baseline_rgb.png",
            "vegetation_png": "data/s2_vegetation.png",
        },
    }


def read_s1_db(href: str, sas_token: str) -> tuple[np.ndarray, np.ndarray]:
    sep = "&" if "?" in href else "?"
    signed_url = f"{href}{sep}{sas_token}"
    raw = read_cog_to_grid(signed_url, Resampling.bilinear).astype(np.float32)
    valid = np.isfinite(raw) & (raw > 1e-6) & (raw != -32768.0)
    # 3x3 median speckle filter on linear gamma0 before log conversion
    safe = np.where(valid, raw, 0.0)
    filtered = ndimage.median_filter(safe, size=3)
    db = np.where(valid & (filtered > 1e-6), 10.0 * np.log10(np.clip(filtered, 1e-6, None)), np.nan)
    return db, valid & np.isfinite(db)


def process_sentinel1(
    out_dir: Path,
    by_date: dict[str, float],
    latest_height: float,
) -> dict[str, Any] | None:
    print("[S1] Searching Microsoft Planetary Computer STAC (Sentinel-1 RTC)...")
    now_utc = datetime.now(timezone.utc)
    sas_resp = http_json("GET", PC_SAS_S1_RTC)
    sas_token = sas_resp.get("token")
    if not sas_token:
        raise RuntimeError("Planetary Computer did not return an anonymous SAS token")

    recent_start = (now_utc - timedelta(days=90)).strftime("%Y-%m-%dT00:00:00Z")
    recent_end = (now_utc + timedelta(days=1)).strftime("%Y-%m-%dT23:59:59Z")
    res_recent = http_json(
        "POST",
        PC_STAC_SEARCH,
        json={
            "collections": ["sentinel-1-rtc"],
            "bbox": list(BBOX_WGS84),
            "datetime": f"{recent_start}/{recent_end}",
            "limit": 20,
            "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        },
    )

    valid_recent = [
        f
        for f in res_recent.get("features", [])
        if bbox_contains(f.get("bbox", [0, 0, 0, 0]), BBOX_WGS84)
        and "vv" in f.get("assets", {})
        and "vh" in f.get("assets", {})
    ]
    if not valid_recent:
        print("[S1] No recent Sentinel-1 RTC scenes found.")
        return None

    chosen_curr = valid_recent[0]
    rel_orbit = chosen_curr["properties"].get("sat:relative_orbit")
    orbit_state = chosen_curr["properties"].get("sat:orbit_state")

    # Find normal-water baseline matching the EXACT same relative orbit for clean change detection
    base_start = (now_utc - timedelta(days=540)).strftime("%Y-%m-%dT00:00:00Z")
    base_end = (now_utc - timedelta(days=30)).strftime("%Y-%m-%dT23:59:59Z")
    res_base = http_json(
        "POST",
        PC_STAC_SEARCH,
        json={
            "collections": ["sentinel-1-rtc"],
            "bbox": list(BBOX_WGS84),
            "datetime": f"{base_start}/{base_end}",
            "limit": 50,
            "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        },
    )

    base_scored: list[tuple[float, dict[str, Any], float]] = []
    for f in res_base.get("features", []):
        if not bbox_contains(f.get("bbox", [0, 0, 0, 0]), BBOX_WGS84):
            continue
        if "vv" not in f.get("assets", {}) or "vh" not in f.get("assets", {}):
            continue
        if rel_orbit is None or f["properties"].get("sat:relative_orbit") != rel_orbit:
            continue
        if f["properties"].get("sat:orbit_state") != orbit_state:
            continue
        dt = f["properties"]["datetime"]
        h = lookup_height(by_date, dt)
        if h is None:
            continue
        if 1.9 <= h <= 3.15:
            base_scored.append((abs(h - 2.55), f, h))

    base_scored.sort(key=lambda x: x[0])
    if not base_scored:
        print("[S1] No normal-water Sentinel-1 baseline found.")
        return None
    chosen_base = base_scored[0][1]

    curr_dt = chosen_curr["properties"]["datetime"]
    base_dt = chosen_base["properties"]["datetime"]
    curr_h = lookup_height(by_date, curr_dt)
    base_h = lookup_height(by_date, base_dt)
    print(
        f"[S1] Processing current={chosen_curr['id']} ({curr_dt[:10]}, h={curr_h}m, rel={rel_orbit}) "
        f"vs baseline={chosen_base['id']} ({base_dt[:10]}, h={base_h}m)"
    )

    curr_vv, v_cvv = read_s1_db(chosen_curr["assets"]["vv"]["href"], sas_token)
    curr_vh, v_cvh = read_s1_db(chosen_curr["assets"]["vh"]["href"], sas_token)
    base_vv, v_bvv = read_s1_db(chosen_base["assets"]["vv"]["href"], sas_token)
    base_vh, v_bvh = read_s1_db(chosen_base["assets"]["vh"]["href"], sas_token)

    valid = v_cvv & v_cvh & v_bvv & v_bvh
    if not valid.any():
        raise RuntimeError("No common valid pixels for Sentinel-1")

    # Specular water thresholds in gamma0 dB (robust against light wind on river surface)
    base_water_raw = valid & (
        ((base_vv < -15.5) & (base_vh < -20.5))
        | (base_vh < -22.2)
        | (base_vv < -16.8)
    )
    base_water = clean_binary_mask(base_water_raw, min_pixels=8, close_holes_max=5)

    delta_vv = curr_vv - base_vv
    delta_vh = curr_vh - base_vh

    curr_water_raw = valid & (
        ((curr_vv < -15.5) & (curr_vh < -20.5))
        | (curr_vh < -22.2)
        | (curr_vv < -16.8)
        | ((~base_water) & (curr_vv < -14.2) & (delta_vv < -3.2))
        | ((~base_water) & (curr_vh < -19.8) & (delta_vh < -3.2))
    )
    curr_water = clean_binary_mask(curr_water_raw, min_pixels=8, close_holes_max=5)

    permanent = curr_water & base_water & valid
    new_flood = curr_water & (~base_water) & valid
    receded = (~curr_water) & base_water & valid

    save_mask_png(permanent, (28, 109, 196, 138), out_dir / "s1_water_permanent.png")
    save_mask_png(new_flood, (0, 229, 255, 212), out_dir / "s1_water_flood.png")
    save_mask_png(receded, (245, 158, 11, 185), out_dir / "s1_water_receded.png")
    save_mask_png(~valid, (163, 163, 163, 135), out_dir / "s1_unknown.png")

    # Grayscale VV radar preview (-23 dB .. -4 dB -> 0 .. 255)
    vv_norm = np.clip((np.nan_to_num(curr_vv, nan=-23.0) + 23.0) / 19.0, 0.0, 1.0)
    vv_u8 = (vv_norm * 255.0).astype(np.uint8)
    Image.fromarray(vv_u8).save(out_dir / "s1_sar_vv.png", optimize=True)

    curr_area = round(float(curr_water[valid].sum()) * PX_AREA_KM2, 2)
    base_area = round(float(base_water[valid].sum()) * PX_AREA_KM2, 2)
    new_area = round(float(new_flood.sum()) * PX_AREA_KM2, 2)
    rec_area = round(float(receded.sum()) * PX_AREA_KM2, 2)
    net_change = round(curr_area - base_area, 2)
    pct_change = round(((curr_area - base_area) / base_area) * 100.0, 1) if base_area > 0 else 0.0

    return {
        "sensor": "Sentinel-1 RTC (Radar SAR banda C, 10 m, atraviesa nubes)",
        "provider": "Microsoft Planetary Computer STAC (acceso anónimo)",
        "orbit": {
            "state": orbit_state,
            "relative_orbit": rel_orbit,
        },
        "current": {
            "item_id": chosen_curr["id"],
            "datetime": curr_dt,
            "date": curr_dt[:10],
            "aoi_cloud_pct": 0.0,
            "river_height_at_capture_m": curr_h,
            "delta_vs_latest_m": round(latest_height - curr_h, 2) if curr_h is not None else None,
        },
        "baseline": {
            "item_id": chosen_base["id"],
            "datetime": base_dt,
            "date": base_dt[:10],
            "river_height_at_capture_m": base_h,
        },
        "metrics": {
            "aoi_area_km2": round(OUT_WIDTH * OUT_HEIGHT * PX_AREA_KM2, 1),
            "valid_comparison_pct": round(float(valid.mean()) * 100, 1),
            "current_water_km2": curr_area,
            "baseline_water_km2": base_area,
            "new_flood_km2": new_area,
            "receded_km2": rec_area,
            "net_change_km2": net_change,
            "pct_change": pct_change,
        },
        "files": {
            "permanent_png": "data/s1_water_permanent.png",
            "flood_png": "data/s1_water_flood.png",
            "receded_png": "data/s1_water_receded.png",
            "unknown_png": "data/s1_unknown.png",
            "sar_vv_png": "data/s1_sar_vv.png",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Update Parana River hydrometry + Sentinel-1/2 water extent")
    parser.add_argument("--out", default="pages/data", help="Output directory for JSON and PNG layers")
    parser.add_argument("--skip-satellite", action="store_true", help="Only fetch INA hydrometry")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    status_path = out_dir / "parana_status.json"
    previous = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    try:
        hydrometry, by_date = fetch_ina_data()
        previous_hydro = previous.get("hydrometry")
        if previous_hydro and datetime.fromisoformat(previous_hydro["latest"]["timestart"].replace("Z", "+00:00")) > datetime.fromisoformat(hydrometry["latest"]["timestart"].replace("Z", "+00:00")):
            raise RuntimeError("INA returned an older observation than the cached report")
        hydro_status = "updated"
    except Exception as exc:
        if not previous.get("hydrometry"):
            raise
        print(f"[INA] WARNING: retaining last known observation: {exc}")
        hydrometry = previous["hydrometry"]
        by_date = {}
        hydro_status = "retained"
    latest_h = float(hydrometry["latest"]["height_m"])
    archive = load_archive(out_dir)
    satellite_status = {}
    for sensor, processor in (("sentinel2", process_sentinel2), ("sentinel1", process_sentinel1)):
        satellite_status[sensor] = "not_checked"
        if not args.skip_satellite and hydro_status == "updated":
            try:
                # Partial writes never replace previously valid layers.
                with tempfile.TemporaryDirectory() as tmp:
                    result = processor(Path(tmp), by_date, latest_h)
                    if result:
                        preserve_snapshot(out_dir, Path(tmp), archive, sensor, result)
                        satellite_status[sensor] = "updated"
                    else:
                        satellite_status[sensor] = "no_usable_scene"
            except Exception as exc:
                satellite_status[sensor] = "failed"
                print(f"[{sensor}] WARNING: retaining prior scenes: {exc}")
    archive = refresh_archive(out_dir, archive, hydrometry["latest"], by_date)
    prepare_hybrid(out_dir, archive)
    latest_sats = {sensor: (items[0] if items else None) for sensor, items in archive.items()}
    available = [sensor for sensor, meta in latest_sats.items() if meta]
    recommended_sensor = max(available, key=lambda sensor: latest_sats[sensor]["current"]["datetime"]) if available else None

    hydro_dynamic = None
    try:
        atlas_arrays, atlas_meta = ensure_empirical_atlas(
            out_dir=out_dir,
            bbox_wgs84=BBOX_WGS84,
            http_json=http_json,
            read_cog_to_grid=read_cog_to_grid,
            clean_binary_mask=clean_binary_mask,
            bbox_contains=bbox_contains,
            ina_obs_url=INA_OBS_URL,
            arg_tz=ARG_TZ,
            px_area_km2=PX_AREA_KM2,
            resampling_bilinear=Resampling.bilinear,
            resampling_nearest=Resampling.nearest,
            skip_build=args.skip_satellite,
        )
        hydro_dynamic = compute_hydro_dynamic_for_archive(
            out_dir=out_dir,
            latest_sats=latest_sats,
            latest_hydrometry=hydrometry["latest"],
            atlas_arrays=atlas_arrays,
            atlas_meta=atlas_meta,
            px_area_km2=PX_AREA_KM2,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[HYDRO-DYNAMIC] WARNING: Phase 2 skipped due to error: {exc}")

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "aoi": {
            "name": "Río Paraná — Paraná (ER) / Llanura aluvial Santa Fe",
            "bbox_wgs84": list(BBOX_WGS84),
            "leaflet_bounds": [
                [BBOX_WGS84[1], BBOX_WGS84[0]],
                [BBOX_WGS84[3], BBOX_WGS84[2]],
            ],
            "grid_px": [OUT_WIDTH, OUT_HEIGHT],
            "crs": "EPSG:3857",
        },
        "hydrometry": hydrometry,
        "recommended_sensor": recommended_sensor,
        "hydrometry_status": hydro_status,
        "satellite_status": satellite_status,
        "satellites": latest_sats,
        "satellite_history": archive,
        "hydro_dynamic": hydro_dynamic,
    }

    status_path = out_dir / "parana_status.json"
    temp_status = status_path.with_suffix(".tmp")
    temp_status.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_status.replace(status_path)
    print(f"[OK] Wrote {status_path} (recommended={recommended_sensor})")


if __name__ == "__main__":
    main()

