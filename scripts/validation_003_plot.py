"""Rebuild the paired evaluation and temporal audit figure."""
from pathlib import Path
import json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

base = Path(__file__).resolve().parents[1]/"benchmarks"
scores = json.loads((base/"validation-003/results.json").read_text())["without_visible"]
scenes = json.loads((base/"karahan-audit/contrasts.json").read_text())
fig,(ax,bx) = plt.subplots(1,2,figsize=(12,4.6),layout="constrained")
teal, gold = "#086761","#be5925"
keys = ["M5","M1","M4","M3","M2","Shape","M0"]
names = ["Fusión + forma","Relieve","Fusión anterior","Radar","Óptico","Forma sola","Azar"]
bars = ax.barh(names,[scores[k]["hits"][1] for k in keys],color=[teal,gold]+["#8ba3b1"]*5)
ax.bar_label(bars,fmt="%.2f",padding=4)
ax.invert_yaxis()
ax.set_xlim(0,12)
ax.set_xlabel("Aciertos esperados de 12 revisiones")
ax.set_title("Sin monumentos visibles · seis regiones")
bx.axhline(0,color="#687983",lw=1)
bx.axvline(2019.5,ls="--",color=gold)
bx.text(2019.6,465,"Inicio de excavaciones",color=gold,fontsize=9)
for year in range(2017,2026):
    obs = [s["delta_dn"] for s in scenes if s["year"]==year and "delta_dn" in s]
    if obs:
        bx.vlines(year,min(obs),max(obs),lw=2,color=teal)
        bx.scatter(np.full(len(obs),year),obs,color=teal,s=32)
bx.set_xticks(range(2017,2026),labels=[str(i) for i in range(2017,2026)],rotation=35)
bx.set_title("Karahan 02 · dos escenas por año")
bx.set_ylabel("B11 · disco menos anillo (DN)")
bx.set_ylim(-620,580)
bx.set_xlabel("Julio y agosto")
for a in (ax,bx):
    a.spines[["top","right"]].set_visible(False)
fig.savefig(base/"validation-003/comparison.png",dpi=155)
