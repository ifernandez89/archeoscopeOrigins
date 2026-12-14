"""Independent seasonal follow-up for TF-002-01."""
from concurrent.futures import ThreadPoolExecutor
import sys
import numpy as np
import tf_002 as t
import spatial_engine as se

ZONE = t.CACHE/t.SITE
OUT = t.OUT/"followup"

DATES = [(y,"winter") for y in (2018,2020,2021,2023,2024,2025)] + [(y,"summer") for y in (2020,2023,2024)]


def fetch(job):
    import planetary_computer as pc
    import pystac_client
    year, season = job
    path = ZONE/f"{season}_{year}.json"
    if path.exists():
        return
    x,y = se.to_utm_centers(t.DESIGN["centers"], t.CRS)[t.SITE]
    bbox = (x-10300,y-10300,x+10300,y+10300)
    start,end = ("01-01","02-28") if season=="winter" else ("07-01","08-31")
    cat = pystac_client.Client.open(se.STAC_API)
    items = cat.search(collections=["landsat-c2-l2"], intersects=dict(type="Point",
        coordinates=[-16.68927,28.28949]), datetime=f"{year}-{start}/{year}-{end}").items()
    items = sorted((it for it in items if it.id.startswith(("LC08_L2SP","LC09_L2SP"))),
                   key=lambda it: (it.properties["eo:cloud_cover"],it.id))
    for it in items[:3]:
        try:
            batch = {b:se._download_asset(pc,it,b,ZONE/f"{it.id}_{b}.tif",t.CRS,bbox)
                     for b in ("qa_pixel","lwir11")}
            se.write_json(path,batch)
            print(it.id,flush=True)
            return
        except Exception as exc:
            print(it.id,type(exc).__name__,flush=True)
    print("missing",job,flush=True)


if __name__ == "__main__" and "--fetch" in sys.argv:
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch,DATES))


def analyze(grid, metadata, elev, relief, blocks, eligible, deltas, score, transform):
    import rasterio as rio

    latlon = se.to_utm_centers({"p":[28.289490,-16.689270]},t.CRS)["p"]
    p = rio.transform.rowcol(transform,*latlon)
    TARGET = tuple(p)
    assert round(score[TARGET],3)==4.64
    bare = (blocks==60).mean((1,3))
    tree = (blocks==10).mean((1,3))
    dy,dx = np.gradient(elev)
    features = dict(z=elev, relief=relief, east=dx, south=dy, bare=bare, tree=tree,
                    surrounding_bare=bare-t.contrast(bare), surrounding_tree=tree-t.contrast(tree))
    scales = [300,40,20,20,.25,.25,.25,.25]
    distance = np.sqrt(sum(((a[TARGET]-a)/s)**2 for a,s in zip(features.values(),scales)))
    rows, cols = np.indices(score.shape)
    pool = eligible & (np.hypot(rows-p[0],cols-p[1])>=8) & (abs(elev-elev[TARGET])<=500)
    controls = []
    for q in zip(*np.unravel_index(np.argsort(distance.ravel()),score.shape)):
        if not pool[q] or any(np.hypot(q[0]-u,q[1]-v)<5 for u,v in controls):
            continue
        controls.append(tuple(map(int,q)))
        if len(controls)==20:
            break
    idx = tuple(np.array(controls).T)
    def describe(a):
        sample = a[idx]
        sample = sample[np.isfinite(sample)]
        return dict(target=round(float(a[TARGET]),3) if np.isfinite(a[TARGET]) else None,
                    n=len(sample), median=round(float(np.median(sample)),3) if len(sample) else None,
                    below=int(sum(sample<a[TARGET])) if np.isfinite(a[TARGET]) else None)
    summary = dict(controls=controls, terrain={k:describe(a) for k,a in features.items()},
                   original={k:[describe(a) for a in stack] for k,stack in deltas.items()})
    print(summary["terrain"],summary["original"])
    scenes, tests = {}, {}
    for year,season in DATES:
        path = ZONE/f"{season}_{year}.json"
        if not path.exists():
            continue
        batch = se.read_json(path)
        for key,item in batch.items():
            if se.sha256_file(ZONE/item["file"]) != item["sha256"]:
                raise ValueError(key)
        metadata.update(batch)
        scene = batch["lwir11"]["scene"]
        scenes[scene] = batch
        a = grid("lwir11","qa_pixel")*.00341802
        delta = t.contrast(a)
        tests[scene] = describe(delta)
        print(scene, tests[scene])
    for y in t.YEARS:
        key = f"s1_ascending_vh_{y}"
        summary[f"VH_{y}"] = describe(t.contrast(grid(key,radar=True)))
    print([summary[f"VH_{y}"] for y in t.YEARS])
    se.write_json(OUT/"results.json",dict(**summary, tests=tests, scenes=scenes))


if __name__ == "__main__" and "--fetch" not in sys.argv:
    t.scan(analyze)



def detail():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import rasterio as rio
    from rasterio.warp import reproject, Resampling
    from matplotlib.patches import Rectangle
    x,y = se.to_utm_centers({"p":[28.289490,-16.68927]},t.CRS)["p"]
    def layer(filename, step=10):
        n = 600//step
        a = np.empty((n,n),float)
        with rio.open(ZONE/filename) as src:
            reproject(rio.band(src,1),a,dst_transform=rio.transform.from_origin(x-300,y+300,step,step),
                      dst_crs=t.CRS,dst_nodata=np.nan,resampling=Resampling.nearest if "qa_pixel" in filename else Resampling.average)
        return a
    thermal = []
    for year in (2020,2023,2024):
        meta = se.read_json(ZONE/f"summer_{year}.json")
        a = layer(meta["lwir11"]["file"],30)*.00341802
        qa = layer(meta["qa_pixel"]["file"],30)
        a[~np.isfinite(qa) | ((np.nan_to_num(qa).astype(int) & 63)!=0)] = np.nan
        thermal.append(a-np.nanmedian(a))
    vv = np.median([10*np.log10(layer(f"s1_ascending_vv_{y}_r162.tif")) for y in t.YEARS],axis=0)

    fig,axs = plt.subplots(1,3,figsize=(12,4.5))
    for ax,a,title,cmap in zip(axs,[plt.imread(t.OUT/"ortho1.jpg"),np.nanmedian(thermal,axis=0),vv],
          ["Ortofoto PNOA / IGN","Agosto | contraste local (K)","Radar VV (dB)"],[None,"inferno","viridis"]):
        extent = 200 if cmap is None else 300
        im = ax.imshow(a,extent=(-extent,extent,-extent,extent),cmap=cmap)
        ax.add_patch(Rectangle((-50,-50),100,100,fill=False,edgecolor="cyan",lw=1.5))
        ax.set(xlim=(-200,200),ylim=(-200,200),title=title,xlabel="Este (m)")
        if cmap:
            fig.colorbar(im,ax=ax,orientation="horizontal",pad=.19,fraction=.05)
    axs[0].set_ylabel("Norte (m)")
    fig.tight_layout()
    fig.savefig(OUT/"detail.png",dpi=105)


if __name__ == "__main__" and "--fetch" not in sys.argv:
    detail()
