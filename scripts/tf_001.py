"""TF-001 physical survey. Run acquisition before scoring."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import numpy as np
import spatial_engine as se
from discovery_acquire import acquire

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmarks/tf-001"
CACHE = ROOT / "cache/tf-001"
SITE = "TF-001"
CRS = "EPSG:32628"
DESIGN = dict(crs=CRS, centers={SITE: [28.333333, -16.683333]}, side_m=6000, relative_orbit=162, landsat_row=40)
YEARS = (2019, 2022, 2025)
JOBS = [("dem", None)] + [(k, y) for y in YEARS for k in ("ls", "s2", "ascending")]


def fetch(job):
    try:
        if job[0] == "ls":
            acquire((SITE, *job), design={k:v for k,v in DESIGN.items() if k != "landsat_row"},
                    cache=CACHE, out=OUT/"row41")
        acquire((SITE, *job), design=DESIGN, cache=CACHE, out=OUT,
                optical_bands=["B04", "B08", "SCL"])
    except Exception as exc:
        print(job, type(exc).__name__, flush=True)
        return job


if __name__ == "__main__" and "--fetch" in sys.argv:
    with ThreadPoolExecutor(5) as pool:
        sys.exit(int(bool(list(filter(None, pool.map(fetch, JOBS))))))


def contrast(a):
    from scipy.ndimage import convolve
    ring = np.ones((7, 7))
    ring[2:5, 2:5] = 0
    n = convolve(np.isfinite(a).astype(float), ring, mode="constant")
    total = convolve(np.nan_to_num(a), ring, mode="constant")
    return a - total / np.where(n >= 30, n, np.nan)


def scan():
    import rasterio as rio
    from rasterio.warp import reproject, Resampling
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    zone = CACHE / SITE
    scenes, metadata = {}, {}
    for k, y in JOBS:
        key = f"{k}_{y}"
        suffix = "_r162" if k == "ascending" else "_row40" if k == "ls" else ""
        batch = se.read_json(zone / f"{key}{suffix}.json")
        scenes[key] = next(iter(batch.values()))["scene"]
        metadata.update(batch)
    for item in metadata.values():
        if se.sha256_file(zone / item["file"]) != item["sha256"]:
            raise ValueError(item["file"])
    pin = OUT / "scenes.json"
    if pin.exists() and se.read_json(pin)[SITE] != scenes:
        raise ValueError("Scene mismatch")
    x, y = se.to_utm_centers(DESIGN["centers"], CRS)[SITE]
    transform = rio.transform.from_origin(x-3300, y+3300, 100, 100)
    j, i = np.indices((66, 66))
    inside = np.hypot(i-32.5, j-32.5) <= 30

    def grid(key, mask=None, radar=False):
        with rio.open(zone / metadata[key]["file"]) as src:
            a = src.read(1)
            if mask:
                with rio.open(zone / metadata[mask]["file"]) as qa:
                    q = np.empty_like(a)
                    reproject(rio.band(qa, 1), q, dst_transform=src.transform,
                              dst_crs=src.crs, dst_nodata=0)
                good = (np.isin(q, [4, 5]) if mask.startswith("s2")
                        else np.isfinite(q) & ((np.nan_to_num(q).astype(int) & 63) == 0))
                a[~good | (a <= 0)] = np.nan
            if radar:
                a[a <= 0] = np.nan
            def average(data):
                dst = np.empty(inside.shape, float)
                reproject(data, dst, src_transform=src.transform, src_crs=src.crs,
                          dst_transform=transform, dst_crs=CRS, dst_nodata=np.nan,
                          resampling=Resampling.average)
                return dst
            coverage = average(np.isfinite(a).astype(float))
            result = average(np.nan_to_num(a)) / np.where(coverage >= .75, coverage, np.nan)
            return 10*np.log10(result) if radar else result

    elevation = grid("cop30_data")
    values = {}
    secondary = se.read_json(OUT/"row41"/"scenes.json")[SITE]
    for year in YEARS:
        extra = se.read_json(zone / f"ls_{year}.json")
        for key, asset in extra.items():
            if asset["scene"] != secondary[f"ls_{year}"] or se.sha256_file(zone / asset["file"]) != asset["sha256"]:
                raise ValueError(key)
            metadata[key+"_41"] = asset
        def thermal(suffix):
            return contrast(grid(f"ls_summer_lwir11_{year}{suffix}",
                                 f"ls_summer_qa_pixel_{year}{suffix}")) * .00341802
        primary = thermal("")
        values[year] = {
            "thermal_K": np.where(np.isfinite(primary), primary, thermal("_41")),
            "nir_DN": grid(f"s2_B08_{year}", f"s2_SCL_{year}"),
            "vv_dB": grid(f"s1_ascending_vv_{year}", radar=True)}
    scores, deltas = [], {}
    for band in values[YEARS[0]]:
        d = np.stack([values[t][band] if band == "thermal_K" else contrast(values[t][band]) for t in YEARS])
        deltas[band] = d
        scale = np.nanmedian(abs(d[:, inside]), axis=1) * 1.4826
        if not np.all(scale > 0):
            raise ValueError(band)
        z = d / scale[:, None, None]
        scores.append(np.maximum(0, np.maximum(z.min(0), -z.max(0))))
    score = np.sort(scores, axis=0)[1]
    score[~inside | ~np.isfinite(np.sum(scores, axis=0))] = np.nan
    features, chosen = [], []
    for r, c in zip(*np.unravel_index(np.argsort(-score.ravel()), score.shape)):
        if not score[r, c] >= 2:
            break
        if any(np.hypot(r-u, c-v) < 4 for u, v in chosen):
            continue
        chosen.append((r, c))
        xx, yy = transform * (c+.5, r+.5)
        lon, lat = se.transform(CRS, se.WGS, [xx], [yy])
        props = dict(rank=len(chosen), score=round(float(score[r,c]), 3),
                     dsm_m=round(float(elevation[r,c])))
        for band, d in deltas.items():
            props[band] = np.round(d[:, r, c], 3).tolist()
        features.append(dict(type="Feature", properties=props, geometry=dict(
            type="Point", coordinates=[round(lon[0], 6), round(lat[0], 6)])))
        if len(chosen) == 10:
            break
    summary = dict(design=DESIGN, years=YEARS, cells=int(inside.sum()),
                   valid=int(np.isfinite(score).sum()), above=int((score >= 2).sum()))
    print(summary, features[:2])
    se.write_json(pin, {SITE: scenes})
    se.write_json(OUT/"metadata.json", dict(**summary, assets=metadata))
    se.write_json(OUT/"review.geojson", dict(type="FeatureCollection", features=features))
    fig, ax = plt.subplots(figsize=(7, 6))
    im = ax.imshow(score, extent=(-3.3, 3.3, -3.3, 3.3), cmap="magma", vmin=0)
    ax.add_patch(plt.Circle((0, 0), 3, fill=False, color="grey"))
    for n, (r, c) in enumerate(chosen, 1):
        ax.text((c-32.5)/10, (32.5-r)/10, str(n), ha="center", va="center",
                bbox=dict(boxstyle="circle", fc="white", alpha=.85))
    ax.set(title="TF-001 | Tenerife | 2019 / 2022 / 2025", xlabel="Este (km)", ylabel="Norte (km)")
    fig.colorbar(im, ax=ax, label="Contraste persistente | segundo sensor")
    fig.savefig(OUT/"survey.png", dpi=160, bbox_inches="tight")


if __name__ == "__main__":
    scan()
