"""ArcheoScope Origins - Calibrated Multi-Sensor Spatial Engine v2.

Shared engine for GIZA-004 and VALIDATION-001:
- Native-grid GeoTIFF acquisition from Microsoft Planetary Computer with SHA-256 provenance
- Sentinel-1 RTC in dB (ascending + descending where available) + VH/VV depolarization ratio
- Sentinel-2 L2A (B04, B08, B11, B12, NDVI, B11/B12 mineral ratio, SCL mask)
- Landsat-8/9 C2 L2 seasonal thermal (lwir11 summer & winter in Kelvin, qa_pixel mask)
- COP30 DEM plane-detrended relief + local slope & radar look-facing diagnostic
- Sign-agnostic robust multivariate anomaly scoring (MAD-standardized Mahalanobis +
  inter-annual sign persistence), eliminating post-hoc sign bias and unthresholded sign hits.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import rasterio as rio
from rasterio.warp import Resampling, reproject, transform, transform_bounds
from rasterio.windows import Window, from_bounds
from scipy.spatial import cKDTree

WGS = "EPSG:4326"
STAC_API = "https://planetarycomputer.microsoft.com/api/stac/v1"

# Approximate right-looking Sentinel-1 ground-range look azimuths (degrees clockwise from North)
S1_LOOK_AZIMUTH_DEG = {
    "ascending": 78.0,   # Flight ~348 deg (NNW), right-looking ENE
    "descending": 282.0, # Flight ~192 deg (SSW), right-looking WNW
}


def utm_epsg(lat: float, lon: float) -> str:
    """Return the WGS84 UTM EPSG code for a given latitude and longitude."""
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    return f"EPSG:{32600 + zone if lat >= 0 else 32700 + zone}"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")
    tmp.replace(path)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def to_utm_centers(sites: Dict[str, Sequence[float]], epsg: str) -> Dict[str, Tuple[float, float]]:
    names = list(sites.keys())
    lats = [float(sites[n][0]) for n in names]
    lons = [float(sites[n][1]) for n in names]
    xs, ys = transform(WGS, epsg, lons, lats)
    return {n: (float(x), float(y)) for n, x, y in zip(names, xs, ys)}


def crop_raster_to_utm_bbox(
    src: rio.DatasetReader,
    dst_path: Path,
    utm_crs: str,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> None:
    """Crop a cloud-optimized GeoTIFF directly on its native pixel grid."""
    bounds = transform_bounds(utm_crs, src.crs, xmin, ymin, xmax, ymax)
    win = from_bounds(*bounds, transform=src.transform)
    win = Window(int(math.floor(win.col_off)), int(math.floor(win.row_off)),
                 int(math.ceil(win.width)) + 2, int(math.ceil(win.height)) + 2)
    full = Window(0, 0, src.width, src.height)
    inter = win.intersection(full)
    if inter.width < 3 or inter.height < 3:
        raise ValueError("Crop outside scene bounds")
    # Reject severely clipped scenes (<85% of requested window)
    if (inter.width * inter.height) < 0.85 * (win.width * win.height):
        raise ValueError("Partial scene coverage (<85%)")
    arr = src.read(1, window=inter, masked=True).astype("float32").filled(np.nan)
    if not np.isfinite(arr).any():
        raise ValueError("Empty scene crop")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with rio.open(
        dst_path,
        "w",
        driver="GTiff",
        dtype="float32",
        count=1,
        width=arr.shape[1],
        height=arr.shape[0],
        nodata=np.nan,
        crs=src.crs,
        transform=src.window_transform(inter),
    ) as dst:
        dst.write(arr, 1)


def _search_best_item(
    catalog: Any,
    collection: str,
    bbox_wgs: List[float],
    date_range: str,
    query: Optional[Dict[str, Any]] = None,
    sort_cloud: bool = False,
    max_items: int = 15,
) -> Optional[Any]:
    kwargs: Dict[str, Any] = {
        "collections": [collection],
        "bbox": bbox_wgs,
        "datetime": date_range,
        "max_items": max_items,
    }
    if query:
        kwargs["query"] = query
    items = list(catalog.search(**kwargs).items())
    if not items:
        return None
    if sort_cloud:
        items.sort(key=lambda it: (it.properties.get("eo:cloud_cover", 100.0), it.id))
    else:
        items.sort(key=lambda it: it.properties.get("datetime", ""), reverse=True)
    return items[0]


def _download_asset(
    pc_mod: Any,
    item: Any,
    asset_key: str,
    dst_path: Path,
    utm_crs: str,
    utm_bbox: Tuple[float, float, float, float],
    existing_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Download a signed COG asset crop unless already cached with matching SHA-256."""
    if (
        existing_meta
        and dst_path.exists()
        and existing_meta.get("scene") == item.id
        and existing_meta.get("sha256") == sha256_file(dst_path)
    ):
        return existing_meta

    href = pc_mod.sign(item.assets[asset_key].href)
    with rio.Env(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        GDAL_HTTP_TIMEOUT=30,
        GDAL_HTTP_MAX_RETRY=2,
    ):
        with rio.open(href) as src:
            crop_raster_to_utm_bbox(src, dst_path, utm_crs, *utm_bbox)
            meta = {
                "scene": item.id,
                "collection": item.collection_id,
                "asset": asset_key,
                "datetime": item.properties.get("datetime"),
                "orbit_state": item.properties.get("sat:orbit_state"),
                "relative_orbit": item.properties.get("sat:relative_orbit"),
                "cloud_cover": item.properties.get("eo:cloud_cover"),
                "crs": str(src.crs),
                "spacing": list(src.res),
                "file": dst_path.name,
                "sha256": sha256_file(dst_path),
            }
    return meta


