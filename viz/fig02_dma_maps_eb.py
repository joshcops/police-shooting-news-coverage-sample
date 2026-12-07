#!/usr/bin/env python3
"""
Two DMA choropleths (contiguous US), grayscale/academic:
  (a) Incidents (raw)          (b) Any coverage (%) -- empirical-Bayes shrunk
Sample: NAMED + FATAL + NON-SUICIDE victims.
The extensive rate is stabilized with a beta-binomial empirical-Bayes prior so
small-n DMAs pull toward the national mean instead of reading as 0%/100%.
DMA polygons dissolved from Census 2020 counties via TVDMA crosswalk
(approximation; official Nielsen boundaries to be swapped in later).
"""
import os, numpy as np, pandas as pd, geopandas as gpd
import matplotlib as mpl, matplotlib.pyplot as plt
from matplotlib.colors import Normalize, LogNorm, LinearSegmentedColormap
from matplotlib.cm import ScalarMappable
from scipy.stats import betabinom
from scipy.optimize import minimize

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT  = f"{BASE}/figures"; os.makedirs(OUT, exist_ok=True)
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})

# ---------------------------------------------------------------- data
CSV = os.environ.get("GVA_CSV", f"{BASE}/data/final/gva_victim_coverage.csv")
d = pd.read_csv(CSV)
d = d[(d.named == 1) & (d.fatal == 1) & (d.suicide == 0)].copy()
g = (d.groupby("dma_name")
       .agg(n=("coverage", "size"), x=("any", "sum"))   # x = # covered
       .reset_index())

# ------------------------- empirical-Bayes (beta-binomial) shrinkage --------
x, n = g.x.values.astype(int), g.n.values.astype(int)
def negll(theta):
    a, b = np.exp(theta)                                 # keep a,b > 0
    return -betabinom.logpmf(x, n, a, b).sum()
m0 = d["any"].mean()
res = minimize(negll, x0=np.log([m0 * 20, (1 - m0) * 20]), method="Nelder-Mead")
a, b = np.exp(res.x)
g["ext_raw"] = 100 * g.x / g.n
g["ext"]     = 100 * (g.x + a) / (g.n + a + b)           # posterior mean
print(f"Beta-binomial EB: a={a:.2f} b={b:.2f} | prior mean={a/(a+b)*100:.1f}% "
      f"| prior strength (pseudo-victims)={a+b:.1f}")
for name in ["Los Angeles, CA DMA", "New York, NY DMA", "Chicago, IL DMA"]:
    r = g[g.dma_name == name]
    if len(r):
        r = r.iloc[0]
        print(f"  {name:24s} n={r.n:>3.0f}  raw={r.ext_raw:5.1f}%  shrunk={r.ext:5.1f}%")

# ---------------------------------------------------------------- geometry
cty = gpd.read_file(f"{BASE}/data/raw/reference/census/cb_2020_us_county_500k/cb_2020_us_county_500k.shp")[
    ["GEOID", "STATEFP", "geometry"]]
tv = (pd.read_parquet(f"{BASE}/data/final/county_to_tvdma.parquet")[["fips", "TVDMA"]]
        .drop_duplicates("fips"))
cty = cty.merge(tv, left_on="GEOID", right_on="fips", how="left").dropna(subset=["TVDMA"])
cty = cty[~cty.STATEFP.isin(["02", "15", "72", "78", "69", "66", "60"])]  # CONUS
dma = cty.dissolve(by="TVDMA").reset_index()[["TVDMA", "geometry"]]
dma = dma.merge(g, left_on="TVDMA", right_on="dma_name", how="left").to_crs(5070)

# ---------------------------------------------------------------- draw
panels = [("n", "Incidents", LogNorm), ("ext", "% of Incidents with Any Coverage", Normalize)]
fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.6))
# Blue sequential, truncated so the lightest value is a visible light blue
# (not white) — otherwise low-coverage DMAs blend into the white lakes/background.
_b = plt.get_cmap("Blues")
cmap = LinearSegmentedColormap.from_list("Blues_trunc", _b(np.linspace(0.18, 1.0, 256)))

for ax, (col, title, Norm) in zip(axes, panels):
    vals = dma[col]; has = vals.notna()
    if Norm is LogNorm:
        norm, extend = LogNorm(vmin=1, vmax=float(vals.max())), "neither"
    else:
        norm = Normalize(vmin=float(np.nanpercentile(vals, 5)),
                         vmax=float(np.nanpercentile(vals, 95))); extend = "both"
    dma[~has].plot(ax=ax, facecolor="white", edgecolor="0.6",
                   linewidth=0.15, hatch="////")
    dma[has].plot(ax=ax, column=col, cmap=cmap, norm=norm,
                  edgecolor="white", linewidth=0.15)
    ax.set_title(title, fontsize=12, pad=6); ax.axis("off"); ax.set_aspect("equal")
    sm = ScalarMappable(norm=norm, cmap=cmap); sm.set_array([])
    cb = fig.colorbar(sm, ax=ax, orientation="horizontal",
                      fraction=0.045, pad=0.02, extend=extend)
    cb.outline.set_linewidth(0.4); cb.ax.tick_params(labelsize=8, width=0.4)

fig.suptitle("Coverage by media market (DMA), 2021–January 2025", y=0.97, fontsize=13)
fig.text(0.5, 0.03,
         "Coverage rate is empirical-Bayes shrunk (beta-binomial) to stabilize "
         "small-sample DMAs. Hatched = no victims. DMA boundaries approximated by "
         "county→DMA crosswalk (not official Nielsen).",
         ha="center", fontsize=7.2, color="0.4")
fig.subplots_adjust(left=0.005, right=0.995, top=0.84, bottom=0.12, wspace=0.02)
SUFFIX = os.environ.get("FIG_SUFFIX", "")
fig.savefig(f"{OUT}/fig2_dma_maps_eb{SUFFIX}.pdf")
print(f"wrote fig2_dma_maps_eb{SUFFIX}.pdf | CONUS DMAs", len(dma),
      "| hatch (no victims)", int(dma.n.isna().sum()))
