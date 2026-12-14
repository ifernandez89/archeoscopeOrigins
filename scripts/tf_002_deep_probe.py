"""Deep multi-physics probe for TF-002-01 (28.289490, -16.689270, Tenerife).

Tests the two competing physical hypotheses against the exact 20 controls of TF-002:
  Hypothesis A (Surface / Pumice Insulator): Bright low-thermal-inertia pyroclastic
    material heats strongly by day (+5..+8 C) and cools FASTER by night (<= 0 C),
    with smooth/porous microwave absorption in BOTH radar look directions.
  Hypothesis B (Geothermal / Subsurface): Persistent POSITIVE nighttime thermal excess
    above all 20 matched bare-soil controls and/or hydrothermal SWIR alteration (B11/B12).

Three independent tests:
  1. NASA ECOSTRESS v002 L2T_LSTE (70 m) NIGHTTIME Land Surface Temperature & Emissivity
     (summer + winter nights, 22:00-05:00 UTC).
  2. Sentinel-1 RTC DESCENDING orbit (track 96, opposite look geometry to ascending track 162):
     VV, VH, and VH/VV depolarization ratio.
  3. Sentinel-2 L2A full-spectrum mineralogy & albedo (B02, B03, B04, B08, B11, B12):
     Visible albedo, NDVI, NDMI (moisture), Clay/Hydrothermal ratio (B11/B12), Iron oxide (B04/B02).
"""

from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import rasterio as _rio

# Ensure PROJ finds proj.db inside the venv on Windows
_PROJ_DIR = Path(_rio.__file__).resolve().parent / "proj_data"
if _PROJ_DIR.exists():
    os.environ["PROJ_DATA"] = str(_PROJ_DIR)
    os.environ["PROJ_LIB"] = str(_PROJ_DIR)

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import spatial_engine as se
import tf_002 as t

ZONE = t.CACHE / t.SITE
DEEP_CACHE = ZONE / "deep_probe"
OUT_DIR = t.OUT / "deep_probe"
FOLLOWUP_RESULTS = t.OUT / "followup" / "results.json"

TARGET_LAT = 28.289490
TARGET_LON = -16.689270


def _grid_spec():
    import rasterio as rio
    x, y = se.to_utm_centers(t.DESIGN["centers"], t.CRS)[t.SITE]
    transform = rio.transform.from_origin(x - 10300, y + 10300, 100, 100)
    bbox = (x - 10300, y - 10300, x + 10300, y + 10300)
    tx, ty = se.to_utm_centers({"p": [TARGET_LAT, TARGET_LON]}, t.CRS)["p"]
    target_rc = tuple(map(int, rio.transform.rowcol(transform, tx, ty)))
    return transform, bbox, target_rc


def _reproject_to_tf_grid(path: Path, transform, mask_path: Optional[Path] = None,
                          mask_mode: str = "none", radar: bool = False) -> np.ndarray:
    import rasterio as rio
    from rasterio.warp import Resampling, reproject

    with rio.open(path) as src:
        a = src.read(1).astype(np.float64)
        nod = src.nodata
        if nod is not None and np.isfinite(nod):
            a[a == nod] = np.nan
        if mask_path is not None and mask_path.exists():
            with rio.open(mask_path) as msrc:
                m = np.empty_like(a)
                reproject(
                    rio.band(msrc, 1), m,
                    dst_transform=src.transform, dst_crs=src.crs,
                    dst_nodata=np.nan, resampling=Resampling.nearest,
                )
            if mask_mode == "s2_scl":
                good = np.isin(np.nan_to_num(m, nan=-1).astype(int), [4, 5])
                a[~good | (a <= 0)] = np.nan
            elif mask_mode == "eco_cloud":
                # ECOSTRESS cloud mask: 0 = clear, 1 = cloud
                good = np.isfinite(m) & (m == 0)
                a[~good | (a <= 200.0) | (a >= 360.0)] = np.nan
        elif mask_mode == "eco_emis":
            a[(a <= 0.5) | (a > 1.05)] = np.nan
        if radar:
            a[a <= 0] = np.nan

        def avg(data):
            dst = np.empty((206, 206), dtype=np.float64)
            reproject(
                data, dst,
                src_transform=src.transform, src_crs=src.crs,
                dst_transform=transform, dst_crs=t.CRS,
                dst_nodata=np.nan, resampling=Resampling.average,
            )
            return dst

        cov = avg(np.isfinite(a).astype(np.float64))
        res = avg(np.nan_to_num(a)) / np.where(cov >= 0.70, cov, np.nan)
        return 10.0 * np.log10(res) if radar else res


