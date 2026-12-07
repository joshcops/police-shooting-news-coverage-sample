#!/usr/bin/env python3
"""
Fig 1 (R1, "Who gets covered"): three panels, PNAS double column (17.8 cm).
  A  Distribution of segments per shooting, fatal vs non-fatal (100% stacked bars).
     The leftmost block is "no coverage"; mean | covered printed at right.
  B  Concentration: shootings ranked by coverage and cut into groups (top 10%,
     next 15%, next 25%, rest of covered, never covered); left bar = share of
     shootings, right bar = the group's share of all segments.
  C  Share of shootings vs. share of segments, split fatal / non-fatal ("survivors carry X%").
Sample: named, non-suicide victims (the numbers-sheet analysis sample).
"""
import os, numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"; os.makedirs(OUT, exist_ok=True)

mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42, "font.size": 8})
FATAL_C, NONFATAL_C, EDGE = "#08519c", "#9ecae1", "#083b6f"

d = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv",
                usecols=["fatal", "named", "suicide", "coverage"])
d = d[(d.named == 1) & (d.suicide == 0)]
N = len(d)

# ---------------- A: distribution by fatality ----------------
BINS = [(0, 0, "0"), (1, 2, "1–2"), (3, 4, "3–4"), (5, 9, "5–9"),
        (10, 19, "10–19"), (20, 10**6, "20+")]
# grey for none, then light→dark blues for increasing coverage
BIN_C = ["#d9d9d9", "#deebf7", "#c6dbef", "#9ecae1", "#4292c6", "#08519c"]

def dist(g):
    return np.array([((g.coverage >= lo) & (g.coverage <= hi)).mean() * 100
                     for lo, hi, _ in BINS])

groups = [("Fatal", d[d.fatal == 1]), ("Non-fatal", d[d.fatal == 0])]

fig = plt.figure(figsize=(7.0, 2.75))       # 17.8 cm wide
gs = fig.add_gridspec(1, 3, width_ratios=[1.5, 1.05, 0.8], wspace=0.4,
                      left=0.075, right=0.985, top=0.78, bottom=0.17)
axA, axB, axC = (fig.add_subplot(gs[0, i]) for i in range(3))

for yi, (lab, g) in enumerate(groups):
    y = 1 - yi
    left = 0
    for k, (share, c) in enumerate(zip(dist(g), BIN_C)):
        axA.barh(y, share, left=left, height=0.62, color=c, edgecolor="white", lw=0.6)
        if share >= 7:
            axA.text(left + share / 2, y, f"{share:.0f}%", ha="center", va="center",
                     fontsize=7, color="white" if k >= 4 else "0.15")
        left += share
    cov = g.coverage[g.coverage > 0]
    axA.text(103, y, f"{cov.mean():.1f}", ha="left", va="center", fontsize=8, color=EDGE)
axA.text(103, 1.55, "Mean |\ncovered", ha="left", va="center", fontsize=6.5, color="0.35")
axA.set_yticks([1, 0]); axA.set_yticklabels([f"{l}\n(n={len(g):,})" for l, g in groups])
axA.set_xlim(0, 100); axA.set_ylim(-0.45, 1.75)
axA.set_xticks([0, 25, 50, 75, 100]); axA.set_xlabel("Share of shootings (%)")
for s in ["top", "right", "left"]: axA.spines[s].set_visible(False)
axA.tick_params(axis="y", length=0)
axA.legend(handles=[mpl.patches.Patch(color=c, label=b[2]) for c, b in zip(BIN_C, BINS)],
           title="Segments per shooting", title_fontsize=6.5, fontsize=6.5, frameon=False,
           ncol=6, loc="lower left", bbox_to_anchor=(-0.01, 1.0), handlelength=1.0,
           handletextpad=0.4, columnspacing=0.9, alignment="left")

# ---------------- B: concentration as shootings-vs-segments bars ----------------
# Shootings ranked by coverage, cut into groups; left bar = share of shootings,
# right bar = that group's share of all segments; bands join the two.
cs = np.sort(d.coverage.values)[::-1]
tot = cs.sum()
pcov = (d.coverage > 0).mean() * 100
cuts = [0, 10, 25, 50, pcov, 100]                       # rank percentiles
TIER_LAB = ["Top 10%", "Next 15%", "Next 25%", f"Next {pcov - 50:.0f}%",
            f"Never covered\n({100 - pcov:.0f}%)"]
