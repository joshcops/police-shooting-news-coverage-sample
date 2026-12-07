# Numbers sheet

Generated 2026-11-05 by `pipeline/06_numbers_sheet.py` from `data/final/` and `figures/estimates/`. Cite numbers from here only.

Coverage counts segments aired -2 to +12 days from the incident date by a station in the victim's market; duplicate corpus segments count once.

## Sample

| Step | N |
|---|---|
| GVA victims, 2021-01-01 to 2025-01-21 | 7,651 |
| ...with no assignable media market | 5 |
| Victims searched (dataset rows) | 7,646 |
| ...fatal / non-fatal | 5,480 / 2,166 |
| ...with >=1 candidate segment | 7,414 |
| ...with >=1 matched segment | 5,141 (67.2%) |
| ...unnamed in GVA | 1,819 |
| ...suicide-tagged | 1,021 |
| **Analysis sample: named, non-suicide** | **5,143** |
| ...fatal / non-fatal | 3,866 / 1,277 |
| Media markets (searched / in analysis sample) | 205 / 201 |

## Coverage (analysis sample)

| | All | Fatal | Non-fatal |
|---|---|---|---|
| Any coverage, % [95% CI] | 77.2% [76.1, 78.4] | 79.3% [78.0, 80.5] | 71.0% [68.5, 73.4] |
| Segments per covered victim, mean | 10.32 | 10.85 | 8.52 |
| Segments per covered victim, median | 7 | 8 | 6 |
| Matched segments, total | 40,975 | 33,247 | 7,728 |

## Timing (analysis sample; day 0 = incident date)

Matched segments span days -2 to 12; 43 aired before the incident date.

| | Fatal | Non-fatal |
|---|---|---|
| Share of segments aired by day 0 | 31.6% | 35.4% |
| Share of segments aired by day 1 | 60.8% | 64.1% |
| Share of segments aired by day 3 | 80.3% | 82.2% |
| Share of segments aired by day 5 | 88.3% | 90.2% |
| Share of segments aired by day 7 | 93.2% | 94.8% |
| Victims covered on day 0 | 41.5% | 38.6% |
| Victims covered on day 1 | 45.2% | 36.9% |

## Washington Post Fatal Force match

| Group | Matched / N |
|---|---|
| All fatal victims | 3,507 / 5,480 (64.0%) |
| Named fatal victims | 3,507 / 4,549 (77.1%) |
| Named, non-suicide fatal (WaPo model sample before missing covariates) | 3,419 / 3,866 (88.4%) |
| Non-fatal victims matched (GVA status disagrees with WaPo) | 13 |

## Crowd-out (fig4: covered victims, within-market)

- Coverage per additional same-market shooting in prior 30 days: 0.965 (p = 0.00054; n = 3,972 covered victims, 196 markets)
- Per +1 SD of recent competition, SD across all analysis-sample victims (2.66): -8.9%
- Per +1 SD within markets (1.42): -4.9%

## Models (OR = extensive margin, IRR = intensive; 95% CI clustered by market)

**All shootings (named, non-suicide)**

| | pooled: OR | pooled: IRR | market FE: OR | market FE: IRR |
|---|---|---|---|---|
| n | 5,120 | 3,964 | 4,877 | 3,953 |
| Fatal shooting (ref non-fatal) | 1.65 (1.40–1.95) | 1.31 (1.23–1.40) | 1.71 (1.41–2.07) | 1.32 (1.23–1.40) |
| Female victim | 1.24 (0.93–1.66) | 1.04 (0.91–1.19) | 1.31 (0.97–1.78) | 1.06 (0.92–1.22) |
| Victim age | 0.93 (0.87–1.00) | 0.93 (0.89–0.96) | 0.93 (0.86–1.00) | 0.91 (0.87–0.95) |
| County density (log) | 1.50 (1.30–1.72) | 1.20 (1.09–1.32) | 1.64 (1.34–2.02) | 1.31 (1.20–1.43) |
| County share of market pop. | 1.08 (0.93–1.25) | 1.02 (0.93–1.13) | 1.00 (0.82–1.22) | 0.96 (0.88–1.05) |
| County % Black | 0.93 (0.81–1.08) | 0.90 (0.85–0.96) | 0.87 (0.72–1.06) | 0.99 (0.90–1.10) |
| County % Hispanic | 0.94 (0.84–1.06) | 0.92 (0.86–0.98) | 1.03 (0.84–1.25) | 1.04 (0.94–1.15) |
| Market density (log) | 0.84 (0.72–0.96) | 1.05 (0.98–1.12) | — | — |
| Market size (incidents) | 0.75 (0.63–0.89) | 0.86 (0.79–0.94) | — | — |
| Recent competition (30d) | 0.89 (0.81–0.97) | 0.96 (0.91–1.01) | 0.89 (0.82–0.97) | 0.95 (0.90–1.00) |
| County Dem lean (PVI) | 1.21 (1.03–1.41) | 1.16 (1.08–1.26) | 1.27 (1.02–1.57) | 1.06 (0.95–1.18) |

**WaPo-matched fatal (named, non-suicide)**

