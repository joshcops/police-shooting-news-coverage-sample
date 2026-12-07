#!/usr/bin/env python3
"""
Figure A — crowd-out (within-market): a victim's coverage falls as more OTHER
same-market shootings occur in the prior 30 days. Pools all markets; coverage is
expressed relative to each market's own average (market fixed effects), so this
is purely within-market variation. Competition is also expressed relative to the
market's average, so the binned points and the fitted within-market slope share axes.
Evidence figure (well-powered), unlike any single-DMA timeline.
Sample: named, non-suicide victims.
"""
import os, numpy as np, pandas as pd, statsmodels.api as sm, warnings
import matplotlib as mpl, matplotlib.pyplot as plt
warnings.filterwarnings("ignore")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})
BLUE, DK = "#3182bd", "#08519c"

d = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv")
d = d[(d.named == 1) & (d.suicide == 0)].copy()
cov = d[d.coverage > 0].copy()
cov["ly"] = np.log(cov.coverage)
cov["ly_dem"] = cov.ly - cov.groupby("search_market").ly.transform("mean")
cov["c_dem"]  = cov.comp_30 - cov.groupby("search_market").comp_30.transform("mean")
sd30 = d.comp_30.std()

# within-market slope (FE), clustered by market
m = sm.OLS(cov.ly_dem.values, cov[["c_dem"]].values).fit(
        cov_type="cluster", cov_kwds={"groups": cov.search_market.values})
b, se = m.params[0], m.bse[0]
per_sd = np.exp(b*sd30)

# ---- equal-count bins of within-market competition ----
# Both axes are deviations from the market's own average, so the binned points and
# the FE slope live in the same space: the line is exp(b * c_dem), through the origin.
NBINS = 8
cov["cbin"] = pd.qcut(cov.c_dem, NBINS)
rows = []
for _, g in cov.groupby("cbin", observed=True):
    n = len(g); mu = g.ly_dem.mean(); se_bin = g.ly_dem.std() / np.sqrt(n)
    rows.append((g.c_dem.mean(), n,                             # x = mean within-market competition
                 np.exp(mu), np.exp(mu - 1.96*se_bin), np.exp(mu + 1.96*se_bin)))
bd = pd.DataFrame(rows, columns=["x", "n", "rel", "lo", "hi"])

xx = np.linspace(bd.x.min() - 0.4, bd.x.max() + 0.4, 100)
yy = np.exp(b*xx)

fig, ax = plt.subplots(figsize=(6.6, 4.4))
ax.axhline(1.0, ls="--", lw=0.6, color="grey")
ax.plot(xx, yy, color=DK, lw=1.6, zorder=3)
ax.errorbar(bd.x, bd.rel, yerr=[bd.rel-bd.lo, bd.hi-bd.rel], fmt="none",
            ecolor="#888", lw=0.9, capsize=2, zorder=4)
ax.scatter(bd.x, bd.rel, s=np.sqrt(bd.n)*4.5, color=BLUE, edgecolor=DK,
           linewidth=0.6, zorder=5)
ax.set_xlim(xx.min(), xx.max())
ax.tick_params(axis="x", labelsize=8.5, labelcolor="0.25")
ax.set_xlabel("Other same-market shootings in the prior 30 days, relative to that market's average",
              labelpad=7)
ax.set_ylabel("Coverage relative to that market's average")
ax.set_title("Within-market crowd-out: recent competition dilutes coverage",
             fontsize=11.5)
ax.text(0.58, 0.97,
        f"{(per_sd-1)*100:.0f}% per +1 SD of recent competition\n"
        f"within-market FE  (p = {m.pvalues[0]:.1g};\n"
        f"n = {len(cov):,} covered, {cov.search_market.nunique()} markets;\n"
        f"{NBINS} equal-count bins)",
        transform=ax.transAxes, fontsize=8.5, color=DK, va="top")
ax.text(0.99, 1.005, "market average", transform=ax.get_yaxis_transform(),
        va="bottom", ha="right", fontsize=7.5, color="grey")
for s in ["top", "right"]: ax.spines[s].set_visible(False)
ax.set_ylim(top=1.15)
fig.subplots_adjust(left=0.11, right=0.97, top=0.93, bottom=0.13)
fig.savefig(f"{OUT}/fig4_crowdout_binscatter.pdf")
print(f"wrote fig4_crowdout_binscatter.pdf | IRR/incident {np.exp(b):.3f}, per SD {per_sd:.3f}")
