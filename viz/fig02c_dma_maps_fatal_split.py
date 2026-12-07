#!/usr/bin/env python3
"""
fig2 variant — DMA choropleths split by fatal vs non-fatal.
2x2 grid: rows = {Incidents, Any coverage %}; columns = {Fatal, Non-fatal}.
Sample: named, non-suicide victims. Coverage rate is empirical-Bayes shrunk
(beta-binomial) WITHIN each fatality group. Color scale is shared across the two
columns in each row, so fatal vs non-fatal are directly comparable.
DMA polygons = Census 2020 counties dissolved via TVDMA crosswalk (approximation).
"""
import os, numpy as np, pandas as pd, geopandas as gpd
import matplotlib as mpl, matplotlib.pyplot as plt
from matplotlib.colors import Normalize, LogNorm, LinearSegmentedColormap
from matplotlib.cm import ScalarMappable
from scipy.stats import betabinom
from scipy.optimize import minimize

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})

# ---------------------------------------------------------------- data
d = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv")
d = d[(d.named == 1) & (d.suicide == 0)].copy()

def agg_eb(sub):
    g = (sub.groupby("dma_name").agg(n=("coverage", "size"), x=("any", "sum"))
            .reset_index())
    xx, nn = g.x.values.astype(int), g.n.values.astype(int)
    m0 = sub["any"].mean()
    res = minimize(lambda t: -betabinom.logpmf(xx, nn, *np.exp(t)).sum(),
                   np.log([m0*20, (1-m0)*20]), method="Nelder-Mead")
    a, b = np.exp(res.x)
    g["ext"] = 100 * (g.x + a) / (g.n + a + b)
    return g

groups = {"Fatal": agg_eb(d[d.fatal == 1]),
          "Non-fatal": agg_eb(d[d.fatal == 0])}
for k, g in groups.items():
    print(f"{k}: {g.n.sum()} victims, {len(g)} DMAs, mean shrunk coverage {g.ext.mean():.1f}%")

# ---------------------------------------------------------------- geometry
cty = gpd.read_file(f"{BASE}/data/raw/reference/census/cb_2020_us_county_500k/cb_2020_us_county_500k.shp")[["GEOID", "STATEFP", "geometry"]]
tv = (pd.read_parquet(f"{BASE}/data/final/county_to_tvdma.parquet")[["fips", "TVDMA"]]
        .drop_duplicates("fips"))
cty = cty.merge(tv, left_on="GEOID", right_on="fips", how="left").dropna(subset=["TVDMA"])
cty = cty[~cty.STATEFP.isin(["02", "15", "72", "78", "69", "66", "60"])]  # CONUS
dma0 = cty.dissolve(by="TVDMA").reset_index()[["TVDMA", "geometry"]].to_crs(5070)

_b = plt.get_cmap("Blues")
cmap = LinearSegmentedColormap.from_list("Blues_trunc", _b(np.linspace(0.18, 1.0, 256)))

# shared norms per metric (row), across both fatality groups (columns)
alln   = np.concatenate([groups["Fatal"].n, groups["Non-fatal"].n])
allext = np.concatenate([groups["Fatal"].ext, groups["Non-fatal"].ext])
norms = {"n":   (LogNorm(vmin=1, vmax=float(alln.max())), "neither"),
         "ext": (Normalize(vmin=float(np.nanpercentile(allext, 5)),
                           vmax=float(np.nanpercentile(allext, 95))), "both")}
rows = [("n", "Incidents"), ("ext", "Any coverage (%)")]
cols = ["Fatal", "Non-fatal"]

fig, axes = plt.subplots(2, 2, figsize=(10.5, 7.2))
# leave a clear right-hand gutter for the colorbars so they never sit over a map
fig.subplots_adjust(left=0.02, right=0.86, top=0.90, bottom=0.10, wspace=0.02, hspace=0.08)

for i, (col, rlab) in enumerate(rows):
    norm, extend = norms[col]
    for j, cname in enumerate(cols):
        ax = axes[i, j]
        g = dma0.merge(groups[cname], left_on="TVDMA", right_on="dma_name", how="left")
        has = g[col].notna()
        g[~has].plot(ax=ax, facecolor="white", edgecolor="0.6", linewidth=0.12, hatch="////")
        g[has].plot(ax=ax, column=col, cmap=cmap, norm=norm, edgecolor="white", linewidth=0.12)
        ax.axis("off"); ax.set_aspect("equal")
        if i == 0:
            N = int(g["n"].sum())             # victims in the DMAs drawn (no AK/HI)
            ax.set_title(f"{cname}   (n = {N:,})", fontsize=13, pad=4)
        if j == 0:
            ax.text(-0.03, 0.5, rlab, transform=ax.transAxes, rotation=90,
                    va="center", ha="center", fontsize=12)
    # dedicated colorbar in the right gutter, aligned to this row
    sm = ScalarMappable(norm=norm, cmap=cmap); sm.set_array([])
    pos = axes[i, 1].get_position()
    cax = fig.add_axes([0.90, pos.y0 + 0.03, 0.013, pos.height - 0.06])
    cb = fig.colorbar(sm, cax=cax, extend=extend)
    cb.outline.set_linewidth(0.4); cb.ax.tick_params(labelsize=8, width=0.4)

fig.suptitle("Coverage by media market (DMA): fatal vs non-fatal shootings, 2021–January 2025",
             y=0.98, fontsize=13)
fig.text(0.5, 0.045,
         "Named, non-suicide victims. Coverage rate empirical-Bayes shrunk within each "
         "fatality group; color scale shared across columns within each row.\n"
         "Hatched = no victims of that type. Alaska and Hawaii not shown. DMA boundaries approximated by "
         "county→DMA crosswalk (not official Nielsen).",
         ha="center", va="top", fontsize=7.2, color="0.4", linespacing=1.5)
fig.savefig(f"{OUT}/fig2c_dma_maps_fatal_split.pdf")
print("wrote fig2c_dma_maps_fatal_split.pdf")