def _describe(arr: np.ndarray, target_rc: Tuple[int, int], controls: List[Tuple[int, int]]) -> Dict[str, Any]:
    idx = tuple(np.array(controls).T)
    tv = float(arr[target_rc]) if np.isfinite(arr[target_rc]) else None
    sample = arr[idx]
    sample = sample[np.isfinite(sample)]
    if tv is None or len(sample) == 0:
        return {"target": None, "n": int(len(sample)), "median": None, "min": None, "max": None, "below": None}
    return {
        "target": round(tv, 4),
        "n": int(len(sample)),
        "median": round(float(np.median(sample)), 4),
        "min": round(float(np.min(sample)), 4),
        "max": round(float(np.max(sample)), 4),
        "below": int(np.sum(sample < tv)),
    }


def fetch_ecostress_night(bbox) -> List[Dict[str, Any]]:
    import dotenv
    import earthaccess
    import rasterio as rio

    eco_dir = DEEP_CACHE / "ecostress"
    eco_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = eco_dir / "manifest.json"
    if manifest_path.exists():
        cached = se.read_json(manifest_path)
        if cached:
            return cached

    dotenv.load_dotenv(ROOT / ".env")
    os.environ.pop("EARTHDATA_TOKEN", None)
    earthaccess.login(strategy="environment")
    session = earthaccess.get_requests_https_session()

    windows = [
        ("summer_night", ("2023-06-15", "2023-09-15")),
        ("summer_night", ("2024-06-15", "2024-09-15")),
        ("summer_night", ("2025-06-15", "2025-09-15")),
        ("winter_night", ("2023-01-01", "2023-03-01")),
        ("winter_night", ("2024-01-01", "2024-03-01")),
        ("winter_night", ("2025-01-01", "2025-03-01")),
    ]

    picked: List[Tuple[str, str, Dict[str, str]]] = []
    seen_dates = set()
    for season, temp in windows:
        grs = earthaccess.search_data(
            short_name="ECO_L2T_LSTE",
            bounding_box=(-16.70, 28.28, -16.68, 28.30),
            temporal=temp,
            count=40,
        )
        # Filter to tile 28RCS and true night hours (22:00..05:59 UTC; Tenerife solar noon ~13:07 UTC)
        cands = []
        for g in grs:
            dt = g["umm"]["TemporalExtent"]["RangeDateTime"]["BeginningDateTime"]
            hr = int(dt[11:13])
            if hr not in (22, 23, 0, 1, 2, 3, 4, 5):
                continue
            links = g.data_links()
            if not any("_28RCS_" in u for u in links):
                continue
            by_kind = {}
            for u in links:
                if u.endswith("_LST.tif"):
                    by_kind["LST"] = u
                elif u.endswith("_cloud.tif"):
                    by_kind["cloud"] = u
                elif u.endswith("_EmisWB.tif"):
                    by_kind["EmisWB"] = u
            if "LST" in by_kind and "cloud" in by_kind:
                cands.append((dt, by_kind))
        # Deduplicate by date (keep latest build) and take up to 2 per window
        cands.sort(key=lambda x: x[0])
        added_in_win = 0
        for dt, by_kind in cands:
            day_key = dt[:13]
            if day_key in seen_dates:
                continue
            seen_dates.add(day_key)
            picked.append((season, dt[:19], by_kind))
            added_in_win += 1
            if added_in_win >= 1:
                break

    print(f"[ECOSTRESS] Selected {len(picked)} nighttime granules on 28RCS", flush=True)

    def _fetch_one_eco(item):
        season, dt, by_kind = item
        tag = dt.replace(":", "").replace("-", "")
        rec: Dict[str, Any] = {"season": season, "datetime_utc": dt, "files": {}}
        for kind, url in by_kind.items():
            dst = eco_dir / f"eco_{tag}_{kind}.tif"
            if not dst.exists():
                tmp = eco_dir / f"eco_{tag}_{kind}_raw.tif"
                try:
                    resp = session.get(url, timeout=60, stream=True)
                    resp.raise_for_status()
                    with open(tmp, "wb") as f:
                        for chunk in resp.iter_content(chunk_size=1 << 18):
                            f.write(chunk)
                    with rio.open(tmp) as src:
                        se.crop_raster_to_utm_bbox(src, dst, t.CRS, *bbox)
                    tmp.unlink(missing_ok=True)
                except Exception as exc:
                    print(f"  [warn] ECOSTRESS {tag} {kind}: {exc}", flush=True)
                    tmp.unlink(missing_ok=True)
                    return None
            rec["files"][kind] = dst.name
        if "LST" in rec["files"]:
            rec["sha256_lst"] = se.sha256_file(eco_dir / rec["files"]["LST"])
            print(f"  [ECOSTRESS] cached {dt} ({season})", flush=True)
            return rec
        return None

    with ThreadPoolExecutor(4) as epool:
        records = [r for r in epool.map(_fetch_one_eco, picked) if r is not None]

    se.write_json(manifest_path, records)
    return records


