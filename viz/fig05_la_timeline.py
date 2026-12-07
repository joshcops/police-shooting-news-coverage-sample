#!/usr/bin/env python3
"""
Figure B — descriptive timeline for the Los Angeles DMA (largest market),
monthly 2021-2024. Three stacked panels sharing the time axis:
  1. Incidents per month (spiky)
  2. Total broadcast segments per month
  3. Segments per incident
DESCRIPTIVE ONLY — texture of coverage in a big market. NOT evidence of crowd-out
(a single DMA is underpowered; the crowd-out claim rests on the pooled
within-market model — see fig4_crowdout_binscatter).
Sample: named, non-suicide victims.
"""
import os, numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt
import matplotlib.dates as mdates
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
OUT = f"{BASE}/figures"
mpl.rcParams.update({"font.family": "serif",
                     "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "pdf.fonttype": 42})
BLUE, DK = "#6baed6", "#08519c"
DMA = "Los Angeles, CA DMA"

d = pd.read_csv(f"{BASE}/data/final/gva_victim_coverage.csv")
d = d[(d.named == 1) & (d.suicide == 0) & (d.dma_name == DMA)].copy()
d["dt"] = pd.to_datetime(d["victim_date"])
d = d[d.dt < pd.Timestamp("2025-01-01")]
d["m"] = d.dt.dt.to_period("M").dt.to_timestamp()
g = (d.groupby("m").agg(inc=("coverage", "size"), tot=("coverage", "sum"))
       .reset_index())
g["per"] = g.tot / g.inc

fig, axes = plt.subplots(3, 1, figsize=(7.6, 5.6), sharex=True)
panels = [("inc",  "Incidents\nper month",           "bar"),
          ("tot",  "Total segments\nper month",       "line"),
          ("per",  "Segments per\nincident",          "line")]
for ax, (col, ylab, kind) in zip(axes, panels):
    if kind == "bar":
        ax.bar(g.m, g[col], width=22, color=BLUE, edgecolor=DK, linewidth=0.3)
    else:
        ax.fill_between(g.m, g[col], color=BLUE, alpha=0.35)
        ax.plot(g.m, g[col], color=DK, lw=1.0)
        ax.axhline(g[col].mean(), ls="--", lw=0.5, color="grey")
    ax.set_ylabel(ylab, fontsize=9.5)
    ax.set_ylim(0, g[col].max()*1.12)
    for s in ["top", "right"]: ax.spines[s].set_visible(False)
    ax.tick_params(labelsize=8)

axes[-1].xaxis.set_major_locator(mdates.YearLocator())
axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
axes[-1].set_xlim(g.m.min()-pd.Timedelta(days=20), g.m.max()+pd.Timedelta(days=20))

fig.suptitle("Los Angeles DMA: incidents and coverage over time (descriptive)",
             y=0.98, fontsize=12)
fig.text(0.5, 0.015,
         "Descriptive texture of the largest market — NOT a crowd-out test "
         "(single-DMA is underpowered; see the pooled within-market figure). "
         "Dashed = series mean.",
         ha="center", fontsize=7, color="0.4")
fig.subplots_adjust(left=0.12, right=0.97, top=0.92, bottom=0.10, hspace=0.16)
fig.savefig(f"{OUT}/fig5_la_timeline.pdf")
print(f"wrote fig5_la_timeline.pdf | {len(d)} incidents, {len(g)} months | "
      f"CV inc {g.inc.std()/g.inc.mean():.2f}, CV total {g.tot.std()/g.tot.mean():.2f}")
