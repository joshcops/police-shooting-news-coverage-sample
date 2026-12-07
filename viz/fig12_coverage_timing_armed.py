#!/usr/bin/env python3
"""
Coverage-timing / truncation figure, split by ARMED vs UNARMED (WaPo Fatal Force,
so fatal shootings only). Unarmed = WaPo-coded "unarmed"; everything else = armed.
For each day after the incident, the probability a victim receives >=1 verified
broadcast segment that day. The analysis window ends at +12 days, so a fatter
tail is censored more. Sample: fatal, WaPo-matched, named, non-suicide victims.
"""
import os, numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})
DMAX = 12
GROUPS = [("Armed", "#6b6b6b"), ("Unarmed", "#08519c")]

def load(path):
    df = pd.read_csv(path, usecols=["victim_id","victim_date","transcript_datetime"])   # matched stories only
    vd = pd.to_datetime(df.victim_date, errors="coerce")
    td = pd.to_datetime(df.transcript_datetime.astype(str).str.slice(0, 10), errors="coerce")
    df["day"] = (td - vd).dt.days
    return df[["victim_id", "day"]]

v = load(f"{BASE}/data/final/story_matches.csv.gz")
v = v.drop_duplicates(["victim_id", "day"])
main = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv",
                   usecols=["victim_id","fatal","named","suicide","wapo_matched","wapo_armed"])
s = main[(main.named == 1) & (main.suicide == 0) & (main.fatal == 1) & (main.wapo_matched == 1)].copy()
arm = s.wapo_armed.astype(str).str.replace(",.*$", "", regex=True)
s["grp"] = np.where(arm == "unarmed", "Unarmed", "Armed")
v = v.merge(s[["victim_id","grp"]], on="victim_id", how="inner")
denom = s.groupby("grp").size().to_dict()

def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z*z/n
    c = (p + z*z/(2*n)) / d
    h = z*np.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d
    return 100*p, 100*(c-h), 100*(c+h)

days = np.arange(0, DMAX+1)
fig, ax = plt.subplots(figsize=(7.4, 4.5))
for g, c in GROUPS:
    N = denom[g]
    arr = np.array([wilson(int(((v.day == t) & (v.grp == g)).sum()), N) for t in days])
    ax.fill_between(days, arr[:,1], arr[:,2], color=c, alpha=0.13, linewidth=0)
    ax.plot(days, arr[:,0], color=c, lw=1.8, marker="o", ms=4, label=f"{g}  (n = {N:,})")

# window edge; sample and armed-coding notes live in the LaTeX caption
ax.set_xlim(-0.3, DMAX+0.5); ax.set_ylim(0, None)
ax.axvline(DMAX, ls="--", lw=0.9, color="grey")
ax.text(DMAX - 0.15, ax.get_ylim()[1] * 0.62, "Analysis window ends", rotation=90,
        ha="right", va="center", fontsize=8.5, color="0.4")

ax.set_xticks(days)
ax.set_xlabel("Days after incident")
ax.set_ylabel("Victims covered that day (%)")
ax.legend(frameon=False, fontsize=9.5, loc="upper right")
for s2 in ["top", "right"]: ax.spines[s2].set_visible(False)
fig.subplots_adjust(left=0.09, right=0.97, top=0.97, bottom=0.12)
fig.savefig(f"{OUT}/fig12_coverage_timing_armed.pdf")
print("wrote fig12_coverage_timing_armed.pdf | denom:", denom)
