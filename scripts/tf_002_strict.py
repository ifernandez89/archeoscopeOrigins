"""Offline, high-specificity screen for persistent heat and radar anomalies."""
import numpy as np
import tf_002 as t
import tf_002_deep_probe as probe
import spatial_engine as se

OUT = t.OUT/"strict"


def audit(grid, metadata, elevation, relief, blocks, eligible, deltas, score, transform):
    eco = probe.DEEP_CACHE/"ecostress"
    sat = probe.DEEP_CACHE/"pc_sat"
    records = se.read_json(eco/"manifest.json")
    nights = {}
    for rec in records:
        day = rec["datetime_utc"][:10]
        cloud = eco/rec["files"]["cloud"]
        if not cloud.is_file():
            raise FileNotFoundError(cloud)
        lst = probe._reproject_to_tf_grid(eco/rec["files"]["LST"], transform,
                                          mask_path=cloud, mask_mode="eco_cloud")
        nights[day] = (rec["season"], t.contrast(lst))
    radar = se.read_json(sat/"manifest.json")["s1_descending"]
    radar = [r for r in radar if r.get("relative_orbit")==96]
    desc = [t.contrast(probe._reproject_to_tf_grid(
        sat/r["assets"]["vv"]["file"], transform, radar=True)) for r in radar]
    bare = (blocks==60).mean((1,3))
    trees = (blocks==10).mean((1,3))
    dy,dx = np.gradient(elevation)
    layers = [elevation,relief,dy,dx,bare,trees,bare-t.contrast(bare),trees-t.contrast(trees)]
    rows,cols = np.indices(score.shape)
    output = []
    for p in zip(*np.where(score>=2)):
        distance = np.sqrt(sum(((a-a[p])/s)**2 for a,s in
                               zip(layers,[300,40,20,20,.25,.25,.25,.25])))
        pool = eligible & (np.hypot(rows-p[0],cols-p[1])>=8) & (distance<=2)
        controls = []
        for k in np.argsort(np.where(pool,distance,np.inf).ravel()):
            q = np.unravel_index(k, score.shape)
            if not pool[q]:
                break
            if all(np.hypot(q[0]-u,q[1]-v)>=5 for u,v in controls):
                controls.append(q)
            if len(controls)==40:
                break
        idx = tuple(np.array(controls,dtype=int).reshape(-1,2).T)
        def check(a):
            sample = a[idx]
            sample = sample[np.isfinite(sample)]
            if not np.isfinite(a[p]) or len(sample)<15:
                return None
            med = np.median(sample)
            mad = np.median(abs(sample-med))*1.4826
            return [round(float(a[p]),3),round(float(a[p]-med),3),
                    round(float(mad),3),len(sample)]
        night = {day:check(a) for day,(_,a) in nights.items()}
        day = [check(a) for a in deltas["thermal_K"]]
        vv = [check(a) for a in [*deltas["vv_dB"],*desc]]
        reasons = classify(night, {d:s for d,(s,_) in nights.items()}, day, vv)
        output.append(dict(rc=list(map(int,p)), score=round(float(score[p]),3),
                           controls=len(controls), night=night, day=day, vv=vv,
                           reasons=reasons, status="hold" if reasons else "manual_review"))
    from collections import Counter
    counts = dict(Counter(r for row in output for r in row["reasons"]))
    summary = dict(total=len(output), manual=sum(not r["reasons"] for r in output),
                   reasons=counts, descending=[r["scene"] for r in radar])
    print(summary)
    print([r for r in output if r["rc"]==[151,96]])
    se.write_json(OUT/"audit.json",dict(summary=summary,cells=output))


def classify(night, seasons, day, vv):
    reasons = []
    valid = [d for d,v in night.items() if v is not None]
    if len(valid)<4 or len({seasons[d] for d in valid})<2:
        reasons.append("night_insufficient")
    else:
        hits = [d for d in valid if night[d][0]>=1 and night[d][1]>=max(1,3*night[d][2])]
        if len(hits)<.8*len(valid) or len({seasons[d] for d in hits})<2:
            reasons.append("night_not_exceptional")
    if len(day)<3 or None in day:
        reasons.append("day_insufficient")
    elif not all(a>0 and b>=max(1,3*c) for a,b,c,_ in day):
        reasons.append("day_not_exceptional")
    if len(vv)<4 or None in vv:
        reasons.append("radar_insufficient")
    elif not any(all(sign*a>0 and sign*b>=max(2,3*c) for a,b,c,_ in vv) for sign in (-1,1)):
        reasons.append("radar_not_exceptional")
    return reasons


if __name__=="__main__":
    t.scan(audit)