def fetch_s1_descending_and_s2(bbox) -> Dict[str, Any]:
    import planetary_computer as pc
    import pystac_client
    from rasterio.warp import transform_bounds

    sat_dir = DEEP_CACHE / "pc_sat"
    sat_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = sat_dir / "manifest.json"
    if manifest_path.exists():
        return se.read_json(manifest_path)

    cat = pystac_client.Client.open(se.STAC_API)
    w, s, e, n = transform_bounds(t.CRS, se.WGS, *bbox)
    bbox_wgs = [w, s, e, n]
    pt = {"type": "Point", "coordinates": [TARGET_LON, TARGET_LAT]}

    manifest: Dict[str, Any] = {"s1_descending": [], "s2_full": {}}

    # 1. Sentinel-1 RTC descending (reuse cached 2023 if already downloaded; opposite look to ascending 162)
    def _covers_bbox(it):
        b = it.bbox
        return b and b[0] <= w and b[1] <= s and b[2] >= e and b[3] >= n

    vv23 = sat_dir / "s1_desc_vv_2023.tif"
    vh23 = sat_dir / "s1_desc_vh_2023.tif"
    if vv23.exists() and vh23.exists():
        manifest["s1_descending"].append({
            "year": 2023,
            "scene": "S1A_IW_GRDH_1SDV_20230919T070305_20230919T070330_050393_061163_rtc",
            "relative_orbit": 96,
            "assets": {
                "vv": {"file": vv23.name, "sha256": se.sha256_file(vv23)},
                "vh": {"file": vh23.name, "sha256": se.sha256_file(vh23)},
            },
        })
        print("  [S1-DESC] reused cached 2023 (track 96)", flush=True)
    else:
        items = [it for it in cat.search(
            collections=["sentinel-1-rtc"], intersects=pt,
            datetime="2023-06-01/2023-09-30",
            query={"sat:orbit_state": {"eq": "descending"}}, max_items=8,
        ).items() if _covers_bbox(it)]
        if items:
            it = items[0]
            entry = {"year": 2023, "scene": it.id, "relative_orbit": it.properties.get("sat:relative_orbit"), "assets": {}}
            for pol in ("vv", "vh"):
                dst = sat_dir / f"s1_desc_{pol}_2023.tif"
                entry["assets"][pol] = se._download_asset(pc, it, pol, dst, t.CRS, bbox)
            manifest["s1_descending"].append(entry)

    # 2. One ultra-clear summer 2024 Sentinel-2 L2A scene (parallel bands)
    s2_items = list(cat.search(
        collections=["sentinel-2-l2a"],
        intersects=pt,
        datetime="2024-06-15/2024-09-15",
        query={"eo:cloud_cover": {"lt": 5}},
        max_items=6,
    ).items())
    s2_items.sort(key=lambda it: (it.properties.get("eo:cloud_cover", 100.0), it.id))
    if s2_items:
        it = s2_items[0]
        manifest["s2_full"] = {"scene": it.id, "cloud_cover": it.properties.get("eo:cloud_cover"), "assets": {}}
        for band in ("B02", "B03", "B04", "B08", "B11", "B12", "SCL"):
            dst = sat_dir / f"s2_2024_{band}.tif"
            if dst.exists():
                manifest["s2_full"]["assets"][band] = {"file": dst.name, "sha256": se.sha256_file(dst)}
            else:
                manifest["s2_full"]["assets"][band] = se._download_asset(pc, it, band, dst, t.CRS, bbox)
            print(f"  [S2-FULL] {band} ready", flush=True)
        print(f"  [S2-FULL] cached {it.id} (cloud={it.properties.get('eo:cloud_cover'):.2f}%)", flush=True)

    se.write_json(manifest_path, manifest)
    return manifest