TIER_C = ["#08519c", "#4292c6", "#9ecae1", "#deebf7", "#d9d9d9"]
idx = [int(round(c / 100 * N)) for c in cuts]
seg_sh = [cs[a:b].sum() / tot * 100 for a, b in zip(idx[:-1], idx[1:])]
shoot_sh = [(b - a) / N * 100 for a, b in zip(idx[:-1], idx[1:])]
XL, XR, W = 0.0, 1.0, 0.36
yl = yr = 100.0                                          # stack from the top down
for k in range(5):
    hl, hr, c = shoot_sh[k], seg_sh[k], TIER_C[k]
    axB.bar(XL, hl, W, bottom=yl - hl, color=c, edgecolor="white", lw=0.6)
    axB.bar(XR, hr, W, bottom=yr - hr, color=c, edgecolor="white", lw=0.6)
    axB.fill([XL + W/2, XR - W/2, XR - W/2, XL + W/2],
             [yl, yr, yr - hr, yl - hl], color=c, alpha=0.35, lw=0)
    tc = "white" if k < 2 else "0.15"
    axB.text(XL - W/2 - 0.05, yl - hl / 2, TIER_LAB[k], ha="right", va="center",
             fontsize=6.5, color="0.15")
    if hr >= 4:
        axB.text(XR, yr - hr / 2, f"{hr:.0f}%", ha="center", va="center",
                 fontsize=8, color=tc)
    yl -= hl; yr -= hr
axB.text(XR + W/2 + 0.05, 3, "0%", ha="left", va="center", fontsize=7, color="0.35")
top10 = seg_sh[0]
axB.set_xticks([XL, XR]); axB.set_xticklabels(["Shootings", "Segments"], fontsize=7)
axB.set_xlim(-1.05, 1.4); axB.set_ylim(0, 100); axB.set_yticks([])
axB.set_title("Shootings ranked by coverage", fontsize=7, color="0.35", pad=4, x=0.62)
for s_ in ["top", "right", "left"]: axB.spines[s_].set_visible(False)

# ---------------- C: share of shootings vs share of segments ----------------
nf_shoot = (d.fatal == 0).mean() * 100
nf_seg = d.loc[d.fatal == 0, "coverage"].sum() / tot * 100
for xi, nf in zip([0, 1.05], [nf_shoot, nf_seg]):
    axC.bar(xi, 100 - nf, 0.6, bottom=nf, color=FATAL_C, edgecolor="white", lw=0.6)
    axC.bar(xi, nf, 0.6, color=NONFATAL_C, edgecolor="white", lw=0.6)
    axC.text(xi, nf / 2, f"{nf:.0f}%", ha="center", va="center", fontsize=8, color=EDGE)
    axC.text(xi, nf + (100 - nf) / 2, f"{100 - nf:.0f}%", ha="center", va="center",
             fontsize=8, color="white")
axC.set_xticks([0, 1.05]); axC.set_xticklabels(["Shootings", "Segments"], fontsize=7)
axC.set_xlim(-0.5, 1.5); axC.set_ylim(0, 100); axC.set_yticks([0, 25, 50, 75, 100])
axC.set_ylabel("Share (%)")
for s in ["top", "right"]: axC.spines[s].set_visible(False)
axC.text(1.36, nf_seg / 2, "Non-\nfatal", fontsize=6.5, va="center", color=EDGE)
axC.text(1.36, nf_seg + (100 - nf_seg) / 2, "Fatal", fontsize=6.5, va="center", color=EDGE)
axC.set_xlim(-0.55, 1.9)

for ax, L in [(axA, "A"), (axB, "B"), (axC, "C")]:
    bb = ax.get_position()
    fig.text(bb.x0 - (0.07 if ax is axA else 0.045), 0.97, L, fontsize=11,
             fontweight="bold", va="top")

fig.savefig(f"{OUT}/fig13_who_gets_covered.pdf")
print(f"wrote fig13_who_gets_covered.pdf  (N={N})")
for lab, g in groups:
    c = g.coverage[g.coverage > 0]
    print(f"  {lab}: none {100*(g.coverage==0).mean():.1f}%  mean|cov {c.mean():.2f}")
print(f"  non-fatal: {nf_shoot:.1f}% of shootings, {nf_seg:.1f}% of segments; top10% {top10:.1f}%")
