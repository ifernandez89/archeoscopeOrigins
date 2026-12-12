"""Second pass. Run from repository root with python scripts/giza_relief.py."""
import gzip
import sys
from contextlib import contextmanager

import numpy as np
import rasterio as rio
from rasterio.warp import transform
from rasterio.windows import from_bounds
import benchmark_giza as g

OUT = g.OUT.with_name("giza-002")
CFG = g.CONFIG.with_name("giza-002")
HGT = OUT / "N29E031.hgt"
URL = "https://s3.amazonaws.com/elevation-tiles-prod/skadi/N29/N29E031.hgt.gz"


@contextmanager
def previous_year():
    old = g.OUT, g.CONFIG
    try:
        g.OUT, g.CONFIG = OUT, CFG
        yield
    finally:
        g.OUT, g.CONFIG = old


def terrain(path):
    CX, CY = g.centers()["GIZA_003"]
    with rio.open(path) as src:
        win = from_bounds(31.119, 29.973, 31.136, 29.987, src.transform).round_offsets().round_lengths()
        z = src.read(1, window=win, masked=True).astype(float).filled(np.nan)
        i, j = np.indices(z.shape)
        x, y = src.window_transform(win) * (j.ravel()+.5, i.ravel()+.5)
        x, y = transform(src.crs, g.UTM, x, y)
        return np.array(x)-CX, np.array(y)-CY, z.ravel()


def peak(x, y, z, radius):
    d = np.hypot(x, y)
    ring = (d > radius) & (d <= 2*radius) & np.isfinite(z)
    core = (d <= radius) & np.isfinite(z)
    if ring.sum() < 15 or core.sum() < 5:
        raise ValueError("Insufficient coverage")
    design = np.column_stack((x, y, np.ones_like(x)))
    fit = np.linalg.lstsq(design[ring], z[ring], rcond=None)[0]
    residual = z-design@fit
    k = np.argmax(np.where(core, residual, -np.inf))
    return dict(peak=float(residual[k]), east=float(x[k]), north=float(y[k]),
                range=float(np.ptp(z[core])), median=float(np.median(residual[core])),
                maximum_above_ring=float(z[core].max()-np.median(z[ring])))


def geometry():
    # Local east/north approximation. Assume cardinal square bases.
    def xy(lat, lon):
        return np.array([(lon-31.1272)*96486, (lat-29.98)*110852])
    ne, sw = xy(29.97695, 31.13192), xy(29.97814, 31.13316)
    sphinx = xy(29.97527, 31.13757)
    midpoint = (ne+sw)/2
    khafre, khufu = ne-215.25/2, sw+230.3/2
    ratio = 230.3/215.25
    models = {"A": midpoint+ratio*(midpoint-sphinx),
              "B1": khufu+(khafre-sphinx), "B2": khufu+ratio*(khafre-sphinx)}
    return {name: dict(lat=29.98+y/110852, lon=31.1272+x/96486,
                       distance=np.hypot(x,y)) for name,(x,y) in models.items()}


def scan(path):
    CX, CY = g.centers()["GIZA_003"]
    x, y, z = terrain(path)
    rows = {str(r): peak(x, y, z, r) for r in (75, 100, 150, 225)}
    for name, point in geometry().items():
        a,b = transform(g.WGS, g.UTM, [point["lon"]], [point["lat"]])
        rows[name] = peak(x-(a[0]-CX), y-(b[0]-CY), z, 75)
    for r in (75, 150):
        checks = []
        for a, b in zip(x, y):
            if np.hypot(a, b) <= 250:
                p = peak(x-a, y-b, z, r)
                checks.append(dict(peak=p["peak"], east=a+p["east"], north=b+p["north"]))
        rows[f"search_{r}"] = dict(count=len(checks), maximum=max(checks, key=lambda q:q["peak"]))
    return rows


def signals():
    CX, CY = g.centers()["GIZA_003"]
    index = g.validate()
    results = {}
    for band, a, x, y in g.layers(index):
        if band in ("B08", "B11", "vv", "vh"):
            results[band] = {}
            for side in (150, 300, 450):
                v = [g.contrast(a, x-CX-i, y-CY-j, side)["delta"]
                     for i in (-50, 0, 50) for j in (-50, 0, 50)]
                results[band][str(side)] = dict(center=v[4], shifts=v)
    return results


def plot(data):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.7), layout="constrained")
    for ax, names, keys, title, unit in [
        (axes[0], ("COP30", "Skadi"), ("75","100","150","225"),
         "Máximo sobre el plano local", "Radio del núcleo (m)"),
        (axes[1], ("year2024", "year2025"), ("150","300","450"),
         "Radar VV · núcleo menos entorno", "Lado del cuadrado (m)")]:
        for name, color in zip(names, ("#036b70", "#ac4624")):
            values = [data[name][k]["peak"] if ax is axes[0] else
                      data[name]["vv"][k]["center"] for k in keys]
            ax.plot(list(map(int, keys)), values, "o-", lw=2, color=color, label=name.replace("year",""))
        ax.set_xticks(list(map(int, keys)))
        ax.axhline(0, color="#778899", lw=1)
        ax.grid(axis="y", alpha=.2)
        ax.set_title(title, pad=14)
        ax.set_xlabel(unit)
        ax.legend(frameon=False)
    axes[0].axhline(55, color="#965528", ls="--")
    axes[0].text(78, 51, "55 m propuestos")
    axes[0].set_ylabel("Altura residual (m)")
    axes[1].set_ylabel("Diferencia de medianas (unidades nativas)")
    fig.suptitle("GIZA-002   |   Candidato ONO   ·   29,9800° N   31,1272° E", weight="bold")
    fig.savefig(CFG / "comparacion.png", dpi=165)
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    if "--acquire" in sys.argv:
        import requests
        response = requests.get(URL, timeout=45)
        response.raise_for_status()
        HGT.write_bytes(gzip.decompress(response.content))
        with previous_year():
            g.acquire()
    assert g.read(CFG / "sites.json") == g.read(g.CONFIG / "sites.json")
    data = dict(geometry=geometry(), COP30=scan(g.OUT / "data.tif"), Skadi=scan(HGT), skadi_sha256=g.digest(HGT),
                year2025=signals(), inputs2025=g.validate())
    with previous_year():
        data.update(year2024=signals(), inputs2024=g.validate())
    g.write(CFG / "results.json", data)
    plot(data)
    for name in ("COP30", "Skadi"):
        print(name, data["geometry"], [data[name][key]["peak"] for key in geometry()])
    for year in ("year2024", "year2025"):
        for band, scales in data[year].items():
            print(year, band, [(s, round(v["center"],6), sum(t>0 for t in v["shifts"])) for s,v in scales.items()])


if __name__ == "__main__":
    main()
