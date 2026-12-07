# Data

```
data/
├── raw/                      inputs, as obtained
│   ├── gva/                  Gun Violence Archive
│   ├── wapo/                 Washington Post Fatal Force
│   └── reference/            geocoding, Census, election and market-label tables
├── interim/                  written by the pipeline; not committed
└── final/                    the outputs used in the paper
```

The TV-news transcript corpus is **not included**. It is licensed from the vendor
and about 24 GB. See the main README.

## final/

| File | Rows | What it is |
|---|---|---|
| `gva_victim_coverage.csv` | 7,646 | One row per GVA victim searched (incident on or after 2021-01-01 with a media market). Coverage counts plus geographic, demographic, political and WaPo covariates. This is the analysis dataset. |
| `story_matches.csv.gz` | 48,690 | One row per news segment matched to a victim by both LLM passes and aired −2 to +12 days from the incident by a station in the victim's market (5,141 victims). Includes the snippet the model read and its evidence quote. |
| `numbers_sheet.md` | | Every number the paper reports, written by `pipeline/06_numbers_sheet.py`. |
| `county_to_tvdma.parquet` | 3,124 | Patton county-to-DMA table keyed to 2020 county FIPS; used by the map figures. |

### `gva_victim_coverage.csv` columns

**Identity and incident (from GVA)**

| Column | Meaning |
|---|---|
| `victim_id` | `{row index}_{name}` (or `{row index}_gva_{gva_id}` when unnamed); the key used throughout the pipeline |
| `incident_id`, `gva_id` | GVA incident and participant IDs |
| `victim_name`, `victim_age`, `victim_gender` | As recorded by GVA; name missing for ~24%, age for ~23% |
| `victim_date`, `victim_city`, `victim_county`, `victim_state` | Incident date and location |
| `search_market` | Nielsen DMA assigned in stage 2 (label as spelled in the GVA-side table) |
| `county_fips` | Incident county FIPS; `fips_loc` is the same with old Connecticut counties mapped to 2022 planning regions |
| `dma_name` | Patton TVDMA name for `search_market` |

**Coverage (from the classifier)**

| Column | Meaning |
|---|---|
| `n_candidates` | Distinct candidate segments retrieved by stage 3 and aired −2 to +12 days from the incident by a station in the victim's market |
| `coverage` | Of those, segments matched to this victim by both LLM passes. A segment the corpus holds twice (same station, airtime, program and text) counts once. |
| `any` | 1 if `coverage > 0` |
| `tier` | `A_matched` (coverage > 0), `B_no_match` (candidates but no match), `C_no_candidate` |

**Victim flags**

| Column | Meaning |
|---|---|
| `fatal` | 1 if GVA status is Killed |
| `named` | 1 if GVA gives a name |
| `suicide` | 1 if the incident carries GVA's `Suicide^` or "perpetrator suicide" tags. Excluded from models and figures, kept here. |
| `female`, `gender_missing`, `age_missing` | Indicators |
| `age_i` | Age with missing values set to the sample median |

**Place: incident county (`loc_`) and media market (`dma_`)**, Census 2023 estimates

| Column | Meaning |
|---|---|
| `loc_pop`, `dma_pop` | Population |
| `loc_density`, `dma_density` | People per square mile of land (2023 Gazetteer) |
| `loc_pct_*`, `dma_pct_*` | Share Hispanic, non-Hispanic White, Black, Asian, Native (AIAN + NHPI), two or more races, other |
| `loc_share_of_dma_pop` | County population ÷ DMA population |
| `ak_dma_approx` | 1 for Alaska, where DMA membership is approximated from anchor boroughs |
| `loc_pvi`, `dma_pvi` | Partisan lean: mean of 2016 and 2020 Democratic two-party share minus the national share, in points (+ = Democratic) |

**Market news load**

| Column | Meaning |
|---|---|
| `mkt_incidents` | GVA incidents in the same market from 2021-01-01 to the last victim date |
| `mkt_inc_q` | Quartile of `mkt_incidents` across markets (1 = fewest) |
| `comp_7`, `comp_30` | Same-market GVA incidents dated 1–7 / 1–30 days before this one (same-day incidents not counted; all years of GVA) |

**Washington Post Fatal Force** (missing when `wapo_matched == 0`)

| Column | Meaning |
|---|---|
| `wapo_matched` | 1 if matched. Pass A: exact normalized full name + state, nearest date within 10 days. Pass B (the rest): first + last name token + state, within 3 days. Named victims only. |
| `wapo_race`, `wapo_armed`, `wapo_flee`, `wapo_body_camera`, `wapo_mental_illness` | WaPo's `race`, `armed`, `flee`, `body_camera`, `signs_of_mental_illness` |

### `story_matches.csv.gz` columns

`victim_id`, `victim_date`, `transcript_datetime` (the segment's air date; time of day
removed in this copy). Stage 5 also writes the segment's station, market label, program
name and air time, the classifier's confidence and quote, and the transcript excerpt the
models read. This copy omits all of them because they come from the licensed corpus; the
figures and numbers sheet need only the air date.

## raw/

| File | Source |
|---|---|
| `gva/gva_officer_involved_20120101-20250122.xlsx` | Gun Violence Archive, "All Officer Involved with Participant Information", export covering 2012-01-01 to 2025-01-22 |
| `gva/gva_spotlite_merge_2014-2021.csv` | GVA participant records 2014–2021 merged with Fatal Encounters and Chicago COPA (`source` column); base for stage 1 |
| `wapo/wapo_fatal_force_export_2025-11-19.csv` | Washington Post, Fatal Force database, exported 2025-11-19. CC BY-NC-SA 4.0. <https://github.com/washingtonpost/data-police-shootings> |
| `reference/market_name_crosswalk.csv` | 14 DMA labels spelled differently in the GVA-side table and the corpus |
| `reference/geocoding/tvdma_by_county.csv` | County → Nielsen DMA, <https://github.com/alex-patton/US-TVDMA-BY-COUNTY> |
| `reference/geocoding/us_cities_reference.csv` | City → county, <https://github.com/kelvins/US-Cities-Database> |
| `reference/geocoding/us_cities_grammakov.csv` | City → county, <https://github.com/grammakov/USA-cities-and-states> |
| `reference/geocoding/us_zip_county.csv` | City/ZIP → county, <https://github.com/scpike/us-state-county-zip> |
| `reference/census/2020_Gaz_counties_national.txt`, `2023_…` | Census Gazetteer county files (names, land area) |
| `reference/census/cc-est2023-alldata.csv` | Census county population by age, sex, race and Hispanic origin, 2020–2023. Downloaded by `pipeline/00_fetch_reference_data.py`. |
| `reference/census/cb_2020_us_county_500k/`, `cb_2024_…/` | Census cartographic county boundaries. Downloaded by stage 0. |
| `reference/elections/county_pres_2016.csv`, `…_2020.csv` | County presidential returns, <https://github.com/tonmcg/US_County_Level_Election_Results_08-20> |
