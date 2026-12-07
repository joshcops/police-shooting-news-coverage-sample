#!/usr/bin/env python3
"""
fig2 variant: one circle per media market (contiguous US), PNAS double column.
  circle area  = victims in the market (named, non-suicide: the numbers-sheet sample)
  circle color = share of those victims with any coverage, empirical-Bayes shrunk
                 (beta-binomial, as in fig02) so small markets don't read as 0% / 100%;
                 diverging around the all-victim rate (red = below, blue = above),
                 equal arms of +-15 points, clipped beyond.
Circles sit at each market's population-weighted center (county centroids weighted by
2023 population), so Los Angeles is on Los Angeles rather than the Mojave. Markets are
Census counties grouped by the TVDMA crosswalk (approximation, as in fig02).
"""
import os
import numpy as np, pandas as pd, geopandas as gpd
import matplotlib as mpl, matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.cm import ScalarMappable
from scipy.stats import betabinom
from scipy.optimize import minimize

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"
CEN = f"{BASE}/data/raw/reference/census"
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42, "font.size": 7})
INK, MUTED = "0.15", "0.45"
NON_CONUS = ["02", "15", "72", "78", "69", "66", "60"]
ARM = 15                                        # color arm, percentage points each side
S_PER_VICTIM = 5.0                              # marker area (pt^2) per victim

# ---------------- coverage by market, EB-shrunk ----------------
d = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv", low_memory=False)
d = d[(d.named == 1) & (d.suicide == 0)]
g = d.groupby("dma_name").agg(n=("any", "size"), x=("any", "sum")).reset_index()
x, n = g.x.values.astype(int), g.n.values.astype(int)
p_all = d["any"].mean() * 100
res = minimize(lambda t: -betabinom.logpmf(x, n, *np.exp(t)).sum(),
               x0=np.log([p_all / 100 * 20, (1 - p_all / 100) * 20]), method="Nelder-Mead")
a, b = np.exp(res.x)
g["raw"] = 100 * g.x / g.n
g["eb"] = 100 * (g.x + a) / (g.n + a + b)

# ---------------- geometry: market areas, centers, states ----------------
cty = gpd.read_file(f"{CEN}/cb_2020_us_county_500k/cb_2020_us_county_500k.shp")[
    ["GEOID", "STATEFP", "geometry"]]
cty = cty[~cty.STATEFP.isin(NON_CONUS)].to_crs(5070)
tv = (pd.read_parquet(f"{BASE}/data/final/county_to_tvdma.parquet")[["fips", "TVDMA"]]
      .drop_duplicates("fips"))
pop = pd.read_csv(f"{CEN}/cc-est2023-alldata.csv", encoding="latin-1",
                  usecols=["STATE", "COUNTY", "YEAR", "AGEGRP", "TOT_POP"])
pop = pop[(pop.AGEGRP == 0) & (pop.YEAR == 5)]
pop["fips"] = pop.STATE.astype(str).str.zfill(2) + pop.COUNTY.astype(str).str.zfill(3)
cty = (cty.merge(tv, left_on="GEOID", right_on="fips", how="left")
          .merge(pop[["fips", "TOT_POP"]], on="fips", how="left"))
cty["w"] = cty.TOT_POP.fillna(0)                 # old CT counties have no 2023 match
cty["px"], cty["py"] = cty.geometry.centroid.x, cty.geometry.centroid.y   # not cx/cy: GeoPandas reserves .cx
states = cty.dissolve(by="STATEFP")[["geometry"]]
mk = cty.dropna(subset=["TVDMA"])
areas = mk.dissolve(by="TVDMA")[["geometry"]]


s = (pd.DataFrame({"TVDMA": mk.TVDMA, "wx": mk.px * mk.w, "wy": mk.py * mk.w, "w": mk.w})
     .groupby("TVDMA").sum())
