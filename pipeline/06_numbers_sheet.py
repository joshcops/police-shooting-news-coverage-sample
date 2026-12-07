"""
Stage 6. The numbers sheet: every number the paper reports, computed from the frozen
data (data/final/) and the model scripts' coefficient tables (figures/estimates/).

Run after stage 5 and the viz/*.R model scripts. Writes data/final/numbers_sheet.md.

Usage:
  python pipeline/06_numbers_sheet.py
  python pipeline/06_numbers_sheet.py --classified main.csv rerun.csv   # adds Pass 1/2 counts
"""
import argparse
from datetime import date

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm

import config

EST = config.ROOT / 'figures' / 'estimates'
OUT = config.FINAL / 'numbers_sheet.md'

LABELS = {
    'fatal': 'Fatal shooting (ref non-fatal)', 'female': 'Female victim', 'z_age_i': 'Victim age',
    'f_raceBlack': 'Race: Black (ref White)', 'f_raceHispanic': 'Race: Hispanic',
    'f_raceOther': 'Race: Other', 'f_raceUnknown': 'Race: Unknown',
    'z_log_loc_density': 'County density (log)', 'z_loc_share_of_dma_pop': 'County share of market pop.',
    'z_loc_pct_nh_black': 'County % Black', 'z_loc_pct_hispanic': 'County % Hispanic',
    'z_log_dma_density': 'Market density (log)', 'z_mkt_incidents': 'Market size (incidents)',
    'z_comp_30': 'Recent competition (30d)', 'z_loc_pvi': 'County Dem lean (PVI)',
    'unarmed': 'Unarmed (ref armed)', 'bodycam': 'Body camera present', 'mental': 'Signs of mental illness'}


def n(x):
    return f"{int(x):,}"


def pct(k, m, digits=1):
    return f"{100 * k / m:.{digits}f}%" if m else "n/a"


def wilson(k, m, z=1.96):
    p = k / m
    d = 1 + z * z / m
    c = (p + z * z / (2 * m)) / d
    h = z * np.sqrt(p * (1 - p) / m + z * z / (4 * m * m)) / d
    return f"{100 * p:.1f}% [{100 * (c - h):.1f}, {100 * (c + h):.1f}]"


def sample_flow(v):
    lines = ["## Sample", "", "| Step | N |", "|---|---|"]
    if config.GVA_WITH_MARKETS.exists():
        g = pd.read_csv(config.GVA_WITH_MARKETS, low_memory=False)
        g = g[pd.to_datetime(g['date.y']) >= '2021-01-01']
        lines += [f"| GVA victims, {g['date.y'].min()} to {g['date.y'].max()} | {n(len(g))} |",
                  f"| ...with no assignable media market | {n(g.closest_markets.isna().sum())} |"]
    a = v[(v.named == 1) & (v.suicide == 0)]
    lines += [
        f"| Victims searched (dataset rows) | {n(len(v))} |",
        f"| ...fatal / non-fatal | {n(v.fatal.sum())} / {n((v.fatal == 0).sum())} |",
        f"| ...with >=1 candidate segment | {n((v.n_candidates > 0).sum())} |",
        f"| ...with >=1 matched segment | {n(v['any'].sum())} ({pct(v['any'].sum(), len(v))}) |",
        f"| ...unnamed in GVA | {n((v.named == 0).sum())} |",
        f"| ...suicide-tagged | {n(v.suicide.sum())} |",
        f"| **Analysis sample: named, non-suicide** | **{n(len(a))}** |",
        f"| ...fatal / non-fatal | {n(a.fatal.sum())} / {n((a.fatal == 0).sum())} |",
        f"| Media markets (searched / in analysis sample) | {v.search_market.nunique()} / {a.search_market.nunique()} |",
        ""]
    return lines


def coverage(v):
    a = v[(v.named == 1) & (v.suicide == 0)]
    lines = ["## Coverage (analysis sample)", "",
             "| | All | Fatal | Non-fatal |", "|---|---|---|---|"]
    groups = [a, a[a.fatal == 1], a[a.fatal == 0]]
    lines.append("| Any coverage, % [95% CI] | " + " | ".join(wilson(g['any'].sum(), len(g)) for g in groups) + " |")
    cov = [g[g.coverage > 0].coverage for g in groups]
    lines.append("| Segments per covered victim, mean | " + " | ".join(f"{c.mean():.2f}" for c in cov) + " |")
    lines.append("| Segments per covered victim, median | " + " | ".join(f"{c.median():.0f}" for c in cov) + " |")
    lines.append("| Matched segments, total | " + " | ".join(n(g.coverage.sum()) for g in groups) + " |")
    lines.append("")
    return lines


