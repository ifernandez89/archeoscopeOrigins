"""Season-matched retrospective B11 audit at the previously selected Karahan peak."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import spatial_engine as se

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmarks/karahan-audit"
CACHE = ROOT / "cache/karahan-audit"
CRS = "EPSG:32637"
PILOT = ROOT / "benchmarks/pilot-anatolia-tiwanaku"
SITE = se.read_json(PILOT/"pilot_targets.json")["targets"]["KARAHAN_TEPE"]
POINT = se.read_json(PILOT/"result_karahan_tepe.json")["top_hotspots_audited"][1]


def center():
    xy = se.to_utm_centers({"k":[SITE["lat"],SITE["lon"]]},CRS)["k"]
    return np.asarray(xy)+[POINT["offset_east_m"],POINT["offset_north_m"]]


def acquire():
    import planetary_computer as pc
    import pystac_client
    import time
    x,y = center()
    bbox = (x-520,y-520,x+520,y+520)
    manifest = OUT/"scenes.json"
    locked = se.read_json(manifest) if manifest.exists() else {}

    def year_data(year):
        for attempt in range(3):
            try:
                catalog = pystac_client.Client.open(se.STAC_API)
                params = dict(collections=["sentinel-2-l2a"])
                if locked.get(str(year)):
                    params.update(ids=locked[str(year)])
                else:
                    params.update(datetime=f"{year}-07-01/{year}-08-31",
                                  intersects={"type":"Point","coordinates":[POINT["lon"],POINT["lat"]]})
                items = [i for i in catalog.search(**params).items()
                         if "_R078_T37SEB_" in i.id and i.properties["eo:cloud_cover"]<15]
                selected = {}
                for item in sorted(items,key=lambda i:(i.properties["eo:cloud_cover"],i.id)):
                    selected.setdefault(item.id.split("_")[2][:8],item)
                chosen = list(selected.values())[:2]
                if locked.get(str(year)) and {i.id for i in chosen} != set(locked[str(year)]):
                    raise ValueError("Missing pinned scene")
                for item in chosen:
                    d = CACHE / item.id
                    path = d/"index.json"
                    idx = se.read_json(path) if path.exists() else {}
                    for band in ("B11","SCL"):
                        idx[band] = se._download_asset(pc,item,band,d/f"{band}.tif",CRS,bbox,idx.get(band))
                        se.write_json(path,idx)
                print(year,len(chosen),flush=True)
                return [i.id for i in chosen]
            except Exception as exc:
                print(year,type(exc).__name__,str(exc).split("?")[0][:100],flush=True)
                if attempt == 2:
                    raise
                time.sleep(2+attempt)
    with ThreadPoolExecutor(max_workers=4) as pool:
        years = list(range(2017,2026))
        se.write_json(manifest,dict(zip(years,pool.map(year_data,years))))


def audit():
    offsets = np.array([(x,y) for x in range(-360,361,120) for y in range(-360,361,120)
                        if np.hypot(x,y)>=240])
    points = center()+np.vstack(([0,0],offsets))
    results = []
    for year, ids in se.read_json(OUT/"scenes.json").items():
        for scene in ids:
            d = CACHE/scene
            idx = se.read_json(d/"index.json")
            for k in ("B11","SCL"):
                if idx[k]["scene"] != scene or se.sha256_file(d/f"{k}.tif") != idx[k]["sha256"]:
                    raise ValueError(scene)
            src, arr = se._load_masked_s2(d,"B11","SCL")
            with src:
                a,x,y = se._raster_points(src,arr,CRS)
            z = se.local_contrast(a,x,y,points)
            bg = z[1:][np.isfinite(z[1:])]
            row = dict(year=int(year),scene=scene,valid_controls=len(bg),
                       sha256={k:v["sha256"] for k,v in idx.items()})
            if np.isfinite(z[0]) and len(bg)>=20:
                row.update(delta_dn=z[0],control_median=float(np.median(bg)),
                           absolute_percentile=round(100*float(np.mean(abs(bg)<=abs(z[0]))),1))
            results.append(row)
            print(scene[11:19],row.get("delta_dn"),row.get("absolute_percentile"))
    se.write_json(OUT/"contrasts.json",results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--acquire",action="store_true")
    if parser.parse_args().acquire:
        acquire()
    audit()