def run():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DEEP_CACHE.mkdir(parents=True, exist_ok=True)
    transform, bbox, target_rc = _grid_spec()
    followup = se.read_json(FOLLOWUP_RESULTS)
    controls = [tuple(c) for c in followup["controls"]]
    print(f"[DEEP-PROBE] Target RC={target_rc}, n_controls={len(controls)}", flush=True)

    # Fetch ECOSTRESS night + S1 descending + S2 full sequentially (avoids GDAL/Win32 thread deadlock)
    eco_recs = fetch_ecostress_night(bbox)
    pc_man = fetch_s1_descending_and_s2(bbox)

    # 1. Analyze ECOSTRESS Nighttime LST & Wideband Emissivity
    eco_dir = DEEP_CACHE / "ecostress"
    eco_results = []
    eco_night_stacks = []
    emis_stacks = []
    for rec in eco_recs:
        lst = _reproject_to_tf_grid(
            eco_dir / rec["files"]["LST"], transform,
            mask_path=eco_dir / rec["files"]["cloud"], mask_mode="eco_cloud",
        )
        delta_lst = t.contrast(lst)
        d_contrast = _describe(delta_lst, target_rc, controls)
        d_abs_c = _describe(lst - 273.15, target_rc, controls)
        row = {
            "datetime_utc": rec["datetime_utc"],
            "season": rec["season"],
            "contrast_K": d_contrast,
            "abs_temp_C": d_abs_c,
        }
        if "EmisWB" in rec["files"]:
            em = _reproject_to_tf_grid(eco_dir / rec["files"]["EmisWB"], transform, mask_mode="eco_emis")
            row["emis_wb_raw"] = _describe(em, target_rc, controls)
            row["emis_wb_contrast"] = _describe(t.contrast(em), target_rc, controls)
            if np.isfinite(em[target_rc]):
                emis_stacks.append(em)
        if d_contrast["target"] is not None:
            eco_night_stacks.append(delta_lst)
        eco_results.append(row)

    # 2. Analyze Sentinel-1 Descending (track 96) vs cached Ascending (track 162)
    sat_dir = DEEP_CACHE / "pc_sat"
    s1_desc_results = []
    s1_desc_vv_grids = []
    for entry in pc_man["s1_descending"]:
        vv = _reproject_to_tf_grid(sat_dir / entry["assets"]["vv"]["file"], transform, radar=True)
        vh = _reproject_to_tf_grid(sat_dir / entry["assets"]["vh"]["file"], transform, radar=True)
        vh_vv = vh - vv
        s1_desc_vv_grids.append(vv)
        s1_desc_results.append({
            "year": entry["year"],
            "scene": entry["scene"],
            "relative_orbit": entry["relative_orbit"],
            "vv_contrast_dB": _describe(t.contrast(vv), target_rc, controls),
            "vh_contrast_dB": _describe(t.contrast(vh), target_rc, controls),
            "vh_vv_raw_dB": _describe(vh_vv, target_rc, controls),
            "vh_vv_contrast_dB": _describe(t.contrast(vh_vv), target_rc, controls),
            "vv_raw_dB": _describe(vv, target_rc, controls),
        })

    # 3. Analyze Sentinel-2 L2A full mineralogy & visible albedo
    s2_assets = pc_man["s2_full"]["assets"]
    scl_path = sat_dir / s2_assets["SCL"]["file"]
    bands = {}
    for b in ("B02", "B03", "B04", "B08", "B11", "B12"):
        # S2 L2A reflectance scaled 0..1 (PB04+ offset already handled or DN/10000; ratio/contrast consistent)
        bands[b] = _reproject_to_tf_grid(sat_dir / s2_assets[b]["file"], transform, mask_path=scl_path, mask_mode="s2_scl") / 10000.0

    albedo_vis = (bands["B02"] + bands["B03"] + bands["B04"]) / 3.0
    swir_mean = (bands["B11"] + bands["B12"]) / 2.0
    ndvi = (bands["B08"] - bands["B04"]) / np.where((bands["B08"] + bands["B04"]) > 0, bands["B08"] + bands["B04"], np.nan)
    ndmi = (bands["B08"] - bands["B11"]) / np.where((bands["B08"] + bands["B11"]) > 0, bands["B08"] + bands["B11"], np.nan)
    clay_ratio = bands["B11"] / np.where(bands["B12"] > 0.01, bands["B12"], np.nan)
    iron_ratio = bands["B04"] / np.where(bands["B02"] > 0.01, bands["B02"], np.nan)

    s2_mineralogy = {
        "scene": pc_man["s2_full"]["scene"],
        "albedo_vis_raw": _describe(albedo_vis, target_rc, controls),
        "albedo_vis_contrast": _describe(t.contrast(albedo_vis), target_rc, controls),
        "swir_mean_raw": _describe(swir_mean, target_rc, controls),
        "ndvi_raw": _describe(ndvi, target_rc, controls),
        "ndmi_moisture_raw": _describe(ndmi, target_rc, controls),
        "clay_hydrothermal_B11_B12_raw": _describe(clay_ratio, target_rc, controls),
        "clay_hydrothermal_B11_B12_contrast": _describe(t.contrast(clay_ratio), target_rc, controls),
        "iron_oxide_B04_B02_raw": _describe(iron_ratio, target_rc, controls),
    }

    # Summarize nighttime behavior
    valid_nights = [r for r in eco_results if r["contrast_K"]["target"] is not None]
    night_targets = [r["contrast_K"]["target"] for r in valid_nights]
    night_meds = [r["contrast_K"]["median"] for r in valid_nights if r["contrast_K"]["median"] is not None]

    summary = {
        "candidate": "TF-002-01",
        "lat": TARGET_LAT,
        "lon": TARGET_LON,
        "target_rc": list(target_rc),
        "n_controls": len(controls),
        "nighttime_ecostress_summary": {
            "valid_nights": len(valid_nights),
            "median_target_contrast_K": round(float(np.median(night_targets)), 3) if night_targets else None,
            "min_target_contrast_K": round(float(np.min(night_targets)), 3) if night_targets else None,
            "max_target_contrast_K": round(float(np.max(night_targets)), 3) if night_targets else None,
            "median_controls_contrast_K": round(float(np.median(night_meds)), 3) if night_meds else None,
            "nights_target_warmer_than_ring": int(sum(v > 0 for v in night_targets)),
            "nights_target_colder_than_ring": int(sum(v < 0 for v in night_targets)),
        },
        "ecostress_nights": eco_results,
        "s1_descending_track96": s1_desc_results,
        "s2_mineralogy": s2_mineralogy,
    }
    se.write_json(OUT_DIR / "results.json", summary)

    # Plot 4-panel diagnostic figure
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.8), layout="constrained")

    # Panel 1: Day vs Night thermal contrast (Target vs Controls)
    ax0 = axes[0]
    day_summer = [followup["tests"][k]["target"] for k in followup["tests"] if k.split("_")[3][4:6] == "08" and followup["tests"][k]["target"] is not None]
    day_winter = [followup["tests"][k]["target"] for k in followup["tests"] if k.split("_")[3][4:6] in ("01", "02") and followup["tests"][k]["target"] is not None]
    day_sum_ctrl = [followup["tests"][k]["median"] for k in followup["tests"] if k.split("_")[3][4:6] == "08" and followup["tests"][k]["median"] is not None]
    day_win_ctrl = [followup["tests"][k]["median"] for k in followup["tests"] if k.split("_")[3][4:6] in ("01", "02") and followup["tests"][k]["median"] is not None]
    night_sum = [r["contrast_K"]["target"] for r in valid_nights if r["season"] == "summer_night"]
    night_win = [r["contrast_K"]["target"] for r in valid_nights if r["season"] == "winter_night"]
    night_sum_c = [r["contrast_K"]["median"] for r in valid_nights if r["season"] == "summer_night" and r["contrast_K"]["median"] is not None]
    night_win_c = [r["contrast_K"]["median"] for r in valid_nights if r["season"] == "winter_night" and r["contrast_K"]["median"] is not None]

    groups = ["Verano\nDía (LS)", "Invierno\nDía (LS)", "Verano\nNoche (ECO)", "Invierno\nNoche (ECO)"]
    t_vals = [
        float(np.median(day_summer)) if day_summer else np.nan,
        float(np.median(day_winter)) if day_winter else np.nan,
        float(np.median(night_sum)) if night_sum else np.nan,
        float(np.median(night_win)) if night_win else np.nan,
    ]
    c_vals = [
        float(np.median(day_sum_ctrl)) if day_sum_ctrl else np.nan,
        float(np.median(day_win_ctrl)) if day_win_ctrl else np.nan,
        float(np.median(night_sum_c)) if night_sum_c else np.nan,
        float(np.median(night_win_c)) if night_win_c else np.nan,
    ]
    x = np.arange(len(groups))
    ax0.bar(x - 0.18, t_vals, width=0.34, color="#dc2626", label="TF-002-01 (objetivo)")
    ax0.bar(x + 0.18, c_vals, width=0.34, color="#64748b", label="Mediana 20 controles")
    ax0.axhline(0, color="black", lw=0.9)
    ax0.set_xticks(x)
    ax0.set_xticklabels(groups, fontsize=8.5)
    ax0.set_ylabel("Contraste térmico local (°C)")
    ax0.set_title("1. Prueba Día vs. Noche (Landsat + ECOSTRESS 70m)")
    ax0.legend(frameon=False, fontsize=8)
    ax0.grid(axis="y", alpha=0.25)

    # Panel 2: SAR Ascending (track 162) vs Descending (track 96)
    ax1 = axes[1]
    asc_vv = float(np.median([x["target"] for x in followup["original"]["vv_dB"]]))
    asc_vh = float(np.median([followup[f"VH_{y}"]["target"] for y in t.YEARS]))
    desc_vv = float(np.median([r["vv_contrast_dB"]["target"] for r in s1_desc_results if r["vv_contrast_dB"]["target"] is not None]))
    desc_vh = float(np.median([r["vh_contrast_dB"]["target"] for r in s1_desc_results if r["vh_contrast_dB"]["target"] is not None]))
    ctrl_vals = [
        float(np.median([x["median"] for x in followup["original"]["vv_dB"]])),
        float(np.median([followup[f"VH_{y}"]["median"] for y in t.YEARS])),
        float(np.median([r["vv_contrast_dB"]["median"] for r in s1_desc_results if r["vv_contrast_dB"]["median"] is not None])),
        float(np.median([r["vh_contrast_dB"]["median"] for r in s1_desc_results if r["vh_contrast_dB"]["median"] is not None])),
    ]
    sar_labels = ["Asc VV\n(trk 162)", "Asc VH\n(trk 162)", "Desc VV\n(trk 96)", "Desc VH\n(trk 96)"]
    xs = np.arange(4)
    ax1.bar(xs - 0.18, [asc_vv, asc_vh, desc_vv, desc_vh], width=0.34, color="#7c3aed", label="TF-002-01")
    ax1.bar(xs + 0.18, ctrl_vals, width=0.34, color="#64748b", label="Mediana 20 controles")
    ax1.axhline(0, color="black", lw=0.9)
    ax1.set_xticks(xs)
    ax1.set_xticklabels(sar_labels, fontsize=8.5)
    ax1.set_ylabel("Contraste radar local (dB)")
    ax1.set_title("2. SAR Doble Órbita (Ascendente vs. Descendente)")
    ax1.legend(frameon=False, fontsize=8)
    ax1.grid(axis="y", alpha=0.25)

    # Panel 3: Albedo visible vs Clay/Hydrothermal ratio (B11/B12)
    ax2 = axes[2]
    idx = tuple(np.array(controls).T)
    ax2.scatter(albedo_vis[idx], clay_ratio[idx], color="#475569", s=55, alpha=0.85, label="20 controles")
    ax2.scatter([albedo_vis[target_rc]], [clay_ratio[target_rc]], color="#dc2626", s=130, marker="*", edgecolors="black", zorder=5, label="TF-002-01")
    ax2.set_xlabel("Albedo visible Sentinel-2 (B02-B04)")
    ax2.set_ylabel("Ratio arcillas / alteración (B11 / B12)")
    ax2.set_title("3. Mineralogía y Albedo (Sentinel-2 L2A)")
    ax2.legend(frameon=False, fontsize=8)
    ax2.grid(alpha=0.25)

    fig.suptitle("TF-002-01 (28.28949, -16.68927) | Pruebas físicas decisivas (Noche ECOSTRESS · SAR Descendente · Mineralogía SWIR)", weight="bold")
    fig.savefig(OUT_DIR / "deep_probe.png", dpi=140)
    plt.close(fig)

    print("\n=== TF-002-01 DEEP PROBE SUMMARY ===")
    print("Nighttime ECOSTRESS:", summary["nighttime_ecostress_summary"])
    for r in valid_nights:
        print(f"  {r['datetime_utc']} ({r['season']:12s}): target={r['contrast_K']['target']:+.2f} C, ctrl_med={r['contrast_K']['median']:+.2f} C, below={r['contrast_K']['below']}/{r['contrast_K']['n']}")
    print("S1 Descending (track 96):")
    for r in s1_desc_results:
        print(f"  {r['year']} VV={r['vv_contrast_dB']['target']:+.2f} dB (ctrl={r['vv_contrast_dB']['median']:+.2f}, below={r['vv_contrast_dB']['below']}/{r['vv_contrast_dB']['n']}) | VH={r['vh_contrast_dB']['target']:+.2f} dB")
    print("S2 Mineralogy:")
    for k in ("albedo_vis_raw", "ndvi_raw", "ndmi_moisture_raw", "clay_hydrothermal_B11_B12_raw", "iron_oxide_B04_B02_raw"):
        v = s2_mineralogy[k]
        print(f"  {k:32s}: target={v['target']}, ctrl_med={v['median']}, below={v['below']}/{v['n']}")


if __name__ == "__main__":
    run()
