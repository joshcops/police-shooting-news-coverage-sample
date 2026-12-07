#!/usr/bin/env python3
"""
Coverage-timing / truncation figure. For each day t after the incident, the
probability that a victim receives >=1 verified broadcast segment that day,
split by fatal vs non-fatal. Coverage is counted only through +12 days (the
analysis window), so the curve is mechanically truncated at the right edge: if coverage
is still occurring when the window closes, later follow-up coverage (trials, anniversaries)
is censored -- a survivorship/truncation bias in the coverage measure.
Sample: named, non-suicide victims. Academic style, blue palette.
"""
import os, numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})
FATAL_C, NONFATAL_C = "#08519c", "#6baed6"
# Analysis window ends at +12 days (config.ANALYSIS_WINDOW): the span every victim
# was searched over.
DMAX = 12

def load(path):
    df = pd.read_csv(path, usecols=["victim_id","victim_date","transcript_datetime"])   # matched stories only
    vd = pd.to_datetime(df.victim_date, errors="coerce")
    td = pd.to_datetime(df.transcript_datetime.astype(str).str.slice(0, 10), errors="coerce")
    df["day"] = (td - vd).dt.days
    return df[["victim_id", "day"]]

v = load(f"{BASE}/data/final/story_matches.csv.gz")
v = v.drop_duplicates(["victim_id", "day"])                 # victim covered that day (>=1 segment)

main = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv", usecols=["victim_id","fatal","named","suicide"])
main = main[(main.named == 1) & (main.suicide == 0)]
v = v.merge(main, on="victim_id", how="inner")
denom = main.groupby("fatal").size().to_dict()              # {0: non-fatal, 1: fatal}

def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z*z/n
    c = (p + z*z/(2*n)) / d
    h = z*np.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d
    return 100*p, 100*(c-h), 100*(c+h)

days = np.arange(0, DMAX+1)
series = {}
for f in (1, 0):
    N = denom[f]
    rows = [wilson(int(((v.day == t) & (v.fatal == f)).sum()), N) for t in days]
    series[f] = np.array(rows)   # columns: p, lo, hi

fig, ax = plt.subplots(figsize=(7.2, 4.4))
for f, c, lab in [(1, FATAL_C, "Fatal"), (0, NONFATAL_C, "Non-fatal")]:
    p, lo, hi = series[f][:,0], series[f][:,1], series[f][:,2]
    ax.fill_between(days, lo, hi, color=c, alpha=0.15, linewidth=0)
    ax.plot(days, p, color=c, lw=1.8, marker="o", ms=4, label=f"{lab}  (n = {denom[f]:,})")

# window edge (truncation is explained in the LaTeX caption, not on the plot)
ax.set_xlim(-0.3, DMAX+0.5); ax.set_ylim(0, None)
ax.axvline(DMAX, ls="--", lw=0.9, color="grey")
ax.text(DMAX - 0.15, ax.get_ylim()[1] * 0.62, "Analysis window ends", rotation=90,
        ha="right", va="center", fontsize=8.5, color="0.4")

ax.set_xticks(days)
ax.set_xlabel("Days after incident")
ax.set_ylabel("Victims covered that day (%)")
ax.legend(frameon=False, fontsize=9.5, loc="upper right")
for s in ["top", "right"]: ax.spines[s].set_visible(False)
fig.subplots_adjust(left=0.09, right=0.97, top=0.97, bottom=0.12)
fig.savefig(f"{OUT}/fig9_coverage_timing.pdf")
print("wrote fig9_coverage_timing.pdf")
print("peak day fatal:", days[series[1][:,0].argmax()], "| non-fatal:", days[series[0][:,0].argmax()])
print("day-12 rate  fatal %.1f  non-fatal %.1f" % (series[1][12,0], series[0][12,0]))