| | pooled: OR | pooled: IRR | market FE: OR | market FE: IRR |
|---|---|---|---|---|
| n | 3,400 | 2,735 | 3,092 | 2,725 |
| Female victim | 1.22 (0.79–1.86) | 0.93 (0.80–1.07) | 1.33 (0.84–2.11) | 1.00 (0.85–1.18) |
| Victim age | 0.96 (0.88–1.04) | 0.93 (0.88–0.98) | 0.97 (0.89–1.07) | 0.91 (0.85–0.96) |
| Race: Black (ref White) | 1.03 (0.84–1.27) | 1.18 (1.04–1.34) | 1.14 (0.90–1.44) | 1.21 (1.06–1.38) |
| Race: Hispanic | 0.85 (0.66–1.09) | 1.01 (0.89–1.15) | 0.84 (0.65–1.10) | 1.04 (0.93–1.17) |
| Race: Other | 0.96 (0.52–1.76) | 1.09 (0.87–1.36) | 1.26 (0.63–2.51) | 1.07 (0.85–1.35) |
| Race: Unknown | 0.81 (0.64–1.04) | 1.01 (0.90–1.12) | 0.81 (0.60–1.08) | 1.02 (0.91–1.14) |
| County density (log) | 1.49 (1.27–1.75) | 1.14 (1.02–1.27) | 1.67 (1.29–2.16) | 1.25 (1.11–1.40) |
| County share of market pop. | 1.10 (0.93–1.30) | 1.00 (0.91–1.09) | 1.07 (0.81–1.42) | 0.94 (0.86–1.04) |
| County % Black | 0.96 (0.82–1.13) | 0.91 (0.85–0.98) | 0.98 (0.77–1.24) | 1.05 (0.93–1.19) |
| County % Hispanic | 1.01 (0.88–1.16) | 0.93 (0.86–1.00) | 1.19 (0.95–1.48) | 1.05 (0.92–1.20) |
| Market density (log) | 0.83 (0.70–1.00) | 1.04 (0.97–1.12) | — | — |
| Market size (incidents) | 0.74 (0.64–0.85) | 0.90 (0.82–1.00) | — | — |
| Recent competition (30d) | 0.88 (0.80–0.97) | 0.94 (0.89–1.00) | 0.88 (0.79–0.98) | 0.94 (0.89–1.00) |
| County Dem lean (PVI) | 1.20 (0.99–1.45) | 1.18 (1.09–1.29) | 1.11 (0.83–1.49) | 1.04 (0.91–1.20) |
| Unarmed (ref armed) | 0.97 (0.59–1.60) | 1.36 (1.07–1.74) | 0.85 (0.49–1.46) | 1.44 (1.12–1.86) |
| Body camera present | 1.37 (1.09–1.71) | 1.27 (1.16–1.39) | 1.34 (1.03–1.74) | 1.24 (1.15–1.34) |
| Signs of mental illness | 1.22 (0.88–1.70) | 1.09 (0.98–1.21) | 1.29 (0.88–1.88) | 1.06 (0.95–1.18) |

**Non-fatal (named, non-suicide)**

| | pooled: OR | pooled: IRR |
|---|---|---|
| n | 1,273 | 906 |
| Female victim | 1.23 (0.71–2.13) | 1.12 (0.87–1.45) |
| Victim age | 0.89 (0.78–1.02) | 0.96 (0.91–1.02) |
| County density (log) | 1.49 (1.14–1.94) | 1.29 (1.15–1.45) |
| County share of market pop. | 1.05 (0.85–1.29) | 1.04 (0.91–1.18) |
| County % Black | 0.85 (0.70–1.04) | 0.85 (0.78–0.92) |
| County % Hispanic | 0.87 (0.71–1.07) | 0.90 (0.82–0.99) |
| Market density (log) | 0.82 (0.65–1.03) | 1.02 (0.94–1.10) |
| Market size (incidents) | 0.79 (0.55–1.15) | 0.78 (0.70–0.88) |
| Recent competition (30d) | 0.89 (0.70–1.13) | 1.01 (0.90–1.13) |
| County Dem lean (PVI) | 1.15 (0.93–1.42) | 1.09 (0.97–1.22) |

## Corpus

| | Segments | Stations | Markets | Dates |
|---|---|---|---|---|
| Full corpus | 19,642,232 | 769 | 209 | 2015-06-14 to 2025-09-08 |
| Study period (first incident - 2 days to last incident + 12) | 11,735,319 | 724 | 206 | 2020-12-30 to 2025-02-02 |

Markets count each station in one market (stage 3's station table). The corpus's own market labels number 213 and 210: some stations' segments carry several labels.

## Classification (all candidate rows, before the analysis window, market check and duplicate removal)

| Step | Rows |
|---|---|
| Candidates retrieved (stage 3) | 605,605 across 7,417 victims |
| Passed Pass 1 (about a police shooting) | 174,647 (28.8%) |
| Matched in Pass 2 (about this victim) | 49,781 (28.5% of Pass 1) |
| Errors / missing classifications | 13 |
| After the analysis window, market check and duplicate removal: candidate segments / matches | 559,146 / 48,690 |