ctr = pd.DataFrame({"cx": s.wx / s.w, "cy": s.wy / s.w})
nopop = ctr.cx.isna()                            # all-CT markets: plain area centroid
ctr.loc[nopop, "cx"] = areas.loc[ctr.index[nopop]].centroid.x
ctr.loc[nopop, "cy"] = areas.loc[ctr.index[nopop]].centroid.y
ctr = ctr.reset_index()
pts = ctr.merge(g, left_on="TVDMA", right_on="dma_name", how="inner").sort_values("n", ascending=False)
off = g[~g.dma_name.isin(ctr.TVDMA)]
if off.n.sum() > 0:
    print(f"not on the map (outside the contiguous US or unmatched): {len(off)} markets, "
          f"{off.n.sum()} victims: " + ", ".join(off.dma_name))

# ---------------- draw ----------------
cmap = LinearSegmentedColormap.from_list(
    "cov_div", ["#b2182b", "#ef8a62", "#cfcfca", "#67a9cf", "#2166ac"])
norm = TwoSlopeNorm(vcenter=p_all, vmin=p_all - ARM, vmax=p_all + ARM)

fig = plt.figure(figsize=(7.0, 4.75))
ax = fig.add_axes([0.0, 0.135, 1.0, 0.865])           # legends go in the strip below
states.plot(ax=ax, facecolor="#f3f3f0", edgecolor="none")   # fills counties with no market
areas.plot(ax=ax, facecolor="#f3f3f0", edgecolor="#dcdcd7", linewidth=0.25)
states.boundary.plot(ax=ax, color="#a9a9a3", linewidth=0.4)
ax.scatter(pts.cx, pts.cy, s=pts.n * S_PER_VICTIM, c=pts.eb, cmap=cmap, norm=norm,
           edgecolors="white", linewidths=0.6, zorder=3)
LAB = {"Los Angeles, CA DMA": ("Los Angeles", (-38, -24)),
       "Atlanta, GA - AL - NC DMA": ("Atlanta", (74, -14)),
       "Phoenix, AZ DMA": ("Phoenix", (-40, -36)),
       "New York, NY - CT - NJ - PA DMA": ("New York", (18, -14))}
for name, (lab, (dx, dy)) in LAB.items():
    r = pts[pts.dma_name == name]
    if not len(r):
        print("label not found:", name); continue
    r = r.iloc[0]
    ax.annotate(f"{lab}\n{r.raw:.0f}% of {r.n}", (r.cx, r.cy), xytext=(dx, dy),
                textcoords="offset points", fontsize=6.5, color=INK, ha="center", va="center",
                arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.5, shrinkA=0, shrinkB=2),
                zorder=4)
ax.set_aspect("equal"); ax.axis("off")

# size legend (bottom strip, left): circle, then its count
ly = 0.068
fig.text(0.03, ly, "Victims", fontsize=7, color=INK, ha="left", va="center")
for xc, v in zip([0.115, 0.175, 0.255, 0.365], [10, 50, 150, 250]):
    ms = np.sqrt(v * S_PER_VICTIM)                       # marker diameter, points
    fig.add_artist(mpl.lines.Line2D([xc], [ly], marker="o", ls="", markersize=ms,
                                    markerfacecolor="none", markeredgecolor=MUTED,
                                    markeredgewidth=0.6, transform=fig.transFigure))
    fig.text(xc + ms / 2 / 72 / 7.0 + 0.006, ly, f"{v}", fontsize=6.5, color=INK,
             ha="left", va="center")

# color legend (bottom strip, right)
cax = fig.add_axes([0.58, 0.045, 0.36, 0.022])
cb = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), cax=cax, orientation="horizontal",
                  extend="both")
ticks = [p_all - ARM, p_all - 7.5, p_all, p_all + 7.5, p_all + ARM]
cb.set_ticks(ticks); cb.set_ticklabels([f"{t:.0f}%" for t in ticks])
cb.outline.set_linewidth(0.4); cb.ax.tick_params(labelsize=6.5, width=0.4, length=2)
cax.set_title(f"Victims with any coverage (market rate, all markets = {p_all:.0f}%)",
              fontsize=7, color=INK, pad=4)

fig.savefig(f"{OUT}/fig2d_dma_bubbles.pdf")
print(f"wrote fig2d_dma_bubbles.pdf | {len(pts)} markets on the map, {pts.n.sum():,} of "
      f"{len(d):,} victims | EB prior mean {a / (a + b) * 100:.1f}%, strength {a + b:.1f} | "
      f"shrunk rates {pts.eb.min():.1f}-{pts.eb.max():.1f}%")
