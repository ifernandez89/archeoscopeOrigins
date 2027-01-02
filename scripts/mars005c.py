"""MARS-005C · Pre-Registered Comparative Planetary Geomorphology
Applies the EXACT SAME blind automated pipeline on global MGS MOLA 463 m DEM to Cydonia Mensae
and 6 independent Martian highland-lowland dichotomy / mensae control regions frozen in
benchmarks/mars005/protocol.md BEFORE downloading the control rasters.

Outputs:
  benchmarks/mars005/mola_regions/<region>.tif (cached locally with SHA-256)
  benchmarks/mars005/mars005c_comparative.json
  benchmarks/mars005/mars005c_mars_regions.png
"""
from __future__ import annotations

import hashlib
import json
import math
from itertools import combinations
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio as rio
from rasterio.windows import from_bounds
from scipy import ndimage as nd

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
OUT = BENCH / "mars005"
REGIONS_DIR = OUT / "mola_regions"
REGIONS_DIR.mkdir(parents=True, exist_ok=True)

MOLA_URL = "https://planetarymaps.usgs.gov/mosaic/Mars_MGS_MOLA_DEM_mosaic_global_463m.tif"
R_MARS_KM = 3396.19
DIAM_MARS_KM = 6792.0
M_PER_DEG = math.pi * 3396190.0 / 180.0
IDEAL_TETRA = np.array([70.528779, 54.735610, 54.735610])

# Pre-registered identical angular footprint (matches Cydonia: 2.24 deg lon x 1.69 deg lat)
DLON = 2.24
DLAT = 1.69

REGIONS = [
    {"id": "cydonia", "label": "Cydonia Mensae (Objetivo)", "lat": 40.745, "lon": -9.46, "is_target": True},
    {"id": "deuteronilus_w", "label": "Deuteronilus Mensae O", "lat": 43.50, "lon": 21.50, "is_target": False},
    {"id": "deuteronilus_e", "label": "Deuteronilus Mensae E", "lat": 42.50, "lon": 28.00, "is_target": False},
    {"id": "protonilus_w", "label": "Protonilus Mensae O", "lat": 43.50, "lon": 43.00, "is_target": False},
    {"id": "protonilus_e", "label": "Protonilus Mensae E", "lat": 42.50, "lon": 50.50, "is_target": False},
    {"id": "nilosyrtis", "label": "Nilosyrtis Mensae", "lat": 34.50, "lon": 67.50, "is_target": False},
    {"id": "phlegra_erebus", "label": "Erebus / Phlegra Montes", "lat": 38.50, "lon": 163.50, "is_target": False},
]


def fetch_or_load_region(reg: dict) -> Path:
    dest = REGIONS_DIR / f"{reg['id']}.tif"
    if dest.exists():
        return dest
    # Reuse existing verified Cydonia MOLA cutout if target
    if reg["id"] == "cydonia":
        src_cyd = BENCH / "cydonia/MGS_MOLA_DEM_mosaic_global_463m.tif"
        if src_cyd.exists():
            dest.write_bytes(src_cyd.read_bytes())
            return dest
    lon0, lon1 = reg["lon"] - DLON / 2.0, reg["lon"] + DLON / 2.0
    lat0, lat1 = reg["lat"] - DLAT / 2.0, reg["lat"] + DLAT / 2.0
    import time
    last_err = None
    for attempt in range(4):
        try:
            with rio.Env(
                GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                GDAL_HTTP_TIMEOUT="60",
                GDAL_HTTP_MAX_RETRY="4",
                GDAL_HTTP_RETRY_DELAY="2",
                CPL_VSIL_CURL_CHUNK_SIZE="131072",
            ), rio.open("/vsicurl/" + MOLA_URL) as s:
                w = from_bounds(lon0 * M_PER_DEG, lat0 * M_PER_DEG, lon1 * M_PER_DEG, lat1 * M_PER_DEG, s.transform).round_offsets().round_lengths()
                arr = s.read(window=w)
                with rio.open(
                    dest, "w", driver="GTiff", crs=s.crs, transform=s.window_transform(w),
                    width=w.width, height=w.height, count=s.count, dtype=arr.dtype, nodata=s.nodata, compress="deflate",
                ) as dst:
                    dst.write(arr)
                    dst.update_tags(source=MOLA_URL, region=reg["id"])
                return dest
        except Exception as exc:
            last_err = exc
            time.sleep(2.5 * (attempt + 1))
    raise RuntimeError(f"Failed fetching {reg['id']}: {last_err}")


