"""Retrospective inspection budgets, stratified by the six held-out regions."""
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "benchmarks/validation-002"


def budget(rows, key, k):
    regions = sorted({r["region"] for r in rows})
    picked, expected, counts = [], 0., {}
    for region in regions:
        subset = [r for r in rows if r["region"] == region]
        if len(subset) < k or any(r[key] is None for r in subset):
            raise ValueError(f"Missing scores in {region}")
        ranked = sorted(subset, key=lambda r: -r[key])
        if len(ranked)>k and ranked[k-1][key] == ranked[k][key]:
            raise ValueError(f"Ambiguous cutoff in {region}")
        picked.extend(ranked[:k])
        counts[region] = sum(r["is_archaeological"] for r in ranked[:k])
        expected += k * sum(r["is_archaeological"] for r in subset)/len(subset)
    return dict(n=len(picked), hits=sum(counts.values()), random_expected=expected,
                categories=dict(Counter(r["category"] for r in picked)),
                by_region=counts, ids=[r["site_id"] for r in picked])


def main():
    result = json.loads((DIR / "results.json").read_text())
    features = (ROOT / "cache/validation-002/blind_features.json").read_bytes()
    if hashlib.sha256(features).hexdigest() != result["blind_sha256"]:
        raise ValueError("Feature hash mismatch")
    blind = json.loads(features)
    rows = result["per_site"]
    for r in rows:
        r["abs_relief"] = abs(blind["sites"][r["site_id"]]["years"]["2024"]["relief"])
    out = {"sha256":result["blind_sha256"], "worldcover":sum(
        "esa_worldcover_2021" in v for v in blind["provenance"].values())}
    for key in ("raw_loro_persistent","adj_loro_persistent","abs_relief"):
        out[key] = [budget(rows,key,k) for k in (1,2,3)]
        subset = [r for r in rows if r["category"] != "visible_monument"]
        out[key+"_without_visible"] = [budget(subset,key,k) for k in (1,2,3)]
        print("Without visible", [x["hits"] for x in out[key+"_without_visible"]])
        print(key, [x["hits"] for x in out[key]], out[key][1]["categories"])
    (DIR/"inspection.json").write_text(json.dumps(out,indent=2),encoding="utf8")


if __name__ == "__main__":
    main()