def acquire_multitemporal_region(
    out_dir: Path,
    utm_crs: str,
    utm_bbox: Tuple[float, float, float, float],
    years: Sequence[int] = (2024, 2025),
    s2_window: Tuple[str, str] = ("05-01", "09-30"),
    s1_window: Tuple[str, str] = ("05-01", "09-30"),
    ls_summer: Tuple[str, str] = ("05-15", "08-31"),
    ls_winter: Tuple[str, str] = ("01-01", "03-31"),
    pinned_scenes: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Acquire COP30 + multi-year S1 (asc & desc if present) + S2 (B04,B08,B11,B12,SCL) + Landsat (summer & winter)."""
    import planetary_computer as pc
    import pystac_client

    out_dir.mkdir(parents=True, exist_ok=True)
    index_path = out_dir / "index.json"
    existing = read_json(index_path) if index_path.exists() else {}
    index: Dict[str, Any] = dict(existing)
    pinned = pinned_scenes or {}

    west, south, east, north = transform_bounds(utm_crs, WGS, *utm_bbox)
    bbox_wgs = [west, south, east, north]
    catalog = pystac_client.Client.open(STAC_API)

    def fetch_item(collection: str, pin_key: str, date_range: str,
                   query: Optional[Dict[str, Any]] = None, sort_cloud: bool = False) -> Optional[Any]:
        if pin_key in pinned:
            items = list(catalog.search(collections=[collection], ids=[pinned[pin_key]]).items())
            if items:
                return items[0]
        return _search_best_item(catalog, collection, bbox_wgs, date_range, query=query, sort_cloud=sort_cloud)

    # 1. COP30 DEM (single static layer)
    if "cop30_data" not in index or not (out_dir / "cop30_data.tif").exists():
        dem_items = list(catalog.search(collections=["cop-dem-glo-30"], bbox=bbox_wgs, max_items=8).items())
        for dem_item in dem_items:
            try:
                index["cop30_data"] = _download_asset(
                    pc, dem_item, "data", out_dir / "cop30_data.tif", utm_crs, utm_bbox, index.get("cop30_data")
                )
                break
            except Exception:
                continue

    # 2. Multi-year optical, SAR, and thermal layers
    for yr in years:
        # Sentinel-1 RTC ascending & descending
        for orbit in ("ascending", "descending"):
            s1_item = fetch_item(
                "sentinel-1-rtc",
                f"s1_{orbit}_{yr}",
                f"{yr}-{s1_window[0]}/{yr}-{s1_window[1]}",
                query={"sat:orbit_state": {"eq": orbit}},
            )
            if s1_item is None:
                # Widen to full year before declaring orbit absent
                s1_item = fetch_item(
                    "sentinel-1-rtc",
                    f"s1_{orbit}_{yr}",
                    f"{yr}-01-01/{yr}-12-31",
                    query={"sat:orbit_state": {"eq": orbit}},
                )
            if s1_item is not None:
                for pol in ("vv", "vh"):
                    key = f"s1_{orbit}_{pol}_{yr}"
                    try:
                        index[key] = _download_asset(
                            pc, s1_item, pol, out_dir / f"{key}.tif", utm_crs, utm_bbox, index.get(key)
                        )
                    except Exception as exc:
                        print(f"  [warn] {key}: {exc}", flush=True)

        # Sentinel-2 L2A (B04, B08, B11, B12, SCL)
        s2_item = fetch_item(
            "sentinel-2-l2a",
            f"s2_{yr}",
            f"{yr}-{s2_window[0]}/{yr}-{s2_window[1]}",
            query={"eo:cloud_cover": {"lt": 15}},
            sort_cloud=True,
        )
        if s2_item is None:
            s2_item = fetch_item(
                "sentinel-2-l2a",
                f"s2_{yr}",
                f"{yr}-01-01/{yr}-12-31",
                query={"eo:cloud_cover": {"lt": 25}},
                sort_cloud=True,
            )
        if s2_item is not None:
            for band in ("B04", "B08", "B11", "B12", "SCL"):
                key = f"s2_{band}_{yr}"
                try:
                    index[key] = _download_asset(
                        pc, s2_item, band, out_dir / f"{key}.tif", utm_crs, utm_bbox, index.get(key)
                    )
                except Exception as exc:
                    print(f"  [warn] {key}: {exc}", flush=True)

        # Landsat-8/9 thermal (summer and winter)
        for season, (d0, d1) in (("summer", ls_summer), ("winter", ls_winter)):
            ls_item = fetch_item(
                "landsat-c2-l2",
                f"ls_{season}_{yr}",
                f"{yr}-{d0}/{yr}-{d1}",
                query={"eo:cloud_cover": {"lt": 20}, "platform": {"in": ["landsat-8", "landsat-9"]}},
                sort_cloud=True,
            )
            if ls_item is not None:
                for asset in ("lwir11", "qa_pixel"):
                    key = f"ls_{season}_{asset}_{yr}"
                    try:
                        index[key] = _download_asset(
                            pc, ls_item, asset, out_dir / f"{key}.tif", utm_crs, utm_bbox, index.get(key)
                        )
                    except Exception as exc:
                        print(f"  [warn] {key}: {exc}", flush=True)

    write_json(index_path, index)
    return index


def acquire_lulc_layers(
    out_dir: Path,
    utm_crs: str,
    utm_bbox: Tuple[float, float, float, float],
) -> Dict[str, Any]:
    """Acquire globally uniform 10 m ESA WorldCover 2021 v200 COG raster."""
    import planetary_computer as pc
    import pystac_client

    out_dir.mkdir(parents=True, exist_ok=True)
    index_path = out_dir / "index.json"
    index: Dict[str, Any] = read_json(index_path) if index_path.exists() else {}

    esa_path = out_dir / "esa_worldcover_2021.tif"
    if "esa_worldcover_2021" in index and esa_path.exists():
        return index

    west, south, east, north = transform_bounds(utm_crs, WGS, *utm_bbox)
    bbox_wgs = [west, south, east, north]
    catalog = pystac_client.Client.open(STAC_API)

    items = list(catalog.search(collections=["esa-worldcover"], bbox=bbox_wgs, max_items=6).items())
    items.sort(key=lambda it: ("2021" in it.id, it.id), reverse=True)
    for it in items:
        try:
            index["esa_worldcover_2021"] = _download_asset(
                pc, it, "map", esa_path, utm_crs, utm_bbox, index.get("esa_worldcover_2021")
            )
            break
        except Exception:
            continue

    write_json(index_path, index)
    return index


def extract_lulc_features(
    out_dir: Path,
    utm_crs: str,
    cx: float,
    cy: float,
    radius_m: float = 150.0,
) -> Dict[str, Any]:
    """Compute blind 10 m ESA WorldCover land-cover fractions inside radius_m around (cx, cy)."""
    out: Dict[str, Any] = {}
    ok_layers = 0

    def sample_classes(fname: str) -> Optional[np.ndarray]:
        p = out_dir / fname
        if not p.exists():
            return None
        with rio.open(p) as src:
            arr = src.read(1)
            vals, xs, ys = _raster_points(src, arr, utm_crs)
        dist = np.hypot(xs - cx, ys - cy)
        sel = vals[dist <= radius_m]
        sel = sel[np.isfinite(sel) & (sel > 0)]
        return sel if sel.size > 0 else None

    esa = sample_classes("esa_worldcover_2021.tif")
    if esa is not None:
        ok_layers += 1
        out["esa_built_frac"] = round(float(np.mean(esa == 50)), 4)
        out["esa_cropland_frac"] = round(float(np.mean(esa == 40)), 4)
        out["esa_water_frac"] = round(float(np.mean(esa == 80)), 4)

    io18 = sample_classes("io_lulc_2018.tif")
    if io18 is not None:
        ok_layers += 1
        out["io_built_2018_frac"] = round(float(np.mean(io18 == 7)), 4)

    io23 = sample_classes("io_lulc_2023.tif")
    if io23 is not None:
        ok_layers += 1
        out["io_built_2023_frac"] = round(float(np.mean(io23 == 7)), 4)
        out["io_crops_2023_frac"] = round(float(np.mean(io23 == 5)), 4)
        out["io_water_2023_frac"] = round(float(np.mean(io23 == 1)), 4)
        if "io_built_2018_frac" in out:
            out["io_built_growth_frac"] = round(out["io_built_2023_frac"] - out["io_built_2018_frac"], 4)

    out["lulc_status"] = "live_ok" if ok_layers >= 1 else "missing"
    return out


def _raster_points(src: rio.DatasetReader, arr: np.ndarray, utm_crs: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    rows, cols = np.indices(arr.shape)
    xs, ys = src.transform * (cols.ravel() + 0.5, rows.ravel() + 0.5)
    if str(src.crs) != utm_crs:
        xs, ys = transform(src.crs, utm_crs, xs, ys)
    return arr.ravel().astype(np.float64), np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64)


def _load_masked_s2(out_dir: Path, band_key: str, scl_key: str) -> Tuple[rio.DatasetReader, np.ndarray]:
    src = rio.open(out_dir / f"{band_key}.tif")
    arr = src.read(1).astype(np.float64)
    with rio.open(out_dir / f"{scl_key}.tif") as mask_src:
        flags = np.full(arr.shape, np.nan, dtype="float32")
        reproject(
            rio.band(mask_src, 1),
            flags,
            dst_transform=src.transform,
            dst_crs=src.crs,
            dst_nodata=np.nan,
            resampling=Resampling.nearest,
        )
    # Keep vegetation (4), bare soil/not-vegetated (5), water (6) if needed; for arid/general exclude cloud/shadow
    arr[~np.isin(flags, [4, 5])] = np.nan
    arr[arr <= 0] = np.nan
    return src, arr


def _load_masked_landsat_kelvin(out_dir: Path, lwir_key: str, qa_key: str) -> Tuple[rio.DatasetReader, np.ndarray]:
    src = rio.open(out_dir / f"{lwir_key}.tif")
    arr = src.read(1).astype(np.float64)
    with rio.open(out_dir / f"{qa_key}.tif") as mask_src:
        flags = np.full(arr.shape, np.nan, dtype="float32")
        reproject(
            rio.band(mask_src, 1),
            flags,
            dst_transform=src.transform,
            dst_crs=src.crs,
            dst_nodata=np.nan,
            resampling=Resampling.nearest,
        )
    bad = ~np.isfinite(flags) | ((np.nan_to_num(flags).astype(int) & 63) != 0)
    arr[bad | (arr <= 0)] = np.nan
    arr = arr * 0.00341802 + 149.0
    return src, arr


def _safe_db(linear: np.ndarray) -> np.ndarray:
    out = np.full_like(linear, np.nan, dtype=np.float64)
    valid = np.isfinite(linear) & (linear > 1e-6)
    out[valid] = 10.0 * np.log10(linear[valid])
    return out


def extract_layers_for_year(
    out_dir: Path,
    index: Dict[str, Any],
    utm_crs: str,
    year: int,
) -> Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Load and derive physically calibrated layers for a single year."""
    layers: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}

    # 1. COP30 DEM + slope + ascending look-facing component
    if "cop30_data" in index and (out_dir / "cop30_data.tif").exists():
        with rio.open(out_dir / "cop30_data.tif") as src:
            dem = src.read(1).astype(np.float64)
            layers["relief"] = _raster_points(src, dem, utm_crs)
            # Compute approximate pixel spacing in meters for gradient
            px_y = abs(src.res[1]) * (110852.0 if src.crs.is_geographic else 1.0)
            mid_lat = 0.5 * (src.bounds.bottom + src.bounds.top) if src.crs.is_geographic else 30.0
            px_x = abs(src.res[0]) * (111320.0 * math.cos(math.radians(mid_lat)) if src.crs.is_geographic else 1.0)
            dz_dy, dz_dx = np.gradient(dem, px_y, px_x)
            # Note: image row increases southward, so north gradient is -dz_dy
            dz_dnorth = -dz_dy
            slope_rad = np.arctan(np.hypot(dz_dx, dz_dnorth))
            layers["slope_deg"] = _raster_points(src, np.degrees(slope_rad), utm_crs)
            # Component of terrain slope facing Sentinel-1 ascending radar beam (az ~78 deg ENE)
            # Radar looks toward ENE (unit vector [sin 78, cos 78]), so a slope facing WSW
            # (uphill toward ENE, positive projection along look vector) brightens backscatter.
            az = math.radians(S1_LOOK_AZIMUTH_DEG["ascending"])
            look_facing = dz_dx * math.sin(az) + dz_dnorth * math.cos(az)
            layers["look_facing"] = _raster_points(src, look_facing, utm_crs)

    # 2. Sentinel-1 RTC in dB (ascending + descending if present) + VH/VV depolarization
    for orbit in ("ascending", "descending"):
        vv_k = f"s1_{orbit}_vv_{year}"
        vh_k = f"s1_{orbit}_vh_{year}"
        if vv_k in index and vh_k in index and (out_dir / f"{vv_k}.tif").exists() and (out_dir / f"{vh_k}.tif").exists():
            with rio.open(out_dir / f"{vv_k}.tif") as src_vv, rio.open(out_dir / f"{vh_k}.tif") as src_vh:
                vv_lin = src_vv.read(1).astype(np.float64)
                vh_lin = src_vh.read(1).astype(np.float64)
                vv_db = _safe_db(vv_lin)
                vh_db = _safe_db(vh_lin)
                vh_vv = vh_db - vv_db
                prefix = "sar_asc" if orbit == "ascending" else "sar_desc"
                layers[f"{prefix}_vv_db"] = _raster_points(src_vv, vv_db, utm_crs)
                layers[f"{prefix}_vh_db"] = _raster_points(src_vh, vh_db, utm_crs)
                layers[f"{prefix}_vh_vv_db"] = _raster_points(src_vv, vh_vv, utm_crs)

    # 3. Sentinel-2 L2A (B08, B11, B12, NDVI, B11/B12 mineral ratio)
    scl_k = f"s2_SCL_{year}"
    if scl_k in index and (out_dir / f"{scl_k}.tif").exists():
        loaded_s2: Dict[str, Tuple[rio.DatasetReader, np.ndarray]] = {}
        try:
            for band in ("B04", "B08", "B11", "B12"):
                bk = f"s2_{band}_{year}"
                if bk in index and (out_dir / f"{bk}.tif").exists():
                    loaded_s2[band] = _load_masked_s2(out_dir, bk, scl_k)
            for band in ("B08", "B11", "B12"):
                if band in loaded_s2:
                    src, arr = loaded_s2[band]
                    layers[band] = _raster_points(src, arr, utm_crs)
            if "B08" in loaded_s2 and "B04" in loaded_s2:
                src8, b08 = loaded_s2["B08"]
                _, b04 = loaded_s2["B04"]
                if b08.shape == b04.shape:
                    denom = b08 + b04
                    ndvi = np.where(np.isfinite(denom) & (denom > 0), (b08 - b04) / denom, np.nan)
                    layers["ndvi"] = _raster_points(src8, ndvi, utm_crs)
            if "B11" in loaded_s2 and "B12" in loaded_s2:
                src11, b11 = loaded_s2["B11"]
                _, b12 = loaded_s2["B12"]
                if b11.shape == b12.shape:
                    ratio = np.where(np.isfinite(b12) & (b12 > 0), b11 / b12, np.nan)
                    layers["swir_ratio"] = _raster_points(src11, ratio, utm_crs)
        finally:
            for src, _ in loaded_s2.values():
                src.close()

    # 4. Landsat-8/9 thermal (summer and winter in Kelvin)
    for season in ("summer", "winter"):
        lk = f"ls_{season}_lwir11_{year}"
        qk = f"ls_{season}_qa_pixel_{year}"
        if lk in index and qk in index and (out_dir / f"{lk}.tif").exists() and (out_dir / f"{qk}.tif").exists():
            src, arr = _load_masked_landsat_kelvin(out_dir, lk, qk)
            try:
                layers[f"lwir_{season}"] = _raster_points(src, arr, utm_crs)
            finally:
                src.close()

    return layers


