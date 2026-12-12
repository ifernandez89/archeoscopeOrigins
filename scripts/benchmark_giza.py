"""GIZA-001. Native grid crops and descriptive spatial contrasts."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import rasterio as rio
from rasterio.warp import transform, transform_bounds
from rasterio.windows import Window, from_bounds

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "benchmarks/giza-001"
OUT = ROOT / "cache/giza-001"
UTM = "EPSG:32636"
WGS = "EPSG:4326"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")
    tmp.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def centers():
    sites = read(CONFIG / "sites.json")
    lat, lon = zip(*sites.values())
    return dict(zip(sites, zip(*transform(WGS, UTM, lon, lat))))


def crop(src, path):
    x, y = zip(*centers().values())
    bounds = transform_bounds(UTM, src.crs, min(x)-550, min(y)-550, max(x)+550, max(y)+550)
    win = from_bounds(*bounds, transform=src.transform)
    win = Window(int(win.col_off), int(win.row_off), int(win.width)+2, int(win.height)+2)
    if win.intersection(Window(0, 0, src.width, src.height)) != win:
        raise ValueError("Partial scene")
    a = src.read(1, window=win, masked=True).astype("float32").filled(np.nan)
    if not np.isfinite(a).any():
        raise ValueError("Empty scene")
    with rio.open(path, "w", driver="GTiff", dtype="float32", count=1,
                  width=a.shape[1], height=a.shape[0], nodata=np.nan,
                  crs=src.crs, transform=src.window_transform(win)) as dst:
        dst.write(a, 1)


def acquire():
    import requests
    import planetary_computer as pc
    index = {}
    url = "https://planetarycomputer.microsoft.com/api/stac/v1/collections"
    for collection, (scene, *bands) in read(CONFIG / "manifest.json").items():
        try:
            response = requests.get(f"{url}/{collection}/items/{scene}", timeout=25)
            response.raise_for_status()
            item = response.json()
            for band in bands:
                path = OUT / f"{band}.tif"
                asset = item["assets"][band]
                with rio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT=25,
                             GDAL_HTTP_MAX_RETRY=1):
                    with rio.open(pc.sign(asset["href"])) as src:
                        crop(src, path)
                        index[band] = dict(scene=scene, collection=collection,
                                           date=item["properties"].get("datetime"),
                                           crs=str(src.crs), spacing=src.res,
                                           sha256=digest(path))
                print(band, "OK", flush=True)
        except Exception as exc:
            print(collection, type(exc).__name__, str(exc).split("?")[0][:180], flush=True)
    write(OUT / "index.json", index)
    validate()

def layers(index):
    from rasterio.warp import reproject, Resampling
    for band in ("data", "B08", "B11", "vv", "vh", "lwir11"):
        qa = {"B08": "SCL", "B11": "SCL", "lwir11": "qa_pixel"}.get(band)
        if band not in index or (qa and qa not in index):
            continue
        with rio.open(OUT / f"{band}.tif") as src:
            a = src.read(1).astype(float)
            if qa:
                with rio.open(OUT / f"{qa}.tif") as mask:
                    flags = np.full(a.shape, np.nan, dtype="float32")
                    reproject(rio.band(mask, 1), flags, dst_transform=src.transform,
                              dst_crs=src.crs, dst_nodata=np.nan, resampling=Resampling.nearest)
                if qa == "SCL":
                    a[~np.isin(flags, [4, 5])] = np.nan
                else:
                    bad = ~np.isfinite(flags) | ((np.nan_to_num(flags).astype(int) & 63) != 0)
                    a[bad | (a <= 0)] = np.nan
                    a = a * 0.00341802 + 149
            if band in ("vv", "vh", "B08", "B11"):
                a[a <= 0] = np.nan
            rows, cols = np.indices(a.shape)
            x, y = src.transform * (cols.ravel()+0.5, rows.ravel()+0.5)
            x, y = transform(src.crs, UTM, x, y)
            yield band, a.ravel(), np.array(x), np.array(y)


def contrast(a, x, y, side):
    d = np.maximum(abs(x), abs(y))
    result = {}
    for key, mask in [("core", d < side/2), ("ring", (d >= side/2) & (d < side))]:
        values = a[mask]
        valid = values[np.isfinite(values)]
        coverage = len(valid)/max(len(values), 1)
        result[key] = dict(n=len(valid), coverage=round(coverage, 4),
                           median=float(np.median(valid)) if len(valid) >= 9 and coverage >= .8 else None)
    core, ring = result["core"]["median"], result["ring"]["median"]
    result["delta"] = None if None in (core, ring) else core-ring
    return result


def validate():
    index = read(OUT / "index.json")
    missing = []
    for collection, (scene, *bands) in read(CONFIG / "manifest.json").items():
        for band in bands:
            if band not in index:
                missing.append(band)
                continue
            info = index[band]
            if (info["scene"] != scene or info["collection"] != collection or
                    info["sha256"] != digest(OUT / f"{band}.tif")):
                raise ValueError(f"Invalid provenance for {band}")
    if missing:
        raise ValueError(f"Missing bands {missing}")
    return index


def blind():
    index = validate()
    results = {}
    for band, a, x, y in layers(index):
        for site, (cx, cy) in centers().items():
            rows = results.setdefault(site, {})[band] = {}
            for side in (150, 300, 450):
                if band == "lwir11" and side < 300:
                    continue
                row = contrast(a, x-cx, y-cy, side)
                shifts = [contrast(a, x-cx-i, y-cy-j, side)["delta"]
                          for i in (-50, 0, 50) for j in (-50, 0, 50)]
                row["shifts"] = shifts
                rows[str(side)] = row
    write(OUT / "blind.json", dict(sites=centers(), inputs=index, results=results))
    checksum = digest(OUT / "blind.json")
    (OUT / "blind.sha256").write_text(checksum)
    print("SHA256", checksum)


def report():
    if digest(OUT / "blind.json") != (OUT / "blind.sha256").read_text():
        raise ValueError("Modified results")
    frozen = read(OUT / "blind.json")
    if frozen["inputs"] != validate() or frozen["sites"] != {k:list(v) for k,v in centers().items()}:
        raise ValueError("Inputs changed")
    labels = read(CONFIG / "ground_truth.json")
    lines = ["# GIZA-001 | Piloto descriptivo", "", "SHA256 " + digest(OUT / "blind.json"), "",
             "Mediana interior menos mediana del anillo exterior. Rango de nueve desplazamientos.",
             "COP30 en metros, B08 y B11 en DN, radar en valores nativos y temperatura en K.",
             "Las referencias son provisionales. Sin clasificacion arqueologica.", ""]
    for site, bands in frozen["results"].items():
        lines += [f"## {site} | {labels[site]}", "", "| Banda | Lado m | Diferencia | Min | Max | Validos |",
                  "|---|---:|---:|---:|---:|---:|"]
        for band, scales in bands.items():
            for side, row in scales.items():
                valid = [v for v in row["shifts"] if v is not None]
                vals = [row["delta"], min(valid, default=None), max(valid, default=None)]
                cells = " | ".join("ND" if v is None else f"{v:.5g}" for v in vals)
                lines.append(f"| {band} | {side} | {cells} | {len(valid)}/9 |")
        lines.append("")
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf8")
    print(OUT / "report.md")


if __name__ == "__main__":
    modes = dict(acquire=acquire, validate=validate, blind=blind, evaluate=report, report=report)
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=modes)
    OUT.mkdir(parents=True, exist_ok=True)
    modes[parser.parse_args().mode]()
    print("OK")