def spherical_km_brg(lat1_arr, lon1_arr, lat2_arr, lon2_arr):
    p1, p2 = np.radians(lat1_arr), np.radians(lat2_arr)
    dl = np.radians(lon2_arr - lon1_arr)
    hav = np.sin((p2 - p1) / 2.0) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2.0) ** 2
    km = DIAM_MARS_KM * np.arcsin(np.sqrt(np.clip(hav, 0.0, 1.0)))
    brg = np.degrees(np.arctan2(np.sin(dl) * np.cos(p2), np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl))) % 360.0
    return km, brg


def analyze_mola_region(reg: dict, tif_path: Path) -> dict:
    sha = hashlib.sha256(tif_path.read_bytes()).hexdigest()
    with rio.open(tif_path) as src:
        dem = src.read(1).astype(float)
        tf = src.transform
        H, W = dem.shape

    # Compute pixel scale in meters (SimpleCylindrical Equirectangular: dy = 463.09m, dx_true = 463.09 * cos(lat))
    dy_m = abs(tf.e)
    cos_lat = math.cos(math.radians(reg["lat"]))
    dx_m = abs(tf.a) * cos_lat

    # 1. Automated peak extraction: local max within ~2.5 km box, relief >= 150 m over 2–3 km ring
    # Box half-width in pixels (~2.5 km)
    hy = max(3, int(round(2500.0 / dy_m)))
    hx = max(3, int(round(2500.0 / dx_m)))
    local_max = dem == nd.maximum_filter(dem, size=(2 * hy + 1, 2 * hx + 1))

    # Build 2–3 km ring kernel in true meters
    ky_r = int(math.ceil(3200.0 / dy_m))
    kx_r = int(math.ceil(3200.0 / dx_m))
    yy, xx = np.mgrid[-ky_r : ky_r + 1, -kx_r : kx_r + 1]
    dist_ring_m = np.hypot(xx * dx_m, yy * dy_m)
    ring_mask = (dist_ring_m >= 2000.0) & (dist_ring_m <= 3000.0)

    # Bilateral symmetry sampling grid (radii 0.5..2.0 km every 0.25 km, 36 angles every 10 deg)
    theta = np.arange(36) * np.pi / 18.0
    radii_m = np.arange(500.0, 2001.0, 250.0)[:, None]
    dy_samp = (radii_m * np.sin(theta)) / dy_m
    dx_samp = (radii_m * np.cos(theta)) / dx_m

    ys, xs = np.where(local_max)
    margin_y = ky_r + 2
    margin_x = kx_r + 2
    peaks = []
    for y, x in zip(ys, xs):
        if y < margin_y or y >= H - margin_y or x < margin_x or x >= W - margin_x:
            continue
        patch = dem[y - ky_r : y + ky_r + 1, x - kx_r : x + kx_r + 1]
        base = float(np.median(patch[ring_mask]))
        relief = float(dem[y, x] - base)
        if relief < 100.0:
            continue
        # Bilateral symmetry at 2 km (exact same metric as cydonia.py / mars002.py)
        z_s = nd.map_coordinates(dem, [y + dy_samp, x + dx_samp], order=1)
        errs = [float(np.mean(np.abs(z_s - z_s[:, (k - np.arange(36)) % 36])) / relief) for k in range(36)]
        best_sym = float(min(errs))
        mx, my = tf * (x + 0.5, y + 0.5)
        lat = float(my / M_PER_DEG)
        lon = float(mx / M_PER_DEG)
        # Distance from raster borders in km (for fair interior-anchor filtering)
        edge_km = min(y * dy_m, (H - 1 - y) * dy_m, x * dx_m, (W - 1 - x) * dx_m) / 1000.0
        peaks.append(
            {
                "lat": lat,
                "lon": lon,
                "relief_m": round(relief, 1),
                "sym_2km": round(best_sym, 4),
                "edge_km": round(edge_km, 2),
            }
        )

    p150 = [p for p in peaks if p["relief_m"] >= 150.0]
    p100 = peaks

    # 2. Symmetry summary on peaks >= 150 m
    syms = sorted(p["sym_2km"] for p in p150)
    sym_summary = {
        "n_peaks_ge150m": len(p150),
        "n_peaks_ge100m": len(p100),
        "max_relief_m": round(max((p["relief_m"] for p in p150), default=0.0), 1),
        "best_sym_2km": round(syms[0], 4) if syms else None,
        "top3_mean_sym_2km": round(float(np.mean(syms[:3])), 4) if len(syms) >= 3 else None,
        "p10_sym_2km": round(float(np.percentile(syms, 10)), 4) if syms else None,
        "median_sym_2km": round(float(np.median(syms)), 4) if syms else None,
    }

    # 3. ±60° Triple-Alignment & Equidistance on interior anchors (edge_km >= 20 km, peaks >= 150 m)
    lats = np.array([p["lat"] for p in p150])
    lons = np.array([p["lon"] for p in p150])
    n = len(p150)
    north_best_errs = []
    any_best_errs = []
    equidist_anchors = 0
    equidist_pairs_total = 0

    if n >= 4:
        km_mat, brg_mat = spherical_km_brg(lats[:, None], lons[:, None], lats[None, :], lons[None, :])
        for i in range(n):
            if p150[i]["edge_km"] < 20.0:
                continue
            mask = (km_mat[i] >= 5.0) & (km_mat[i] <= 45.0)
            nbr_brgs = brg_mat[i, mask]
            if len(nbr_brgs) >= 3:
                diff = (nbr_brgs[None, :] - nbr_brgs[:, None] + 180.0) % 360.0 - 180.0
                np.fill_diagonal(diff, 999.0)
                lmin = np.min(np.abs(diff - (-60.0)), axis=1)
                rmin = np.min(np.abs(diff - 60.0), axis=1)
                triad = np.maximum(lmin, rmin)
                any_best_errs.append(float(np.min(triad)))
                north_m = np.minimum(nbr_brgs, 360.0 - nbr_brgs) <= 25.0
                if np.any(north_m):
                    north_best_errs.append(float(np.min(triad[north_m])))

            # Equidistance check: pairs of neighbors in 15..25 km differing by <= 2% (CLM-12 analog)
            d_ring = km_mat[i, (km_mat[i] >= 15.0) & (km_mat[i] <= 25.0)]
            if len(d_ring) >= 2:
                d_s = np.sort(d_ring)
                found_eq = False
                for a_i in range(len(d_s)):
                    for b_i in range(a_i + 1, len(d_s)):
                        if abs(d_s[b_i] - d_s[a_i]) / (0.5 * (d_s[a_i] + d_s[b_i])) <= 0.02:
                            equidist_pairs_total += 1
                            found_eq = True
                if found_eq:
                    equidist_anchors += 1

    # 4. Tetrahedral triangle prevalence among peaks >= 150 m in compact clusters (all sides <= 18 km)
    n_tetra_2deg = 0
    n_tetra_3deg = 0
    best_tetra_err = 999.0
    if n >= 3:
        # Tangent plane km relative to region center
        xy = np.column_stack([(lons - reg["lon"]) * cos_lat * 59.275, (lats - reg["lat"]) * 59.275])
        for i in range(n):
            dists = np.linalg.norm(xy - xy[i], axis=1)
            nbrs = [j for j in range(i + 1, n) if 2.0 <= dists[j] <= 18.0]
            for j, k in combinations(nbrs, 2):
                d_jk = float(np.linalg.norm(xy[j] - xy[k]))
                if d_jk < 2.0 or d_jk > 18.0:
                    continue
                l1, l2, l3 = float(dists[j]), float(dists[k]), d_jk
                c1 = np.clip((l1**2 + l2**2 - l3**2) / (2 * l1 * l2), -1, 1)
                c2 = np.clip((l1**2 + l3**2 - l2**2) / (2 * l1 * l3), -1, 1)
                a1, a2 = math.degrees(math.acos(c1)), math.degrees(math.acos(c2))
                a3 = 180.0 - a1 - a2
                angs = np.sort([a1, a2, a3])[::-1]
                err = float(np.max(np.abs(angs - IDEAL_TETRA)))
                if err < best_tetra_err:
                    best_tetra_err = err
                if err <= 2.0:
                    n_tetra_2deg += 1
                if err <= 3.0:
                    n_tetra_3deg += 1

    arr_n = np.array(north_best_errs)
    arr_a = np.array(any_best_errs)
    n_int = len(any_best_errs)
    triad_summary = {
        "n_interior_anchors": n_int,
        "n_north_eligible": len(north_best_errs),
        "north_pct_le_2_55deg": round(100.0 * float(np.mean(arr_n <= 2.55)), 1) if len(arr_n) else 0.0,
        "north_pct_le_3deg": round(100.0 * float(np.mean(arr_n <= 3.0)), 1) if len(arr_n) else 0.0,
        "north_pct_le_5deg": round(100.0 * float(np.mean(arr_n <= 5.0)), 1) if len(arr_n) else 0.0,
        "north_median_err_deg": round(float(np.median(arr_n)), 2) if len(arr_n) else None,
        "any_pct_le_2_55deg": round(100.0 * float(np.mean(arr_a <= 2.55)), 1) if len(arr_a) else 0.0,
        "any_pct_le_3deg": round(100.0 * float(np.mean(arr_a <= 3.0)), 1) if len(arr_a) else 0.0,
        "equidist_pct_anchors_le2pct": round(100.0 * equidist_anchors / max(1, n_int), 1),
        "equidist_pairs_total": equidist_pairs_total,
        "tetra_triangles_le_2deg": n_tetra_2deg,
        "tetra_triangles_le_3deg": n_tetra_3deg,
        "best_tetra_err_deg": round(best_tetra_err, 2) if best_tetra_err < 900 else None,
    }

    return {
        **reg,
        "tif_sha256": sha,
        "raster_shape": [H, W],
        "symmetry": sym_summary,
        "geometry_controls": triad_summary,
    }


