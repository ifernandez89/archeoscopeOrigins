"""Freeze physical predictions and comparators without loading archaeological records."""
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import numpy as np
from discovery_acquire import CACHE, OUT, D, ROOT, CRS, se, center

PROFILE = ROOT/"benchmarks/validation-002/calibration_profile_v2.json"


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def grid(name):
    half = D["side_m"]/2
    axis = np.arange(-half+D["step_m"]/2,half,D["step_m"])
    return center(name)+np.stack(np.meshgrid(axis,axis),axis=-1).reshape(-1,2)


def select(points,order,n,spacing):
    picked=[]
    for i in order:
        if all(np.sum((points[i]-points[j])**2)>=spacing**2 for j in picked):
            picked.append(int(i))
            if len(picked)==n:
                return picked
    raise ValueError("Insufficient spatially separated cells")


def region(name):
    folder = CACHE/name
    idx = se.read_json(folder/"index.json")
    for k,v in idx.items():
        if se.sha256_file(folder/v["file"])!=v["sha256"]:
            raise ValueError(k)
    pts = grid(name)
    prof = se.read_json(PROFILE)["scorer"]
    model = se.RobustCalibratedScorer(prof["feature_names"],prof["ridge"],prof["clip_z"])
    model.medians_,model.scales_,model.inv_cov_=prof["medians"],prof["scales"],np.array(prof["inv_cov"])
    years=[]
    for year in D["years"]:
        layers = se.extract_layers_for_year(folder,idx,CRS,year)
        keep = {"B08","B11","B12","swir_ratio","lwir_summer","relief","sar_asc_vv_db",
                "sar_desc_vv_db","sar_asc_vh_vv_db","sar_desc_vh_vv_db"}
        meas = se.measure_points_for_year({k:v for k,v in layers.items() if k in keep},pts)
        meas["sar_vv_db"] = meas["sar_dual_vv_db"]
        meas["sar_vh_vv_db"] = meas["sar_dual_vh_vv_db"]
        years.append(meas)
    score = model.score_multitemporal(*years,min_valid_fraction=D["min_features"]/8)["persistent_score"]
    common = np.isfinite(model.transform_z(years[0])) & np.isfinite(model.transform_z(years[1]))
    relief = abs(years[0]["relief"])
    valid = np.isfinite(relief)&np.isfinite(score)&(common.sum(axis=1)>=D["min_features"])&common[:,2:6].all(axis=1)
    ids = np.flatnonzero(valid)
    rng = np.random.default_rng(D["seed"]+sorted(D["centers"]).index(name))
    orders = {"fusion":ids[np.argsort(-score[ids],kind="stable")],
              "terrain":ids[np.argsort(-relief[ids],kind="stable")],"random":rng.permutation(ids)}
    picks={k:select(pts,v,D["budget"],D["min_spacing_m"]) for k,v in orders.items()}
    print(name,len(ids),flush=True)
    return dict(coverage=float(valid.mean()), eligible=ids.tolist(), methods=picks,
                inputs={k:v["sha256"] for k,v in idx.items()})


def freeze():
    with ProcessPoolExecutor(3) as pool:
        regions = dict(zip(D["centers"],pool.map(region,D["centers"])))
    data=dict(design=D,protocol=digest((OUT/"protocol.md").read_text(encoding="utf-8-sig")),
              profile=digest(se.read_json(PROFILE)),regions=regions)
    lock = OUT/"freeze.json"
    if lock.exists() and se.read_json(lock)["sha256"]!=digest(data):
        raise ValueError("Conflicting frozen run")
    se.write_json(CACHE/"predictions.json",data)
    se.write_json(lock,dict(sha256=digest(data),coverage={n:r["coverage"] for n,r in regions.items()}))
    print(digest(data))


if __name__=="__main__":
    freeze()
