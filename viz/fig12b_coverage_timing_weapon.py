#!/usr/bin/env python3
"""
Coverage-timing figure split by WEAPON (WaPo Fatal Force, fatal shootings only),
breaking the "armed" blob into gun / knife / other weapon, vs unarmed. For each
day after the incident, the probability a victim receives >=1 verified broadcast
segment that day. The analysis window ends at +12 days. Undetermined/unknown weapon
cases are excluded. Sample: fatal, WaPo-matched, named, non-suicide victims.
"""
import os, numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})
DMAX = 12
# three armed types in greys (they cluster); unarmed highlighted
GROUPS = [("Gun", "#3f3f3f", "o"), ("Knife", "#8a8a8a", "s"),
          ("Other weapon", "#bcbcbc", "^"), ("Unarmed", "#08519c", "o")]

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
a = s.wapo_armed.astype(str).str.replace(",.*$", "", regex=True)
def cat(x):
    if x == "unarmed": return "Unarmed"
    if x == "gun": return "Gun"
    if x == "knife": return "Knife"
    if x in ("undetermined", "unknown", "nan", ""): return "Undetermined"
    return "Other weapon"
s["grp"] = a.map(cat)
s = s[s.grp != "Undetermined"]
v = v.merge(s[["victim_id","grp"]], on="victim_id", how="inner")
denom = s.groupby("grp").size().to_dict()

def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z*z/n
    c = (p + z*z/(2*n)) / d
    h = z*np.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d
    return 100*p, 100*(c-h), 100*(c+h)

days = np.arange(0, DMAX+1)
fig, ax = plt.subplots(figsize=(7.4, 4.5))
for g, c, mk in GROUPS:
    N = denom[g]
    arr = np.array([wilson(int(((v.day == t) & (v.grp == g)).sum()), N) for t in days])
    lw = 2.1 if g == "Unarmed" else 1.5
    if g == "Unarmed":                       # CI band only for the small/notable group
        ax.fill_between(days, arr[:,1], arr[:,2], color=c, alpha=0.13, linewidth=0)
    ax.plot(days, arr[:,0], color=c, lw=lw, marker=mk, ms=4, label=f"{g}  (n = {N:,})")

ax.axvline(DMAX, ls="--", lw=0.9, color="grey")
ax.annotate("analysis window\nends (+12 days)", xy=(DMAX, 22),
            xytext=(DMAX-2.9, 31), fontsize=8.5, color="0.3", ha="left",
            arrowprops=dict(arrowstyle="->", color="grey", lw=0.7))

ax.set_xlim(-0.3, DMAX+0.5); ax.set_ylim(0, None)
ax.set_xticks(days)
ax.set_xlabel("Days after incident")
ax.set_ylabel("Victims covered that day (%)")
ax.set_title("Coverage timing by weapon (fatal shootings, WaPo-matched)", fontsize=12)
ax.legend(frameon=False, fontsize=9, loc="upper right", ncol=1)
for s2 in ["top", "right"]: ax.spines[s2].set_visible(False)
fig.text(0.5, 0.015,
         "Weapon from the Washington Post Fatal Force database (fatal shootings only). "
         "Undetermined/unknown-weapon cases excluded. CI band shown for unarmed only.",
         ha="center", fontsize=7, color="0.45")
fig.subplots_adjust(left=0.09, right=0.97, top=0.91, bottom=0.13)
fig.savefig(f"{OUT}/fig12b_coverage_timing_weapon.pdf")
print("wrote fig12b_coverage_timing_weapon.pdf | denom:", denom)