def local_contrast(
    values: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    points: np.ndarray,
    radius: float = 60.0,
    plane: bool = False,
    min_pixels: int = 9,
    min_coverage: float = 0.80,
) -> np.ndarray:
    """Compute local disk (<= R) minus annulus (R..2R) robust contrast at each query point."""
    xy = np.column_stack((xs, ys))
    tree = cKDTree(xy)
    out = np.full(len(points), np.nan, dtype=np.float64)
    r2 = radius * radius

    for i, center in enumerate(points):
        ids = tree.query_ball_point(center, 2.0 * radius)
        if not ids:
            continue
        delta = xy[ids] - center
        inside = np.sum(delta * delta, axis=1) <= r2
        z = values[ids]
        valid = np.isfinite(z)
        ok_in = int(np.sum(valid & inside))
        tot_in = int(np.sum(inside))
        ok_out = int(np.sum(valid & ~inside))
        tot_out = int(np.sum(~inside))
        if (
            tot_in == 0
            or tot_out == 0
            or ok_in < max(min_pixels, min_coverage * tot_in)
            or ok_out < max(min_pixels, min_coverage * tot_out)
        ):
            continue
        if plane:
            design = np.column_stack((delta, np.ones(len(z))))
            ring = valid & ~inside
            fit = np.linalg.lstsq(design[ring], z[ring], rcond=None)[0]
            out[i] = float(np.median((z - design @ fit)[valid & inside]))
        else:
            out[i] = float(np.median(z[valid & inside]) - np.median(z[valid & ~inside]))
    return out


