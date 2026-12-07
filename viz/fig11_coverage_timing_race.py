#!/usr/bin/env python3
"""
Coverage-timing / truncation figure, split by VICTIM RACE (WaPo Fatal Force race,
so fatal shootings only). For each day after the incident, the probability a
victim receives >=1 verified broadcast segment that day, by race. The analysis
window ends at +12 days, so groups with longer coverage tails are censored
more. Sample: fatal, WaPo-matched, named, non-suicide victims. White/Black/
Hispanic shown (other race groups too small for daily curves).
"""
import os, numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})
DMAX = 12
RACES = [("White", "#6b6b6b"), ("Black", "#08519c"), ("Hispanic", "#e69f00")]

def load(path):
    df = pd.read_csv(path, usecols=["victim_id","victim_date","transcript_datetime"])   # matched stories only
    vd = pd.to_datetime(df.victim_date, errors="coerce")
    td = pd.to_datetime(df.transcript_datetime.astype(str).str.slice(0, 10), errors="coerce")
    df["day"] = (td - vd).dt.days
    return df[["victim_id", "day"]]

v = load(f"{BASE}/data/final/story_matches.csv.gz")
v = v.drop_duplicates(["victim_id", "day"])
main = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv",
                   usecols=["victim_id","fatal","named","suicide","wapo_matched","wapo_race"])
s = main[(main.named == 1) & (main.suicide == 0) & (main.fatal == 1) & (main.wapo_matched == 1)]
v = v.merge(s[["victim_id","wapo_race"]], on="victim_id", how="inner")
denom = s.groupby("wapo_race").size().to_dict()

def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z*z/n
    c = (p + z*z/(2*n)) / d
    h = z*np.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d
    return 100*p, 100*(c-h), 100*(c+h)

days = np.arange(0, DMAX+1)
fig, ax = plt.subplots(figsize=(7.4, 4.5))
for r, c in RACES:
    N = denom[r]
    arr = np.array([wilson(int(((v.day == t) & (v.wapo_race == r)).sum()), N) for t in days])
    ax.fill_between(days, arr[:,1], arr[:,2], color=c, alpha=0.13, linewidth=0)
    ax.plot(days, arr[:,0], color=c, lw=1.8, marker="o", ms=4, label=f"{r}  (n = {N:,})")

ax.axvline(DMAX, ls="--", lw=0.9, color="grey")
ax.annotate("analysis window\nends (+12 days)", xy=(DMAX, 22),
            xytext=(DMAX-2.9, 31), fontsize=8.5, color="0.3", ha="left",
            arrowprops=dict(arrowstyle="->", color="grey", lw=0.7))
ax.set_xlim(-0.3, DMAX+0.5); ax.set_ylim(0, None)
ax.set_xticks(days)
ax.set_xlabel("Days after incident")
ax.set_ylabel("Victims covered that day (%)")
ax.set_title("Coverage timing by victim race (fatal shootings, WaPo-matched)", fontsize=12)
ax.legend(frameon=False, fontsize=9.5, loc="upper right")
for s2 in ["top", "right"]: ax.spines[s2].set_visible(False)
n_unknown = denom.get("Unknown", 0)
n_small = sum(n for r, n in denom.items() if r not in ("White", "Black", "Hispanic", "Unknown"))
fig.text(0.5, 0.015,
         "Victim race from the Washington Post Fatal Force database (fatal shootings only).\n"
         f"Not shown: race unknown (n = {n_unknown:,}); Asian, Native American, other and "
         f"multiracial (n = {n_small:,} combined, too few for daily curves).",
         ha="center", fontsize=7, color="0.45", linespacing=1.4)
fig.subplots_adjust(left=0.09, right=0.97, top=0.91, bottom=0.165)
fig.savefig(f"{OUT}/fig11_coverage_timing_race.pdf")
print("wrote fig11_coverage_timing_race.pdf | denom:", {r: denom[r] for r,_ in RACES})