def timing(v, s):
    a = v[(v.named == 1) & (v.suicide == 0)][['victim_id', 'fatal']]
    s = s.merge(a, on='victim_id')
    s['day'] = (pd.to_datetime(s.transcript_datetime.str[:10]) - pd.to_datetime(s.victim_date)).dt.days
    lines = ["## Timing (analysis sample; day 0 = incident date)", "",
             f"Matched segments span days {s.day.min()} to {s.day.max()}; "
             f"{n((s.day < 0).sum())} aired before the incident date.", "",
             "| | Fatal | Non-fatal |", "|---|---|---|"]
    by = {f: s[s.fatal == f] for f in (1, 0)}
    for d in (0, 1, 3, 5, 7):
        lines.append(f"| Share of segments aired by day {d} | "
                     + " | ".join(pct((g.day <= d).sum(), len(g)) for g in by.values()) + " |")
    vd = s.drop_duplicates(['victim_id', 'day'])
    for d in (0, 1):
        lines.append(f"| Victims covered on day {d} | "
                     + " | ".join(pct(((vd.day == d) & (vd.fatal == f)).sum(), (a.fatal == f).sum())
                                  for f in (1, 0)) + " |")
    lines.append("")
    return lines


def wapo(v):
    fat = v[v.fatal == 1]
    fn = fat[fat.named == 1]
    fns = fn[fn.suicide == 0]
    return ["## Washington Post Fatal Force match", "",
            "| Group | Matched / N |", "|---|---|",
            f"| All fatal victims | {n(fat.wapo_matched.sum())} / {n(len(fat))} ({pct(fat.wapo_matched.sum(), len(fat))}) |",
            f"| Named fatal victims | {n(fn.wapo_matched.sum())} / {n(len(fn))} ({pct(fn.wapo_matched.sum(), len(fn))}) |",
            f"| Named, non-suicide fatal (WaPo model sample before missing covariates) | "
            f"{n(fns.wapo_matched.sum())} / {n(len(fns))} ({pct(fns.wapo_matched.sum(), len(fns))}) |",
            f"| Non-fatal victims matched (GVA status disagrees with WaPo) | {n(v[v.fatal == 0].wapo_matched.sum())} |",
            ""]


def crowdout(v):
    d = v[(v.named == 1) & (v.suicide == 0)]
    c = d[d.coverage > 0].copy()
    c['ly'] = np.log(c.coverage)
    c['ly_dem'] = c.ly - c.groupby('search_market').ly.transform('mean')
    c['c_dem'] = c.comp_30 - c.groupby('search_market').comp_30.transform('mean')
    m = sm.OLS(c.ly_dem.values, c[['c_dem']].values).fit(
        cov_type='cluster', cov_kwds={'groups': c.search_market.values})
    b = m.params[0]
    return ["## Crowd-out (fig4: covered victims, within-market)", "",
            f"- Coverage per additional same-market shooting in prior 30 days: {np.exp(b):.3f} "
            f"(p = {m.pvalues[0]:.2g}; n = {n(len(c))} covered victims, {c.search_market.nunique()} markets)",
            f"- Per +1 SD of recent competition, SD across all analysis-sample victims ({d.comp_30.std():.2f}): "
            f"{100 * (np.exp(b * d.comp_30.std()) - 1):+.1f}%",
            f"- Per +1 SD within markets ({c.c_dem.std():.2f}): {100 * (np.exp(b * c.c_dem.std()) - 1):+.1f}%",
            ""]


def models():
    pairs = [("All shootings (named, non-suicide)", "fig7_kitchensink_all", "fig7b_kitchensink_all_fe"),
             ("WaPo-matched fatal (named, non-suicide)", "fig6_wapo_kitchensink", "fig6b_wapo_kitchensink_fe"),
             ("Non-fatal (named, non-suicide)", "fig8_kitchensink_nonfatal", None)]
    lines = ["## Models (OR = extensive margin, IRR = intensive; 95% CI clustered by market)", ""]
    for title, pooled, fe in pairs:
        files = [(k, EST / f"{f}.csv") for k, f in (("pooled", pooled), ("market FE", fe)) if f]
        files = [(k, f) for k, f in files if f.exists()]
        if not files:
            lines += [f"*{title}: no estimates in {EST} (run the viz/*.R model scripts)*", ""]
            continue
        tabs = {k: pd.read_csv(f) for k, f in files}
        cols = [(k, mg) for k in tabs for mg in ('extensive', 'intensive')]
        lines += [f"**{title}**", "",
                  "| | " + " | ".join(f"{k}: {'OR' if mg == 'extensive' else 'IRR'}" for k, mg in cols) + " |",
                  "|---|" + "---|" * len(cols),
                  "| n | " + " | ".join(n(tabs[k][tabs[k].margin == mg].n.iloc[0]) for k, mg in cols) + " |"]
        terms = [t for t in LABELS if any(t in set(tb.term) for tb in tabs.values())]
        for t in terms:
            cells = []
            for k, mg in cols:
                r = tabs[k][(tabs[k].margin == mg) & (tabs[k].term == t)]
                cells.append(f"{r.est.iloc[0]:.2f} ({r.lo.iloc[0]:.2f}–{r.hi.iloc[0]:.2f})" if len(r) else "—")
            lines.append(f"| {LABELS[t]} | " + " | ".join(cells) + " |")
        lines.append("")
    return lines


