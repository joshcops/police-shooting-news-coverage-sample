#!/usr/bin/env python3
"""
Fig 14 ("Where coverage is missing"): police shootings per capita and coverage, by
county population density. PNAS single column (8.7 cm).

Counties (Census 2023 vintage, CT planning regions) are sorted by density and cut into
fifths of the U.S. population, so each row is home to about a fifth of residents.
  A  Police shootings per million residents per year: all non-suicide GVA victims
     (named and unnamed), 2021-01-01 to 2025-01-21; population = mean of the
     2021-2023 estimates.
  B  Share of victims with any coverage: the numbers-sheet analysis sample (named,
     non-suicide), 95% CIs clustered by media market. Dashed line = all victims.
Writes the plotted values to figures/estimates/fig14_coverage_by_density.csv.
"""
import os
import numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"; os.makedirs(f"{OUT}/estimates", exist_ok=True)
CEN = f"{BASE}/data/raw/reference/census"
FIRST, LAST = pd.Timestamp("2021-01-01"), pd.Timestamp("2025-01-21")   # GVA export span
YEARS = (LAST - FIRST).days / 365.25

mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42, "font.size": 7})
HI, LO, INK, MUTED = "#08519c", "#c6dbef", "0.15", "0.45"

# ---------------- counties: population, density, density fifth ----------------
pop = pd.read_csv(f"{CEN}/cc-est2023-alldata.csv", encoding="latin-1",
                  usecols=["STATE", "COUNTY", "YEAR", "AGEGRP", "TOT_POP"])
pop = pop[(pop.AGEGRP == 0) & pop.YEAR.isin([3, 4, 5])]              # July 2021-2023
pop["fips"] = pop.STATE.astype(str).str.zfill(2) + pop.COUNTY.astype(str).str.zfill(3)
pop = pop.groupby("fips").TOT_POP.mean().rename("pop")
gaz = pd.read_csv(f"{CEN}/2023_Gaz_counties_national.txt", sep="\t", dtype={"GEOID": str})
gaz.columns = [c.strip() for c in gaz.columns]
cty = pd.DataFrame(pop).join(gaz.set_index("GEOID")["ALAND_SQMI"], how="inner")
cty["density"] = cty["pop"] / cty.ALAND_SQMI
cty = cty.sort_values("density")
cum = cty["pop"].cumsum() / cty["pop"].sum()
cty["fifth"] = np.clip(np.ceil(cum * 5), 1, 5).astype(int)

# ---------------- victims ----------------
d = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv", low_memory=False,
                usecols=["fips_loc", "fatal", "named", "suicide", "any", "coverage", "search_market"],
                dtype={"fips_loc": str})
d["fips_loc"] = d.fips_loc.str.zfill(5)
d = d.merge(cty[["fifth"]], left_on="fips_loc", right_index=True, how="left")
if d.fifth.isna().any():
    raise SystemExit(f"{d.fifth.isna().sum()} victims have no Census county")
ns = d[d.suicide == 0]                                # incidence: named and unnamed
a = ns[ns.named == 1]                                 # coverage: analysis sample


def clustered_ci(g):
    """95% CI for a proportion, standard error clustered by media market."""
    k = g.groupby("search_market")["any"].agg(["sum", "count"])
    n, p, G = k["count"].sum(), k["sum"].sum() / k["count"].sum(), len(k)
    se = np.sqrt(G / (G - 1) * ((k["sum"] - p * k["count"]) ** 2).sum()) / n
    return p, p - 1.96 * se, p + 1.96 * se


rows = []
for f in range(1, 6):
    c, v, g = cty[cty.fifth == f], ns[ns.fifth == f], a[a.fifth == f]
    p, lo, hi = clustered_ci(g)
    rows.append(dict(fifth=f, counties=len(c), pop_m=c["pop"].sum() / 1e6,
                     density_min=c.density.min(), density_max=c.density.max(),
                     victims=len(v), rate_per_m_yr=len(v) / (c["pop"].sum() / 1e6) / YEARS,
                     n_analysis=len(g), pct_covered=100 * p, ci_lo=100 * lo, ci_hi=100 * hi,
                     share_of_uncovered=100 * (g["any"] == 0).sum() / (a["any"] == 0).sum(),
                     share_of_analysis=100 * len(g) / len(a),
                     segs_per_covered=g.loc[g.coverage > 0, "coverage"].mean()))
