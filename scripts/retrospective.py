"""Build an intervention-relative library of matched seasonal observations."""
from datetime import datetime
from pathlib import Path
import csv
import json
from statistics import median

ROOT=Path(__file__).resolve().parents[1]/"benchmarks"
DIR=ROOT/"retrospective"


def pair(event, rows):
    groups={}
    for row in rows:
        if "delta_dn" not in row:
            continue
        date=datetime.strptime(row["scene"].split("_")[2][:8],"%Y%m%d")
        if date.year!=row["year"] or date.month not in event["months"]:
            raise ValueError("Invalid seasonal window")
        period="prior" if date.strftime("%Y-%m")<event["start_month"] else "since_start"
        groups.setdefault((period,date.year),[]).append(row)
    for (period,year),obs in sorted(groups.items()):
        yield dict(event=event["id"],period=period,year=year,n=len(obs),
                   median_contrast_dn=median(r["delta_dn"] for r in obs),
                   median_absolute_percentile=median(r["absolute_percentile"] for r in obs),
                   selection_year=year in event["selection_years"],
                   scenes="|".join(sorted(r["scene"] for r in obs)))


if __name__=="__main__":
    events=json.loads((DIR/"events.json").read_text())
    records=[r for e in events for r in pair(e,json.loads((ROOT/e["observations"]).read_text()))]
    with (DIR/"series.csv").open("w",newline="",encoding="utf8") as f:
        w=csv.DictWriter(f,fieldnames=records[0].keys())
        w.writeheader()
        w.writerows(records)