def local_disk_median(
    values: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    points: np.ndarray,
    radius: float = 60.0,
    min_pixels: int = 5,
) -> np.ndarray:
    """Compute median value inside disk <= radius (for diagnostic fields like slope_deg)."""
    xy = np.column_stack((xs, ys))
    tree = cKDTree(xy)
    out = np.full(len(points), np.nan, dtype=np.float64)
    for i, center in enumerate(points):
        ids = tree.query_ball_point(center, radius)
        if not ids:
            continue
        z = values[ids]
        valid = z[np.isfinite(z)]
        if len(valid) >= min_pixels:
            out[i] = float(np.median(valid))
    return out


def measure_points_for_year(
    layers: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray]],
    points: np.ndarray,
    radius: float = 60.0,
    thermal_radius: float = 90.0,
) -> Dict[str, np.ndarray]:
    """Evaluate all derived layers at query UTM coordinates."""
    measured: Dict[str, np.ndarray] = {}
    for name, (vals, xs, ys) in layers.items():
        if name == "relief":
            measured[name] = local_contrast(vals, xs, ys, points, radius=max(radius, 60.0), plane=True, min_pixels=5)
        elif name in ("slope_deg", "look_facing"):
            measured[name] = local_disk_median(vals, xs, ys, points, radius=max(radius, 60.0), min_pixels=4)
        elif name.startswith("lwir_"):
            measured[name] = local_contrast(vals, xs, ys, points, radius=thermal_radius, plane=False, min_pixels=6)
        else:
            measured[name] = local_contrast(vals, xs, ys, points, radius=radius, plane=False, min_pixels=9)
            if name == "ndvi":
                measured["ndvi_core"] = local_disk_median(vals, xs, ys, points, radius=radius, min_pixels=5)

    # Derived seasonal thermal inertia contrast (summer contrast minus winter contrast)
    if "lwir_summer" in measured and "lwir_winter" in measured:
        measured["lwir_seasonal_delta"] = measured["lwir_summer"] - measured["lwir_winter"]

    # Orbit-fused SAR features if both ascending and descending exist
    if "sar_asc_vv_db" in measured and "sar_desc_vv_db" in measured:
        asc_vv = measured["sar_asc_vv_db"]
        desc_vv = measured["sar_desc_vv_db"]
        same_sign = np.sign(asc_vv) == np.sign(desc_vv)
        measured["sar_dual_vv_db"] = np.where(
            same_sign, np.sign(asc_vv) * np.minimum(np.abs(asc_vv), np.abs(desc_vv)), 0.0
        )
        missing = ~np.isfinite(asc_vv) | ~np.isfinite(desc_vv)
        measured["sar_dual_vv_db"][missing] = np.nan
        measured["sar_orbit_agreement"] = np.where(missing, np.nan, same_sign.astype(np.float64))
    if "sar_asc_vh_vv_db" in measured and "sar_desc_vh_vv_db" in measured:
        measured["sar_dual_vh_vv_db"] = 0.5 * (measured["sar_asc_vh_vv_db"] + measured["sar_desc_vh_vv_db"])

    # Slope-detrended SAR ascending VV residual (suppresses single-orbit escarpment brightening)
    if "sar_asc_vv_db" in measured and "look_facing" in measured:
        vv = measured["sar_asc_vv_db"]
        lf = measured["look_facing"]
        ok = np.isfinite(vv) & np.isfinite(lf)
        if np.sum(ok) >= 10:
            X = np.column_stack((lf[ok], np.ones(np.sum(ok))))
            coef = np.linalg.lstsq(X, vv[ok], rcond=None)[0]
            resid = np.full_like(vv, np.nan)
            resid[ok] = vv[ok] - (coef[0] * lf[ok] + coef[1])
            measured["sar_asc_vv_slope_corr_db"] = resid
        else:
            measured["sar_asc_vv_slope_corr_db"] = vv.copy()

    return measured


