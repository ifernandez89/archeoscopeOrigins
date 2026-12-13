"""Read the external SMR only after verifying the frozen prediction ledger."""
import argparse
from collections import Counter
import numpy as np
import requests
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from discovery_freeze import CACHE, OUT, D, CRS, PROFILE, center, grid, digest, se

SERVICE = "https://services-eu1.arcgis.com/HyjXgkV6KGMSF3jt/arcgis/rest/services/SMROpenData/FeatureServer/0/query"


def verified():
    lock = se.read_json(OUT/"freeze.json")
    data = se.read_json(CACHE/"predictions.json")
    if (digest(data)!=lock["sha256"] or data["design"]!=D or
        data["protocol"]!=digest((OUT/"protocol.md").read_text(encoding="utf-8-sig")) or
        data["profile"]!=digest(se.read_json(PROFILE))):
        raise ValueError("Frozen design or predictions changed")
    return data["regions"]


def reference(name):
    path = CACHE/name/"smr.json"
    if not path.exists():
        x,y = center(name)
        r = D["side_m"]/2
        w,s,e,n = se.transform_bounds(CRS,se.WGS,x-r,y-r,x+r,y+r)
        fields = "ENTITY_ID,LATITUDE,LONGITUDE,MONUMENT_CLASS"
        where = f"LATITUDE BETWEEN {s:.7f} AND {n:.7f} AND LONGITUDE BETWEEN {w:.7f} AND {e:.7f}"
        response = requests.get(SERVICE,params=dict(where=where,outFields=fields,
                                returnGeometry="false",f="json"),timeout=60)
        response.raise_for_status()
        obj = response.json()
        if "features" not in obj or obj.get("exceededTransferLimit"):
            raise ValueError(str(obj.get("error","Truncated inventory")))
        se.write_json(path,[i["attributes"] for i in obj["features"]])
    rows = se.read_json(path)
    sites = {}
    for row in rows:
        kind = (row["MONUMENT_CLASS"] or "").lower()
        if "redundant" in kind or "non-archaeological" in kind or "not an antiquity" in kind:
            continue
        if not row["ENTITY_ID"]:
            raise ValueError("Missing identifier")
        sites[row["ENTITY_ID"]] = [row["LATITUDE"],row["LONGITUDE"]]
    if not sites:
        raise ValueError("No inventory for "+name)
    coords = np.array(list(se.to_utm_centers(sites,CRS).values()))
    inside = coords[np.max(abs(coords-center(name)),axis=1)<=D["side_m"]/2]
    if not len(inside):
        raise ValueError("No in-bounds records")
    return inside,digest(rows)


def matches(points,refs,limit):
    distances = cdist(points,refs)
    cost = np.where(distances<=limit,distances,(len(points)+1)*(limit+1))
    i,j = linear_sum_assignment(cost)
    return set(i[distances[i,j]<=limit].tolist())


def compare(name,region,photo=None):
    pts = grid(name)
    methods = dict(region["methods"])
    if photo is not None:
        ids = photo[name]
        if (len(ids)!=D["budget"] or not set(ids)<=set(region["eligible"]) or
                np.any((cdist(pts[ids],pts[ids])+1e6*np.eye(len(ids)))<D["min_spacing_m"])):
            raise ValueError("Invalid photo picks")
        methods["photo"] = ids
    refs,sha = reference(name)
    stats={}
    for method,ids in methods.items():
        points=pts[ids]
        hit = matches(points,refs,D["match_m"])
        flags = Counter()
        for i,(x,y) in enumerate(points):
            if i in hit:
                continue
            frac=se.extract_lulc_features(CACHE/name,CRS,x,y,radius_m=100).get("esa_built_frac")
            flags["unknown" if frac is None else "built" if frac>=D["worldcover_built_fraction"] else "other"]+=1
        stats[method]=dict(hits=len(hit),precision=len(hit)/len(ids),recall=len(hit)/len(refs),
                           per_km2=len(hit)/(D["side_m"]/1000)**2,unmatched_context=dict(flags))
    return dict(references=len(refs),reference_sha256=sha,coverage=region["coverage"],methods=stats)


def decision(regions):
    names = list(next(iter(regions.values()))["methods"])
    totals={m:sum(r["methods"][m]["hits"] for r in regions.values()) for m in names}
    best=max(v for k,v in totals.items() if k!="fusion")
    wins=sum(r["methods"]["fusion"]["hits"]>max(v["hits"] for k,v in r["methods"].items()
             if k!="fusion") for r in regions.values())
    complete=all(r["coverage"]>=D["minimum_coverage"] for r in regions.values())
    passes = totals["fusion"]>=max(1,best*D["improvement"]) and wins>=2
    return dict(hits=totals,records=sum(r["references"] for r in regions.values()),wins=wins,
                status="incomplete" if not complete else "pending_external_review" if passes else "stop",
                photo_included="photo" in totals,modern_false_positives_verified=False)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--photo")
    args=ap.parse_args()
    data=verified()
    photo=se.read_json(se.Path(args.photo)) if args.photo else None
    regions={n:compare(n,r,photo) for n,r in data.items()}
    report=dict(regions=regions,summary=decision(regions))
    se.write_json(OUT/("reviewed.json" if photo else "results.json"),report)
    print(report["summary"])
