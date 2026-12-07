#!/usr/bin/env python3
"""
Cumulative coverage timing: share of a group's total broadcast coverage captured
by day t after the incident, fatal vs non-fatal. Shows how heavily front-loaded
coverage is. Shares are of coverage OBSERVED within the +12-day analysis window
(a censored denominator; see fig9). Sample: named, non-suicide victims.
"""
import os, numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})
FATAL_C, NONFATAL_C = "#08519c", "#6baed6"
DMAX = 12

def load(path):
    df = pd.read_csv(path, usecols=["victim_id","victim_date","transcript_datetime"])   # matched stories only
    vd = pd.to_datetime(df.victim_date, errors="coerce")
    td = pd.to_datetime(df.transcript_datetime.astype(str).str.slice(0, 10), errors="coerce")
    df["day"] = (td - vd).dt.days
    return df[["victim_id", "day"]]

v = load(f"{BASE}/data/final/story_matches.csv.gz")
main = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv", usecols=["victim_id","fatal","named","suicide"])
main = main[(main.named == 1) & (main.suicide == 0)]
v = v.merge(main, on="victim_id", how="inner")
v = v[v.day <= DMAX]

days = np.arange(0, DMAX+1)
cum = {}
for f in (1, 0):
    g = v[v.fatal == f]
    per = g.groupby(g.day.clip(lower=0)).size().reindex(days, fill_value=0)
    cum[f] = (per.cumsum() / len(g) * 100).values

fig, ax = plt.subplots(figsize=(7.2, 4.4))
for y in (50, 90):
    ax.axhline(y, ls=":", lw=0.6, color="0.75")
for f, c, mk, lab in [(1, FATAL_C, "o", "Fatal"), (0, NONFATAL_C, "s", "Non-fatal")]:
    n = int((v.fatal == f).sum())
    ax.plot(days, cum[f], color=c, lw=1.8, marker=mk, ms=4.5,
            label=f"{lab}  ({n:,} segments)")

# front-loading callouts
ax.annotate(f"{cum[1][1]:.0f}% within one day", xy=(1, cum[1][1]),
            xytext=(1.6, 44), fontsize=9, color=FATAL_C,
            arrowprops=dict(arrowstyle="->", color=FATAL_C, lw=0.7))
ax.annotate(f"~{cum[1][5]:.0f}% within five days", xy=(5, cum[1][5]),
            xytext=(5.4, 70), fontsize=9, color="0.25",
            arrowprops=dict(arrowstyle="->", color="0.4", lw=0.7))
ax.text(11.8, 40,
        "fatal coverage decays slightly\nslower (longer follow-up tail)",
        fontsize=8, color="0.35", ha="right")

ax.set_xlim(-0.2, DMAX+0.3); ax.set_ylim(0, 103)
ax.set_xticks(days)
ax.set_yticks([0,25,50,75,100])
ax.set_xlabel("Days after incident")
ax.set_ylabel("Cumulative share of coverage (%)")
ax.set_title("Coverage is heavily front-loaded", fontsize=12.5)
ax.legend(frameon=False, fontsize=9.5, loc="lower right")
for s in ["top", "right"]: ax.spines[s].set_visible(False)
fig.text(0.5, 0.015,
         "Shares are of coverage observed within the +12-day analysis window (censored "
         "denominator; a longer window would lower these shares slightly).",
         ha="center", fontsize=7, color="0.45")
fig.subplots_adjust(left=0.09, right=0.97, top=0.90, bottom=0.14)
fig.savefig(f"{OUT}/fig10_coverage_cdf.pdf")
print("wrote fig10_coverage_cdf.pdf")
print("fatal by day1/3/5:", cum[1][1], cum[1][3], cum[1][5])