def main() -> None:
    rows = []
    for reg in REGIONS:
        tif = fetch_or_load_region(reg)
        res = analyze_mola_region(reg, tif)
        rows.append(res)
        print(
            f"[{res['id']:15s}] peaks>=150m={res['symmetry']['n_peaks_ge150m']:3d} | "
            f"bestSym={res['symmetry']['best_sym_2km']} medSym={res['symmetry']['median_sym_2km']} | "
            f"60°(N≤3°)={res['geometry_controls']['north_pct_le_3deg']:5.1f}% medErr={res['geometry_controls']['north_median_err_deg']}° | "
            f"equidist={res['geometry_controls']['equidist_pct_anchors_le2pct']:5.1f}% | "
            f"tetra≤2°={res['geometry_controls']['tetra_triangles_le_2deg']}"
        )

    # Compute Cydonia's exact rank across the 7 regions on each metric
    cyd = rows[0]
    ranks = {
        "n_peaks_ge150m_rank_of_7 (1=densest)": 1 + sum(1 for r in rows[1:] if r["symmetry"]["n_peaks_ge150m"] > cyd["symmetry"]["n_peaks_ge150m"]),
        "best_sym_2km_rank_of_7 (1=most symmetric)": 1 + sum(1 for r in rows[1:] if (r["symmetry"]["best_sym_2km"] or 9) < cyd["symmetry"]["best_sym_2km"]),
        "median_sym_2km_rank_of_7 (1=most symmetric)": 1 + sum(1 for r in rows[1:] if (r["symmetry"]["median_sym_2km"] or 9) < cyd["symmetry"]["median_sym_2km"]),
        "north_60deg_le3_rank_of_7 (1=highest pct)": 1 + sum(1 for r in rows[1:] if r["geometry_controls"]["north_pct_le_3deg"] > cyd["geometry_controls"]["north_pct_le_3deg"]),
        "equidist_pct_rank_of_7 (1=highest pct)": 1 + sum(1 for r in rows[1:] if r["geometry_controls"]["equidist_pct_anchors_le2pct"] > cyd["geometry_controls"]["equidist_pct_anchors_le2pct"]),
        "tetra_le2deg_count_rank_of_7 (1=most)": 1 + sum(1 for r in rows[1:] if r["geometry_controls"]["tetra_triangles_le_2deg"] > cyd["geometry_controls"]["tetra_triangles_le_2deg"]),
    }

    payload = {
        "experiment": "MARS-005C",
        "sensor": "USGS MGS MOLA Global DEM 463 m (identical 2.24° x 1.69° footprint)",
        "cydonia_ranks_among_7_regions": ranks,
        "regions": rows,
    }
    (OUT / "mars005c_comparative.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # ── Publication 4-Panel Comparative Figure ──────────────────────────────
    fig, axs = plt.subplots(2, 2, figsize=(14.5, 9.5), layout="constrained")
    labels = [r["label"].replace(" (Objetivo)", "\n(Objetivo)") for r in rows]
    colors = ["#dc2626" if r["is_target"] else "#475569" for r in rows]
    x = np.arange(len(rows))

    # Panel 1: Bilateral symmetry (best peak & median across all peaks >= 150 m)
    bests = [r["symmetry"]["best_sym_2km"] or 0 for r in rows]
    meds = [r["symmetry"]["median_sym_2km"] or 0 for r in rows]
    axs[0, 0].bar(x - 0.18, bests, width=0.35, color=colors, label="Mejor pico (mín. error — menor es más simétrico)")
    axs[0, 0].bar(x + 0.18, meds, width=0.35, color="#94a3b8", label="Mediana regional")
    axs[0, 0].set_xticks(x); axs[0, 0].set_xticklabels(labels, rotation=18, ha="right", fontsize=8)
    axs[0, 0].set_ylabel("Error de simetría bilateral MOLA 2 km")
    axs[0, 0].set_title("1. Simetría bilateral: Cydonia vs. 6 regiones de dicotomía")
    axs[0, 0].grid(axis="y", alpha=0.3); axs[0, 0].legend(fontsize=8)

    # Panel 2: ±60° Triple-alignment prevalence (north axis ≤ 3° & free axis ≤ 3°)
    n3 = [r["geometry_controls"]["north_pct_le_3deg"] for r in rows]
    a3 = [r["geometry_controls"]["any_pct_le_3deg"] for r in rows]
    axs[0, 1].bar(x - 0.18, n3, width=0.35, color=colors, label="Tríada ±60° eje norte (≤ 3°)")
    axs[0, 1].bar(x + 0.18, a3, width=0.35, color="#0284c7", alpha=0.7, label="Tríada ±60° eje libre (≤ 3°)")
    axs[0, 1].set_xticks(x); axs[0, 1].set_xticklabels(labels, rotation=18, ha="right", fontsize=8)
    axs[0, 1].set_ylabel("% de picos interiores que logran ≤ 3°")
    axs[0, 1].set_ylim(0, 110)
    axs[0, 1].set_title("2. Frecuencia natural de alineaciones a ±60° en Marte")
    axs[0, 1].grid(axis="y", alpha=0.3); axs[0, 1].legend(fontsize=8)

    # Panel 3: Peak density (>=150m) & equidistant pairs (15–25 km, ≤2%)
    eqs = [r["geometry_controls"]["equidist_pct_anchors_le2pct"] for r in rows]
    axs[1, 0].bar(x, eqs, color=colors, width=0.55)
    for xi, r in zip(x, rows):
        axs[1, 0].text(xi, r["geometry_controls"]["equidist_pct_anchors_le2pct"] + 2, f"n={r['symmetry']['n_peaks_ge150m']}", ha="center", fontsize=8, weight="bold")
    axs[1, 0].set_xticks(x); axs[1, 0].set_xticklabels(labels, rotation=18, ha="right", fontsize=8)
    axs[1, 0].set_ylabel("% de picos con par equidistante (15–25 km, ≤ 2 %)")
    axs[1, 0].set_ylim(0, 112)
    axs[1, 0].set_title("3. Equidistancias tipo CLM-12 (etiqueta: n picos ≥150 m)")
    axs[1, 0].grid(axis="y", alpha=0.3)

    # Panel 4: Tetrahedral triangle counts (≤ 2° and ≤ 3° from 70.53°/54.74°/54.74°)
    t2 = [r["geometry_controls"]["tetra_triangles_le_2deg"] for r in rows]
    t3 = [r["geometry_controls"]["tetra_triangles_le_3deg"] for r in rows]
    axs[1, 1].bar(x - 0.18, t2, width=0.35, color=colors, label="Triángulos tetraédricos ≤ 2°")
    axs[1, 1].bar(x + 0.18, t3, width=0.35, color="#f59e0b", alpha=0.75, label="Triángulos tetraédricos ≤ 3°")
    axs[1, 1].set_xticks(x); axs[1, 1].set_xticklabels(labels, rotation=18, ha="right", fontsize=8)
    axs[1, 1].set_ylabel("Cantidad de triángulos locales (lados 2–18 km)")
    axs[1, 1].set_title("4. Triángulos tetraédricos (70,5°/54,7°/54,7°) en regiones análogas")
    axs[1, 1].grid(axis="y", alpha=0.3); axs[1, 1].legend(fontsize=8)

    fig.suptitle("MARS-005C · ¿Es Cydonia geométricamente excepcional en Marte? (MOLA 463 m, 7 regiones idénticas)", fontsize=13, weight="bold")
    fig.savefig(OUT / "mars005c_mars_regions.png", dpi=150)
    plt.close(fig)

    print("\n=== MARS-005C CYDONIA RANKS (1 of 7) ===")
    print(json.dumps(ranks, indent=2))


if __name__ == "__main__":
    main()
