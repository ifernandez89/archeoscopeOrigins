"""Acquire public physical layers only, without inventory access."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time
import numpy as np
import spatial_engine as se

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"benchmarks/discovery-001"
CACHE = ROOT/"cache/discovery-001"
D = se.read_json(OUT/"design.json")
CRS = D["crs"]


def center(name):
    return np.array(se.to_utm_centers(D["centers"],CRS)[name])


def acquire(args, *, design=D, cache=CACHE, out=OUT, optical_bands=None):
    import planetary_computer as pc
    import pystac_client
    name,kind,year = args
    CRS = design["crs"]
    x,y = se.to_utm_centers(design["centers"], CRS)[name]
    r = design["side_m"]/2+300
    bbox = (x-r,y-r,x+r,y+r)
    zone = cache/name
    orbit = design.get("relative_orbit") if kind in ("ascending","descending") else None
    suffix = f"_r{orbit}" if orbit else ""
    row = design.get("landsat_row") if kind == "ls" else None
    if row:
        suffix = f"_row{row}"
    path = zone/f"{kind}_{year}{suffix}.json"
    if path.exists():
        return se.read_json(path)
    collection,bands = {
        "dem":("cop-dem-glo-30",["data"]),
        "esa":("esa-worldcover",["map"]),
        "s2":("sentinel-2-l2a",optical_bands or ["B08","B11","B12","SCL"]),
        "ls":("landsat-c2-l2",["lwir11","qa_pixel"]),
        "ascending":("sentinel-1-rtc",["vv","vh"]),
        "descending":("sentinel-1-rtc",["vv","vh"])}[kind]
    pin = out/"scenes.json"
    locked = se.read_json(pin)[name].get(f"{kind}_{year}") if pin.exists() else None
    for attempt in range(3):
        try:
            params = dict(collections=[collection],bbox=list(se.transform_bounds(CRS,se.WGS,*bbox)))
            if year:
                params["datetime"]=f"{year}-05-01/{year}-09-30"
            if kind in ("ascending","descending"):
                params["query"]={"sat:orbit_state":{"eq":kind}}
                if orbit:
                    params["query"]["sat:relative_orbit"] = {"eq": orbit}
            if locked:
                params=dict(collections=[collection],ids=[locked])
            cat = pystac_client.Client.open(se.STAC_API)
            items = list(cat.search(**params).items())
            if row:
                items = [it for it in items if int(it.properties["landsat:wrs_row"]) == row]
            if kind in ("ls","s2"):
                items.sort(key=lambda it:(it.properties.get("eo:cloud_cover",100),it.id))
            else:
                items.sort(key=lambda it:it.id if kind=="esa" else str(it.datetime),reverse=True)
            for item in items[:12]:
                if kind=="esa" and "2021" not in item.id:
                    continue
                if not set(bands)<=set(item.assets):
                    continue
                idx = {}
                try:
                    for band in bands:
                        key = {"dem":"cop30_data","esa":"esa_worldcover_2021","ls":f"ls_summer_{band}_{year}",
                               "s2":f"s2_{band}_{year}"}.get(kind,f"s1_{kind}_{band}_{year}")
                        idx[key] = se._download_asset(pc,item,band,zone/f"{key}{suffix}.tif",CRS,bbox)
                    se.write_json(path,idx)
                    print(name,kind,year,item.id,flush=True)
                    return idx
                except ValueError:
                    continue
            raise ValueError("No usable item")
        except Exception as e:
            print(name,kind,year,type(e).__name__,str(e).split("?")[0][:65],flush=True)
            if attempt==2:
                raise
            time.sleep(3)


if __name__=="__main__":
    jobs = [(name,k,year) for name in D["centers"] for k in ("dem","esa","ascending","descending","ls","s2")
            for year in ([0] if k in ("dem","esa") else D["years"])]
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(acquire,jobs))
    scenes={}
    for name in D["centers"]:
        idx={}
        scenes[name]={}
        for (n,k,year),data in zip(jobs,results):
            if n==name:
                idx.update(data)
                scenes[name][f"{k}_{year}"]=next(iter(data.values()))["scene"]
        se.write_json(CACHE/name/"index.json",idx)
    se.write_json(OUT/"scenes.json",scenes)