def corpus(v):
    if not config.CORPUS_PARQUET.exists():
        return ["## Corpus", "", f"*{config.CORPUS_PARQUET} not found; set CORPUS_PARQUET to include.*", ""]
    P = f"read_parquet('{config.CORPUS_PARQUET}')"
    # Markets: each station in one market, from stage 3's station table where it has the
    # station (otherwise the station's most common label), since the corpus labels some
    # stations' segments inconsistently.
    sm = pd.read_csv(config.STATION_MARKETS) if config.STATION_MARKETS.exists() else pd.DataFrame(
        columns=['station', 'market'])
    con = duckdb.connect()
    con.register('sm', sm[['station', 'market']])
    q = lambda w: con.sql(f"""
        WITH c AS (SELECT "Source Name" AS s, upper(trim(Market)) AS m, count(*) AS n FROM {P} {w} GROUP BY 1, 2),
             st AS (SELECT c.s, coalesce(any_value(sm.market), arg_max(c.m, c.n) FILTER (WHERE c.m != 'NATIONAL')) AS m
                    FROM c LEFT JOIN sm ON c.s = sm.station GROUP BY c.s)
        SELECT (SELECT sum(n) FROM c), (SELECT count(*) FROM st), (SELECT count(DISTINCT m) FROM st),
               (SELECT min(substr("Date Time",1,10)) FROM {P} {w}), (SELECT max(substr("Date Time",1,10)) FROM {P} {w}),
               (SELECT count(DISTINCT Market) FROM {P} {w})""").fetchone()
    full = q("")
    vd = pd.to_datetime(v.victim_date)
    lo = (vd.min() + pd.Timedelta(days=config.ANALYSIS_WINDOW[0])).date()
    hi = (vd.max() + pd.Timedelta(days=config.ANALYSIS_WINDOW[1])).date()
    study = q(f"""WHERE substr("Date Time",1,10) BETWEEN '{lo}' AND '{hi}'""")
    row = lambda lab, r: f"| {lab} | {n(r[0])} | {n(r[1])} | {n(r[2])} | {r[3]} to {r[4]} |"
    return ["## Corpus", "", "| | Segments | Stations | Markets | Dates |", "|---|---|---|---|---|",
            row("Full corpus", full), row("Study period (first incident - 2 days to last incident + 12)", study), "",
            f"Markets count each station in one market (stage 3's station table). The corpus's own market "
            f"labels number {full[5]} and {study[5]}: some stations' segments carry several labels.", ""]


def passes(paths, v):
    src = ', '.join(f"'{p}'" for p in paths)
    r = duckdb.sql(f"""SELECT count(*), count(DISTINCT victim_id),
                              count(*) FILTER (WHERE pass1_result IN ('passed')),
                              count(*) FILTER (WHERE pass2_result = 'matched'),
                              count(*) FILTER (WHERE pass1_result = 'error' OR pass2_result IN ('error', 'missing'))
                       FROM read_csv_auto([{src}], all_varchar=true, max_line_size=20000000, union_by_name=true)""").fetchone()
    return ["## Classification (all candidate rows, before the analysis window, market check and duplicate removal)", "",
            "| Step | Rows |", "|---|---|",
            f"| Candidates retrieved (stage 3) | {n(r[0])} across {n(r[1])} victims |",
            f"| Passed Pass 1 (about a police shooting) | {n(r[2])} ({pct(r[2], r[0])}) |",
            f"| Matched in Pass 2 (about this victim) | {n(r[3])} ({pct(r[3], r[2])} of Pass 1) |",
            f"| Errors / missing classifications | {n(r[4])} |",
            f"| After the analysis window, market check and duplicate removal: candidate segments / matches | "
            f"{n(v.n_candidates.sum())} / {n(v.coverage.sum())} |", ""]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--classified', nargs='+', help='classified candidate files, for Pass 1/2 counts')
    ap.add_argument('--out', default=str(OUT))
    args = ap.parse_args()

    v = pd.read_csv(config.VICTIM_DATASET)
    s = pd.read_csv(config.STORY_MATCHES, usecols=['victim_id', 'victim_date', 'transcript_datetime'])
    lines = [f"# Numbers sheet", "",
             f"Generated {date.today()} by `pipeline/06_numbers_sheet.py` from `data/final/` "
             f"and `figures/estimates/`. Cite numbers from here only.", "",
             f"Coverage counts segments aired {config.ANALYSIS_WINDOW[0]} to +{config.ANALYSIS_WINDOW[1]} days "
             f"from the incident date by a station in the victim's market; duplicate corpus segments "
             f"count once.", ""]
    lines += sample_flow(v) + coverage(v) + timing(v, s) + wapo(v) + crowdout(v) + models() + corpus(v)
    if args.classified:
        lines += passes(args.classified, v)
    with open(args.out, 'w') as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {args.out}")


if __name__ == '__main__':
    main()
