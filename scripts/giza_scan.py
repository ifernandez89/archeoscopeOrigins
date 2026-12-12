"""GIZA-003. Detect local contrasts before reading the geometric predictions."""
import numpy as np
from scipy.spatial import cKDTree
from giza_relief import g, previous_year, CFG

OUT = CFG.with_name("giza-003")
BANDS = ("vv", "vh", "B08", "B11")
TARGET = "GIZA_003"


def grid(limit):
    a = np.arange(-limit, limit+1, 20)
    return np.stack(np.meshgrid(a, a), axis=-1).reshape(-1, 2)


def local(values, xy, points, radius=60, plane=False):
    tree = cKDTree(xy)
    result = np.full(len(points), np.nan)
    for i, center in enumerate(points):
        ids = tree.query_ball_point(center, 2*radius)
        delta = xy[ids]-center
        inside = np.sum(delta**2, axis=1) <= radius**2
        z = values[ids]
        valid = np.isfinite(z)
        if any(np.sum(valid & m) < max(9, .8*m.sum()) for m in (inside, ~inside)):
            continue
        if plane:
            design = np.column_stack((delta, np.ones(len(z))))
            ring = valid & ~inside
            fit = np.linalg.lstsq(design[ring], z[ring], rcond=None)[0]
            result[i] = np.median((z-design@fit)[valid & inside])
        else:
            result[i] = np.median(z[inside & valid])-np.median(z[~inside & valid])
    return result


def measure(points, year, radius=60):
    fields = {}
    for band, a, x, y in g.layers(g.validate()):
        if band in BANDS or band == "data":
            key = "relief" if band == "data" else f"{band}_{year}"
            fields[key] = local(a, np.column_stack((x,y)), points, radius, plane=band=="data")
    return fields


def score(fields):
    scaled, scales = [], {}
    for band in BANDS:
        for year in (2024, 2025):
            key = f"{band}_{year}"
            z = fields[key]
            scale = float(np.nanmedian(abs(z)))
            if not np.isfinite(scale) or scale <= 0:
                raise ValueError(key)
            scales[key] = scale
            scaled.append(z/scale if band in ("vv", "vh") else -z/scale)
    return np.min(scaled, axis=0), scales


def scan():
    offsets = grid(300)
    centers = g.centers()
    points = np.vstack([offsets+xy for xy in centers.values()])
    fields = measure(points, 2025)
    with previous_year():
        fields.update(measure(points, 2024))
    fields["score"], scales = score(fields)
    return {site: {k:v.reshape(len(centers),-1)[i] for k,v in fields.items()}
            for i,site in enumerate(centers)}, scales


def compare(fields, predictions):
    offsets = grid(300)
    scores = fields["score"]
    ok = np.isfinite(scores)
    shifts = grid(180)
    # Use only translations whose entire sampled footprint is valid.
    dist = cKDTree(predictions).query(offsets)[0]
    footprint = offsets[dist <= 40]
    idx = cKDTree(offsets).query(shifts[:,None,:]+footprint)[1]
    maxima = np.max(scores[idx], axis=1)
    best = int(np.nanargmax(scores))
    hits = offsets[scores > 0]
    return dict(valid=int(ok.sum()), hits=len(hits), best_xy=offsets[best].tolist(),
                best_score=scores[best], best_distance_m=dist[best],
                near_hits=int(np.sum((dist<=40)&(scores>0))),
                near_max=nullable(maxima[len(shifts)//2]),
                valid_shifts=int(np.isfinite(maxima).sum()), matching_shifts=int((maxima>0).sum()),
                nearest_hit_m=cKDTree(hits).query(predictions)[0].tolist() if len(hits) else None)


def nullable(x):
    return float(x) if np.isfinite(x) else None


def plot(f, pred):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2,3,figsize=(13,9),layout="constrained")
    for ax,key in zip(axes.flat, (*BANDS,"relief","score")):
        z = (f[key+"_2024"]+f[key+"_2025"])/2 if key in BANDS else f[key]
        scale = np.nanpercentile(abs(z),98) or 1
        im = ax.imshow(z.reshape(31,31), origin="lower", extent=(-310,310,-310,310),
                       cmap="RdBu_r", vmin=-scale,vmax=scale, interpolation="nearest")
        fig.colorbar(im,ax=ax,shrink=.75)
        ax.scatter(*pred.T, s=46, facecolors="none", edgecolors="black",linewidth=1.2)
        if key=="score":
            ax.scatter(*grid(300)[f[key]>0].T, marker="+",s=20,color="#00804c")
        ax.set_title({"relief":"COP30 · mediana residual (m)", "score":"Coincidencia · mínimo normalizado"}.get(key,key))
        ax.set(xlim=(-300,300),ylim=(-300,300),xlabel="Este (m)",ylabel="Norte (m)")
    fig.suptitle("GIZA-003   |   Contrastes locales 2024–2025   ·   ○ predicciones   + ocho signos coincidentes",weight="bold")
    fig.savefig(OUT/"mapa.png",dpi=145)
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    maps, scales = scan()
    geo = g.read(CFG/"geometry.json")["models"]
    lat = [v["lat"] for v in geo.values()]
    lon = [v["lon"] for v in geo.values()]
    pred = np.column_stack(g.transform(g.WGS,g.UTM,lon,lat))-g.centers()[TARGET]
    results = {site:compare(fields,pred) for site,fields in maps.items()}
    ref = results[TARGET]["near_max"]
    if ref is None:
        raise ValueError("Insufficient target coverage")
    offsets = grid(300)
    f = maps[TARGET]
    exact = {}
    centers = pred + g.centers()[TARGET]
    for radius in (60, 90, 120):
        samples = measure(centers, 2025, radius)
        with previous_year():
            samples.update(measure(centers, 2024, radius))
        exact[radius] = {label:{key:nullable(z[i]) for key,z in samples.items()}
                         for i,label in enumerate(geo)}
        print(radius, [sum((z[i]>0 if key.startswith("v") else z[i]<0)
                           for key,z in samples.items() if key!="relief") for i in range(len(pred))])
    extrema = {}
    for key,z in f.items():
        i = int(np.nanargmin(z) if key.startswith("B") else np.nanargmax(z))
        extrema[key] = dict(xy=offsets[i].tolist(), value=z[i])
    g.write(OUT/"summary.json",dict(sites=results,scales=scales,extrema=extrema,exact=exact,
                                  predictions=dict(zip(geo,pred.tolist()))))
    np.savetxt(OUT/"grid.csv",np.column_stack((offsets,*f.values())),delimiter=",",
               header="east,north,"+",".join(f),comments="",fmt="%.9g")
    plot(f,pred)
    print(results)


if __name__ == "__main__":
    main()