class RobustCalibratedScorer:
    """Sign-agnostic, covariance-adjusted robust anomaly scorer.

    Standardizes features via median & MAD (1.4826 * MAD) on calibration data,
    applies a ridge-regularized inverse covariance (Mahalanobis distance),
    and combines multi-year runs using inter-annual sign agreement.
    """

    def __init__(self, feature_names: Sequence[str], ridge: float = 0.25, clip_z: float = 8.0):
        self.feature_names = list(feature_names)
        self.ridge = float(ridge)
        self.clip_z = float(clip_z)
        self.medians_: Dict[str, float] = {}
        self.scales_: Dict[str, float] = {}
        self.inv_cov_: Optional[np.ndarray] = None

    def _matrix(self, feature_map: Dict[str, np.ndarray]) -> np.ndarray:
        cols = [np.asarray(feature_map[k], dtype=np.float64) for k in self.feature_names]
        return np.column_stack(cols)

    def fit(self, feature_map: Dict[str, np.ndarray]) -> "RobustCalibratedScorer":
        X = self._matrix(feature_map)
        Z = np.full_like(X, np.nan)
        for j, name in enumerate(self.feature_names):
            col = X[:, j]
            ok = col[np.isfinite(col)]
            if len(ok) < 3:
                med, scale = 0.0, 1.0
            else:
                med = float(np.median(ok))
                mad = float(np.median(np.abs(ok - med)))
                scale = 1.4826 * mad
                if not np.isfinite(scale) or scale <= 1e-9:
                    scale = float(np.std(ok)) if np.std(ok) > 1e-9 else 1.0
            self.medians_[name] = med
            self.scales_[name] = scale
            Z[:, j] = np.clip((col - med) / scale, -self.clip_z, self.clip_z)

        # Compute regularized correlation/covariance on finite rows (impute missing with 0 in Z-space)
        Z_imp = np.where(np.isfinite(Z), Z, 0.0)
        n, p = Z_imp.shape
        if n > 2 and p > 1:
            cov = np.cov(Z_imp, rowvar=False)
            if cov.ndim == 0:
                cov = np.array([[float(cov)]])
            # Normalize diagonal to keep Mahalanobis well-conditioned
            cov_reg = (1.0 - self.ridge) * cov + self.ridge * np.eye(p)
            self.inv_cov_ = np.linalg.pinv(cov_reg)
        else:
            self.inv_cov_ = np.eye(p)
        return self

    def transform_z(self, feature_map: Dict[str, np.ndarray]) -> np.ndarray:
        X = self._matrix(feature_map)
        Z = np.full_like(X, np.nan)
        for j, name in enumerate(self.feature_names):
            Z[:, j] = np.clip((X[:, j] - self.medians_[name]) / self.scales_[name], -self.clip_z, self.clip_z)
        return Z

    def score_single_year(self, feature_map: Dict[str, np.ndarray], min_valid_fraction: float = 0.5) -> np.ndarray:
        """Return dimension-normalized robust Mahalanobis distance per row."""
        if self.inv_cov_ is None:
            raise RuntimeError("Scorer must be fit() before scoring")
        Z = self.transform_z(feature_map)
        n, p = Z.shape
        out = np.full(n, np.nan, dtype=np.float64)
        for i in range(n):
            valid = np.isfinite(Z[i])
            k = int(np.sum(valid))
            if k < max(1, int(math.ceil(p * min_valid_fraction))):
                continue
            zi = np.where(valid, Z[i], 0.0)
            d2 = float(zi @ self.inv_cov_ @ zi)
            out[i] = math.sqrt(max(0.0, d2) / k)
        return out

    def score_multitemporal(
        self,
        features_y1: Dict[str, np.ndarray],
        features_y2: Dict[str, np.ndarray],
        min_valid_fraction: float = 0.5,
    ) -> Dict[str, np.ndarray]:
        """Compute sign-agnostic persistent multivariate score across two years."""
        d1 = self.score_single_year(features_y1, min_valid_fraction=min_valid_fraction)
        d2 = self.score_single_year(features_y2, min_valid_fraction=min_valid_fraction)
        z1 = self.transform_z(features_y1)
        z2 = self.transform_z(features_y2)

        both_ok = np.isfinite(z1) & np.isfinite(z2)
        same_sign = both_ok & (np.sign(z1) == np.sign(z2))
        n_both = np.sum(both_ok, axis=1)
        sign_agreement = np.where(n_both > 0, np.sum(same_sign, axis=1) / np.maximum(n_both, 1), np.nan)

        # Persistent score: minimum multivariate anomaly across both years weighted by sign persistence
        persistent = np.minimum(d1, d2) * sign_agreement
        return {
            "mahal_y1": d1,
            "mahal_y2": d2,
            "sign_agreement": sign_agreement,
            "persistent_score": persistent,
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feature_names": self.feature_names,
            "ridge": self.ridge,
            "clip_z": self.clip_z,
            "medians": self.medians_,
            "scales": self.scales_,
            "inv_cov": self.inv_cov_.tolist() if self.inv_cov_ is not None else None,
        }