t = pd.DataFrame(rows)
t.to_csv(f"{OUT}/estimates/fig14_coverage_by_density.csv", index=False)
p_all = a["any"].mean() * 100

# ---------------- figure ----------------
def cut(x):
    return f"{x:,.0f}" if x < 1000 else f"{round(x, -1):,.0f}"

lab = [f"Least dense\n<{cut(t.density_max[0])}"] + \
      [f"{cut(t.density_max[i - 1])}–{cut(t.density_max[i])}" for i in range(1, 4)] + \
      [f"Most dense\n>{cut(t.density_max[3])}"]
y = np.arange(5)[::-1]                                # least dense on top
TOP = 0.8
col = [HI] + [LO] * 4

fig, (axA, axB) = plt.subplots(1, 2, figsize=(3.42, 2.35), sharey=True,
                               gridspec_kw=dict(wspace=0.12, left=0.245, right=0.975,
                                                top=TOP, bottom=0.2))
axA.barh(y, t.rate_per_m_yr, height=0.68, color=col, edgecolor="white", lw=0.8)
for yi, r in zip(y, t.rate_per_m_yr):
    axA.text(r + 0.12, yi, f"{r:.1f}", va="center", ha="left", fontsize=7, color=INK)
axA.set_xlim(0, 7.6); axA.set_xticks([0, 2, 4, 6])
axA.set_xlabel("Per million residents\nper year", color=MUTED)
axA.set_title("Police shootings", fontsize=7.5, loc="left", color=INK, pad=3)

axB.barh(y, t.pct_covered, height=0.68, color=col, edgecolor="white", lw=0.8)
axB.errorbar(t.pct_covered, y, xerr=[t.pct_covered - t.ci_lo, t.ci_hi - t.pct_covered],
             fmt="none", ecolor=INK, elinewidth=0.7, capsize=1.6, capthick=0.7)
axB.axvline(p_all, color=MUTED, lw=0.7, ls=(0, (3, 2)), zorder=0)
axB.text(p_all, 5.05, f"All {p_all:.0f}%", ha="center", va="bottom", fontsize=6.5, color=MUTED)
for yi, r in zip(y, t.pct_covered):                   # value column right of every CI
    axB.text(92, yi, f"{r:.0f}%", va="center", ha="left", fontsize=7, color=INK)
axB.set_xlim(0, 112); axB.set_xticks([0, 25, 50, 75, 100])
axB.set_xlabel("Victims with any\ncoverage (%)", color=MUTED)
axB.set_title("Victims covered", fontsize=7.5, loc="left", color=INK, pad=3)

axA.set_yticks(y); axA.set_yticklabels(lab, fontsize=6.5, linespacing=0.95)
axA.set_ylim(-0.6, 5.35)
fig.text(0.012, TOP + 0.015, "County density\n(people/mi²)", fontsize=6.5, color=MUTED,
         va="bottom", ha="left", linespacing=0.95)
for ax in (axA, axB):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", colors=MUTED, length=2)
    for tl in ax.get_xticklabels():
        tl.set_color(INK)
for ax, L in [(axA, "A"), (axB, "B")]:
    fig.text(ax.get_position().x0 - (0.235 if ax is axA else 0.01), 0.985, L,
             fontsize=10, fontweight="bold", va="top")

fig.savefig(f"{OUT}/fig14_coverage_by_density.pdf")
print(f"wrote fig14_coverage_by_density.pdf  (incidence n={len(ns):,}; coverage n={len(a):,}; "
      f"{len(cty):,} counties, {cty['pop'].sum() / 1e6:.1f}M people, {YEARS:.2f} years)")
print(t.round(1).to_string(index=False))
