"""Retrospective region-stratified comparison. See benchmarks/validation-003/protocol.md."""
import argparse
import hashlib
from itertools import product
import numpy as np
from scipy.stats import rankdata
import spatial_engine as se
from morphology_engine import describe
from inspection_budget import ROOT, DIR

OUT = ROOT/"benchmarks/validation-003"
CACHE = ROOT/"cache/validation-002"
MODELS = ["M0","M1","M2","M3","M4","Shape","M5"]


def extract():
    frozen = se.read_json(CACHE/"blind_features.json")
    sites = se.read_json(DIR/"sites.json")
    records = {}
    for sid, site in sites.items():
        d = CACHE/sid
        record = {}
        for year in ("2024","2025"):
            b,mask = "s2_B08_"+year, "s2_SCL_"+year
            for k in (b,mask):
                if se.sha256_file(d/(k+".tif")) != frozen["provenance"][sid][k]["sha256"]:
                    raise ValueError(f"Bad checksum {sid}/{k}")
            src,img = se._load_masked_s2(d,b,mask)
            with src:
                if not np.allclose(src.res,(10,10)):
                    raise ValueError("Not native 10 m")
                x,y = se.transform(se.WGS,src.crs,[site["lon"]],[site["lat"]])
                col,row = ~src.transform * (x[0],y[0])
                i,j = round(row),round(col)
                patch = img[i-15:i+15,j-15:j+15]
                record[year] = describe(patch)
        records[sid] = record
    se.write_json(OUT/"shapes.json",records)


def pct(x):
    a = np.asarray(x,dtype=float)
    ok = np.isfinite(a)
    result = np.full(len(a),np.nan)
    result[ok] = (rankdata(a[ok])-.5)/max(1,ok.sum())
    return result


def sensor(rows, bands):
    annual = []
    for year in ("2024","2025"):
        ranks = [pct(np.abs(np.array([r["years"][year][b] for r in rows],float))) for b in bands]
        annual.append(np.ma.median(np.ma.masked_invalid(ranks),axis=0).filled(np.nan))
    return np.minimum(*annual)


def regional_scores(rows, ids, shapes, base):
    m4 = np.array([base[i] for i in ids])
    morph = np.array([min(v["score"] for v in shapes[i].values())
                      if all(shapes[i].values()) else np.nan for i in ids])
    scores = dict(M0=np.zeros(len(ids)),M1=np.abs([r["years"]["2024"]["relief"] for r in rows]),
                  M2=sensor(rows,["B08","B11","B12","swir_ratio"]),
                  M3=sensor(rows,["sar_vv_db","sar_vh_vv_db"]),M4=m4,Shape=morph,
                  M5=np.where(np.isfinite(morph),(pct(m4)+pct(morph))/2,pct(m4)))
    for key in ("M2","M3","Shape"):
        scores[key] = np.nan_to_num(scores[key],nan=-1.)
    return {k:np.round(v,12) for k,v in scores.items()}


def expected_hits(scores, labels, k):
    """Allocate the remaining inspection slots uniformly among ties at the cutoff."""
    threshold = np.sort(scores)[-k]
    above, tied = scores>threshold, scores==threshold
    return float(labels[above].sum()+(k-above.sum())*labels[tied].mean())


def compare(table, truth, exclude_visible):
    results = {}
    for model in MODELS:
        regions = {}
        for region,items in table.items():
            ids = [i for i in items if not exclude_visible or truth[i]["category"]!="visible_monument"]
            labels = np.array([truth[i]["is_archaeological"] for i in ids])
            scores = np.array([items[i][model] for i in ids])
            paired = scores[labels==1,None]-scores[labels==0]
            regions[region] = dict(n=len(ids), positives=int(labels.sum()),
                                   auc=float(((paired>0)+.5*(paired==0)).mean()),
                                   hits=[expected_hits(scores,labels,k) for k in (1,2,3)])
        results[model] = dict(regions=regions,macro_auc=np.mean([r["auc"] for r in regions.values()]),
                              hits=np.sum([r["hits"] for r in regions.values()],axis=0).tolist())
    return results


def sensitivity(results, baseline):
    # Resample whole regions in pairs, preserving all spatial dependencies inside each.
    regions = results["M5"]["regions"]
    delta = np.array([regions[r]["hits"][1]-results[baseline]["regions"][r]["hits"][1]
                      for r in regions])
    n = len(delta)
    samples = delta[np.array(list(product(range(n),repeat=n)))].sum(axis=1)
    return dict(delta=delta.sum(), paired_region_interval=np.percentile(samples,[2.5,97.5]).tolist(),
                leave_one_region_out=(delta.sum()-delta).tolist())


def evaluate():
    old = se.read_json(DIR/"results.json")
    if old["blind_sha256"] != se.sha256_file(CACHE/"blind_features.json"):
        raise ValueError("Stale V2 features")
    sites = se.read_json(CACHE/"blind_features.json")["sites"]
    shapes = se.read_json(OUT/"shapes.json")
    base = {r["site_id"]:r["raw_loro_persistent"] for r in old["per_site"]}
    table = {}
    for region in sorted(set(r["region"] for r in sites.values())):
        ids = sorted(i for i in sites if sites[i]["region"]==region)
        scores = regional_scores([sites[i] for i in ids],ids,shapes,base)
        table[region] = {sid:{m:float(scores[m][j]) for m in MODELS} for j,sid in enumerate(ids)}
    se.write_json(OUT/"scores.json",table)
    truth = se.read_json(DIR/"ground_truth.json")
    full = compare(table,truth,False)
    hidden = compare(table,truth,True)
    wins = [r for r in table if all(hidden["M5"]["regions"][r]["hits"][1]>
                                   hidden[m]["regions"][r]["hits"][1] for m in ("M1","M4"))]
    passed = len(wins)>=3 and all(hidden["M5"]["hits"][1]>=hidden[m]["hits"][1]+2 and
                                full["M5"]["hits"][1]>=full[m]["hits"][1] for m in ("M1","M4"))
    for name,results in [("full",full),("without_visible",hidden)]:
        for m,stats in results.items():
            print(name,m,stats["hits"],round(stats["macro_auc"],3))
    print("wins",wins,"passed",passed)
    se.write_json(OUT/"results.json",dict(full=full,without_visible=hidden,winning_regions=wins,
        exploratory_sensitivity={m:sensitivity(hidden,m) for m in ("M1","M4")},
        passed=passed,source_sha256=old["blind_sha256"],scores_sha256=se.sha256_file(OUT/"scores.json"),
        protocol_sha256=hashlib.sha256((OUT/"protocol.md").read_bytes()).hexdigest(),
        missing={m:sum(r[m]<0 for group in table.values() for r in group.values()) for m in ("M2","M3","Shape")}))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--extract",action="store_true")
    if parser.parse_args().extract:
        extract()
    evaluate()