def compute_binary_metrics(
    y_true: Sequence[int],
    scores: Sequence[float],
    threshold: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute ROC-AUC, PR-AUC, sensitivity, specificity, FPR, precision, and F1."""
    yt = np.asarray(y_true, dtype=int)
    sc = np.asarray(scores, dtype=np.float64)
    ok = np.isfinite(sc)
    yt, sc = yt[ok], sc[ok]
    n_pos = int(np.sum(yt == 1))
    n_neg = int(np.sum(yt == 0))
    if n_pos == 0 or n_neg == 0:
        raise ValueError("Both positive and negative classes are required")

    # Exact ROC-AUC via pairwise concordance (handles ties properly with 0.5)
    pos_scores = sc[yt == 1]
    neg_scores = sc[yt == 0]
    diff = pos_scores[:, None] - neg_scores[None, :]
    roc_auc = float(np.mean((diff > 0).astype(float) + 0.5 * (diff == 0).astype(float)))

    # Average precision (PR-AUC)
    order = np.argsort(-sc)
    yt_sorted = yt[order]
    tp_cum = np.cumsum(yt_sorted == 1)
    prec_at_k = tp_cum / np.arange(1, len(yt_sorted) + 1)
    pr_auc = float(np.sum(prec_at_k[yt_sorted == 1]) / n_pos)

    # Optimal threshold maximizing Youden's J (ties broken by higher F1)
    cand_thresholds = np.unique(sc)
    best_thr = float(cand_thresholds[0])
    best_key = (-1.0, -1.0)
    if threshold is None:
        for t in cand_thresholds:
            pred = (sc >= t).astype(int)
            tp = int(np.sum((pred == 1) & (yt == 1)))
            fn = int(np.sum((pred == 0) & (yt == 1)))
            fp = int(np.sum((pred == 1) & (yt == 0)))
            tn = int(np.sum((pred == 0) & (yt == 0)))
            tpr = tp / n_pos
            fpr = fp / n_neg
            prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
            f1 = (2 * prec * tpr / (prec + tpr)) if (prec + tpr) > 0 else 0.0
            key = (tpr - fpr, f1)
            if key > best_key:
                best_key = key
                best_thr = float(t)
        thr = best_thr
    else:
        thr = float(threshold)

    pred = (sc >= thr).astype(int)
    tp = int(np.sum((pred == 1) & (yt == 1)))
    fn = int(np.sum((pred == 0) & (yt == 1)))
    fp = int(np.sum((pred == 1) & (yt == 0)))
    tn = int(np.sum((pred == 0) & (yt == 0)))
    sensitivity = tp / n_pos
    specificity = tn / n_neg
    fpr = fp / n_neg
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    f1 = (2 * precision * sensitivity / (precision + sensitivity)) if (precision + sensitivity) > 0 else 0.0

    return {
        "n_samples": int(len(yt)),
        "n_pos": n_pos,
        "n_neg": n_neg,
        "roc_auc": round(roc_auc, 4),
        "pr_auc": round(pr_auc, 4),
        "threshold": round(thr, 4),
        "sensitivity": round(sensitivity, 4),
        "specificity": round(specificity, 4),
        "fpr": round(fpr, 4),
        "precision": round(precision, 4),
        "f1": round(f1, 4),
        "confusion": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
    }
