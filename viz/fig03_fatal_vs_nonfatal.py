#!/usr/bin/env python3
"""
Fatal vs non-fatal police shootings: two-margin coverage comparison.
Sample: named, non-suicide victims. Panel A shows the extensive margin (share
with any coverage); restricting to named victims nets out the identification/
detection confound, since non-fatal victims are much less often named. Panel B
shows the intensive margin (volume | covered) as distributions.
Academic style: Times serif, blue palette matching the DMA map.
"""
import os, numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"; os.makedirs(OUT, exist_ok=True)
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})

FATAL_C, NONFATAL_C = "#08519c", "#9ecae1"     # dark / light blue
EDGE = "#083b6f"

d = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv")
d = d[(d.named == 1) & (d.suicide == 0)].copy()

def wilson(k, n, z=1.96):
    if n == 0: return (0, 0, 0)
    p = k / n; d_ = 1 + z*z/n
    c = (p + z*z/(2*n)) / d_
    h = z*np.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d_
    return p, c - h, c + h

# ---------- Panel A data: extensive margin (named only) ----------
dn_all = d[d.named == 1]
ext = {}
for fat, key in [(1, "fatal"), (0, "non-fatal")]:
    s = dn_all[dn_all.fatal == fat]
    p, lo, hi = wilson(int(s["any"].sum()), len(s))
    ext[key] = (100*p, 100*lo, 100*hi, len(s))

# ---------- Panel B data: intensive margin (named, covered) ----------
dn = d[(d.named == 1) & (d.coverage > 0)]
iv_fatal = dn.loc[dn.fatal == 1, "coverage"].values
iv_non   = dn.loc[dn.fatal == 0, "coverage"].values

# ============================ draw ============================
fig, (axA, axB) = plt.subplots(1, 2, figsize=(9.6, 4.3))

# ---- Panel A: two bars (named only) ----
for xi, (key, color) in enumerate([("fatal", FATAL_C), ("non-fatal", NONFATAL_C)]):
    p, lo, hi, nn = ext[key]
    axA.bar(xi, p, 0.62, color=color, edgecolor=EDGE, linewidth=0.6,
            yerr=[[p-lo], [hi-p]], capsize=4, error_kw=dict(lw=0.9, ecolor="#333"))
    axA.text(xi, hi+2.0, f"{p:.0f}%", ha="center", va="bottom",
             fontsize=11, color=EDGE)
    axA.text(xi, 3, f"n={nn:,}", ha="center", va="bottom", fontsize=8, color="white")
axA.set_xticks([0, 1]); axA.set_xticklabels(["Fatal", "Non-fatal"])
axA.set_xlim(-0.6, 1.6)
axA.set_ylabel("Receiving any coverage (%)")
axA.set_ylim(0, 100)
axA.set_title("Extensive margin: probability of any coverage", fontsize=10.5)
for s in ["top", "right"]: axA.spines[s].set_visible(False)

# ---- Panel B: horizontal boxplots (log x) ----
bp = axB.boxplot([iv_non, iv_fatal], vert=False, widths=0.55, patch_artist=True,
                 showfliers=False, medianprops=dict(color="black", lw=1.2),
                 whiskerprops=dict(color=EDGE, lw=0.8),
                 capprops=dict(color=EDGE, lw=0.8),
                 boxprops=dict(edgecolor=EDGE, lw=0.7))
for patch, c in zip(bp["boxes"], [NONFATAL_C, FATAL_C]):
    patch.set_facecolor(c)
for i, arr in enumerate([iv_non, iv_fatal], start=1):
    axB.scatter(np.mean(arr), i, marker="D", s=26, color="white",
                edgecolor="black", zorder=5)
    axB.text(np.median(arr), i+0.33, f"median {int(np.median(arr))}",
             ha="center", fontsize=7.5, color=EDGE)
axB.set_yticks([1, 2]); axB.set_yticklabels(["Non-fatal", "Fatal"])
axB.set_xscale("log")
axB.set_xlabel("Broadcast segments per covered victim (log scale)")
axB.set_title("Intensive margin: coverage volume | covered", fontsize=10.5)
axB.scatter(0.50, 0.06, marker="D", s=22, color="white", edgecolor="black",
            zorder=5, transform=axB.transAxes)
axB.text(0.53, 0.06, "= mean   (named victims only)",
         transform=axB.transAxes, ha="left", va="center", fontsize=7, color="0.4")
for s in ["top", "right"]: axB.spines[s].set_visible(False)

fig.suptitle("Fatal vs non-fatal shootings get systematically different coverage",
             y=0.99, fontsize=12.5)
fig.subplots_adjust(left=0.08, right=0.98, top=0.86, bottom=0.13, wspace=0.24)
fig.savefig(f"{OUT}/fig3_fatal_vs_nonfatal.pdf")
print("wrote fig3_fatal_vs_nonfatal.pdf")
for k, v in ext.items(): print(k, f"{v[0]:.1f}% [{v[1]:.1f},{v[2]:.1f}] n={v[3]}")
print(f"intensive named|covered: fatal mean {iv_fatal.mean():.2f} median {np.median(iv_fatal):.0f} "
      f"| non-fatal mean {iv_non.mean():.2f} median {np.median(iv_non):.0f}")
