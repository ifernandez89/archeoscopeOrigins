"""Compare local percentiles and feature-family sensitivity on the three pilot grids."""
from pathlib import Path
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

root = Path(__file__).resolve().parents[1] / "benchmarks/pilot-anatolia-tiwanaku"
fig, axes = plt.subplots(1,3,figsize=(13,4.8),layout="constrained")
for ax, key, label in zip(axes, ["gobekli_tepe","karahan_tepe","tiwanaku_puma_punku"],
                           ["Göbekli Tepe","Karahan Tepe","Tiwanaku · corredor"]):
    report = json.loads((root/f"result_{key}.json").read_text())
    table = np.loadtxt(root/f"grid_{key}.csv", delimiter=",", skiprows=1)
    ratio = table[:,2].reshape(31,31)/report["natural_control_thresholds"]["p98"]
    image = ax.imshow(ratio, origin="lower", extent=(-310,310,-310,310), cmap="RdBu_r",
                      vmin=0, vmax=2, interpolation="nearest")
    for item in report["top_hotspots_audited"]:
        solid = all(item["passes_p98_without"].values())
        ax.text(item["offset_east_m"],item["offset_north_m"],str(item["rank"]),
                ha="center",va="center",fontsize=9,
                bbox=dict(boxstyle="circle", fc="#f8cb48" if solid else "white",ec="black"))
    ax.set_title(f'{label}\n{report["target_stats"]["pct_above_ctrl_p98"]}% ≥ P98 local')
    ax.set_xlabel("Este (m)")
axes[0].set_ylabel("Norte (m)")
fig.colorbar(image,ax=axes,shrink=.74,label="Puntuación / P98 del control",extend="max")
fig.suptitle("Contrastes de superficie 2024–2025    |    Amarillo = supera P98 al quitar cada familia por separado")
fig.savefig(root/"pilot.png",dpi=150)
