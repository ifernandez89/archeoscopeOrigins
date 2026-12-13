"""Post-freeze descriptive null, with the original mask, budget and spacing."""
import numpy as np
from scipy.spatial import cKDTree
from discovery_evaluate import verified,reference,grid,D,se,OUT,CACHE,CRS


def simulate(n=10000):
    # At spacing > 2R no two selected centres can share a record.
    if D["min_spacing_m"]<=2*D["match_m"]:
        raise ValueError("Use full bipartite matching")
    rng=np.random.default_rng(88401)
    total=np.zeros(n,int)
    diagnostics={}
    report=se.read_json(OUT/"results.json")
    for name,region in verified().items():
        refs,sha=reference(name)
        if sha!=report["regions"][name]["reference_sha256"]:
            raise ValueError("Changed inventory")
        xy=grid(name)
        pts=xy[region["eligible"]]
        near=cKDTree(refs).query(pts)[0]<=D["match_m"]
        counts=np.zeros(n,int)
        selected=np.empty((n,D["budget"],2))
        for j in range(D["budget"]):
            pending=np.arange(n)
            while pending.size:
                ids=rng.integers(len(pts),size=len(pending))
                dist2=np.sum((selected[pending,:j]-pts[ids,None,:])**2,axis=2)
                ok=(dist2>=D["min_spacing_m"]**2).all(axis=1)
                selected[pending[ok],j]=pts[ids[ok]]
                counts[pending[ok]]+=near[ids[ok]]
                pending=pending[~ok]
        total+=counts
        usable={}
        for year in D["years"]:
            folder=CACHE/name
            src,arr=se._load_masked_s2(folder,f"s2_B11_{year}",f"s2_SCL_{year}")
            with src:
                values,x,y=se._raster_points(src,arr,CRS)
            usable[str(year)]=int(np.isfinite(se.local_contrast(values,x,y,xy)).sum())
        diagnostics[name]=dict(mean_hits=float(counts.mean()),eligible_records=int(
            (cKDTree(pts).query(refs)[0]<=D["match_m"]).sum()),usable_B11_centers=usable)
    result=dict(simulations=n,seed=88401,mean=float(total.mean()),at_least_one=float(np.mean(total>=1)),
                quantiles=np.percentile(total,[2.5,50,97.5]).tolist(),histogram=np.bincount(total).tolist(),
                regions=diagnostics)
    print(result)
    se.write_json(OUT/"null.json",result)


if __name__=="__main__":
    simulate()
