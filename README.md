# Local TV News Coverage of Police Shootings

Links every police shooting in the Gun Violence Archive (GVA) from 2021 to January 2025
to the local TV newscasts that covered it, then measures which shootings get covered
and how much.

For each of 7,646 people shot by police, the pipeline searches a corpus of local TV-news
transcripts from the victim's own media market. It keeps segments aired from two days
before to 12 days after the shooting that mention police, violence and something
identifying the victim. Two LLM passes then filter them. The result is 48,690 matched
news segments covering 5,141 victims.

Every number in the paper comes from `data/final/numbers_sheet.md`.

> **Note on transcript data.** The news transcripts come from a licensed commercial
> corpus whose data use agreement does not allow redistribution, so this repository
> contains no transcript text. Because the corpus is not included, stages 3 and 4 of the
> pipeline (candidate retrieval and LLM classification) cannot be rerun from this
> repository. `data/final/story_matches.csv.gz` keeps only the victim ID, incident date
> and air date of each matched segment: transcript text, station, market label, program
> name, air time and the classifier's output have been removed, and station names are
> omitted from the code and this README. The figures, models and
> `data/final/numbers_sheet.md` can still be reproduced from the files here, plus the
> public Census files that `pipeline/00_fetch_reference_data.py` downloads.

## Repository layout

```
data/        inputs and outputs (see data/README.md)
pipeline/    code that turns the inputs into data/final/
viz/         code for every figure in the paper
figures/     the figures, as produced by viz/ (model coefficients in figures/estimates/)
```

## Pipeline

```
GVA xlsx + 2014–2021 GVA merge
   │  01_extend_gva.py              add 2022–2025 incidents; lat/lon → county
   ▼
data/interim/gva_incidents_2014-2025.csv
   │  02_assign_media_markets.py    city/county → Nielsen DMA (dma_resolver.py)
   ▼
data/interim/gva_incidents_with_markets.csv
   │  03_match_transcripts.py       SQL join against the news corpus
   ▼
data/interim/candidate_transcripts.csv           605,605 victim × segment candidates
   │  04_classify_transcripts.py    Pass 1 gpt-5-nano, Pass 2 gpt-5-mini (prompts.py)
   ▼
data/interim/candidate_transcripts_classified.csv
   │  05_build_victim_dataset.py    coverage counts + Census, DMA, partisan lean, WaPo
   ▼
data/final/gva_victim_coverage.csv, data/final/story_matches.csv.gz
   │  viz/*, then 06_numbers_sheet.py
   ▼
figures/, data/final/numbers_sheet.md
```

| Stage | What it does |
|---|---|
| `00_fetch_reference_data.py` | Downloads the large public Census files (population estimates, county boundaries). |
| `01_extend_gva.py` | Adds 2022-01-01 to 2025-01-22 incidents from the GVA export to the 2014–2021 merge. One row per incident (worst outcome wins), reverse-geocoded to a county. |
| `02_assign_media_markets.py` | Assigns each incident to a Nielsen DMA: county lookup in the Patton county→DMA table, with city gazetteers and hand-checked overrides for the rest. |
| `03_match_transcripts.py` | One DuckDB pass over the corpus. A segment is a candidate if its station is in the victim's market (each station is assigned one market, because the corpus labels some stations' segments inconsistently), aired in the search window (configured as 2 days before to 14 days after the shooting), contains a law-enforcement term **and** a violence term, and contains the victim's first name, last name, city, county or age phrase ("23-year-old"). Cuts ±400-character snippets around each hit. |
| `03b_new_candidates.py` | For supplement runs: keeps the candidates of a partial re-search that no classified file already holds, so stage 4 classifies only those. |
| `04_classify_transcripts.py` | Pass 1 asks whether a snippet is about a police shooting; it sees no victim information. Pass 2 asks whether a Pass 1 survivor is about this specific victim; it sees the victim's name, date, place, age and gender. Five snippets per request, strict JSON output. |
| `05_build_victim_dataset.py` | Rebuilds the victim universe, counts matches aired −2 to +12 days from the incident by a station in the victim's market (duplicate corpus segments once), and adds county and DMA demographics, partisan lean, market news load, the suicide flag and the Washington Post merge. |
| `06_numbers_sheet.py` | Writes `data/final/numbers_sheet.md`: sample flow, coverage rates, timing, the WaPo match, model estimates and corpus size. |

### Running it

```bash
pip install -r requirements.txt
python pipeline/00_fetch_reference_data.py
python pipeline/01_extend_gva.py
python pipeline/02_assign_media_markets.py
CORPUS_PARQUET=/path/to/all_data.parquet python pipeline/03_match_transcripts.py
python pipeline/04_classify_transcripts.py        # reads OPENAI_API_KEY from .env
python pipeline/05_build_victim_dataset.py
for f in viz/*.py; do python "$f"; done; for f in viz/*.R; do Rscript "$f"; done
python pipeline/06_numbers_sheet.py
```

Stage 3 needs the transcript corpus, which can't be redistributed. Stage 4 makes about
166,000 OpenAI requests (about 127,000 in Pass 1 and 39,000 in Pass 2), and it resumes
if interrupted. Stages 1, 2 and 5 run in seconds. All paths are set in
`pipeline/config.py`.

Stages 3 and 4 can also run on part of the data: `MATCH_MARKETS="LABEL A|LABEL B"` and
`MATCH_OUTPUT=...` search only those markets' victims (keeping their victim IDs), and
`CLASSIFY_INPUT=...` / `CLASSIFY_OUTPUT=...` classify another candidate file.

### Figures

Run from the repository root. Each script reads `data/final/` and writes to `figures/`;
the map (fig02, fig02d) and density (fig14) scripts also read the Census files in
`data/raw/reference/census/`. The model scripts write their coefficient tables to
`figures/estimates/`, which the numbers sheet reads; fig01 and fig14 write their plotted values there too.

All models and figures use named, non-suicide victims; some also restrict to fatal or
WaPo-matched victims. Each script filters to its sample right after loading the data.

Re-running a script rewrites its PDF with a new creation timestamp, so git shows the
file as modified even when the figure is unchanged.

## How the frozen data were made

Three classification runs, all with the prompts in `pipeline/prompts.py`:

1. **Main run** (2026-07-02 to 07-04, commit `676d4bd` of the working repository):
   6,975 victims, 579,111 candidates.
2. **2026-11-02 run**: the 410 victims in the 13 markets whose names are spelled
   differently in the corpus than in the DMA table
   (`data/raw/reference/market_name_crosswalk.csv`). The main run found no candidates for
   them. They were re-searched with stage 3 (20,932 candidates) and classified with
   stage 4:

   ```bash
   MATCH_MARKETS="<the 13 GVA labels>" MATCH_OUTPUT=data/interim/reclassify_candidates.csv python pipeline/03_match_transcripts.py
   CLASSIFY_INPUT=data/interim/reclassify_candidates.csv CLASSIFY_OUTPUT=data/interim/reclassify_classified.csv python pipeline/04_classify_transcripts.py
   python pipeline/05_build_victim_dataset.py --classified <main-run classified file> data/interim/reclassify_classified.csv
   ```
3. **2026-11-05 run**: 5,562 candidates the first two runs never saw, for 144 victims in
   6 markets, from stations whose segments the corpus files under more than one market
   label (see "Market labels" below). Only these new candidates were classified; the
   earlier verdicts stand:

   ```bash
   MATCH_MARKETS="BOSTON|SHERMAN-DENISON TX and ADA-ARDMORE OK|LAFAYETTE, LA|OMAHA|CHARLOTTE|DOTHAN" MATCH_OUTPUT=data/interim/labelfix_candidates.csv python pipeline/03_match_transcripts.py
   python pipeline/03b_new_candidates.py --candidates data/interim/labelfix_candidates.csv --out data/interim/labelfix_new_candidates.csv --classified <main-run classified file> data/interim/reclassify_classified.csv
   CLASSIFY_INPUT=data/interim/labelfix_new_candidates.csv CLASSIFY_OUTPUT=data/interim/labelfix_classified.csv python pipeline/04_classify_transcripts.py
   python pipeline/05_build_victim_dataset.py --classified <main-run classified file> data/interim/reclassify_classified.csv data/interim/labelfix_classified.csv
   ```

This run replaces an earlier re-run (2026-09-06) of the same victims, which had two
problems:
- **Different prompts.** It used a later, unpublished revision of the prompts. That
  revision counts officer-shot stories in Pass 1 and accepts misspelled names and
  neighboring towns in Pass 2.
- **Wrong Springfield market.** It searched the Springfield-Holyoke DMA under the corpus
  label "SPRINGFIELD, MO" instead of "SPRINGFIELD MA".

For the 406 other victims, the new search reproduces that re-run's candidates row for
row. The two runs then classified them as follows:

| | 2026-09-06 re-run (later prompts) | 2026-11-02 run (main-run prompts) |
|---|---|---|
| Matches | 2,455 | 2,406 |
| Victims covered | 290 | 291 |

Three of the four Springfield, MA victims now have coverage (57 matches).

**Market labels.** The corpus labels each segment's market, and 13 stations' segments
carry more than one label. Stage 3 used to match that label exactly, so in the first two
runs these segments were never searched for their market's victims:

| Market | Labels in the corpus | Study-period segments not searched | Victims | Covered before → after |
|---|---|---|---|---|
| Boston (7 stations) | the market, its lowercase spelling, a regional label | 101,909 of 170,402 | 45 | 18% → 67% |
| Sherman-Denison/Ada-Ardmore (2 stations) | two spellings of the market | 4,524 of 5,870 | 13 | 0% → 38% |
| Lafayette, LA (1 station) | the market, "national" | 8,474 of 29,130 | 28 | 79% → 82% |
| Omaha (1 station) | the market, Houston | 8,969 of 82,562 | 31 | 68% → 71% |
| Charlotte (1 station) | the market, "national" | 3,791 of 85,508 | 85 | 78% → 78% |
| Dothan (1 station) | the market, "national" | 8 | 11 | 64% → 64% |

Houston's victims got 238 segments from an Omaha station as candidates instead. Stage 3 now
gives each station one market, its most common label over the study period ignoring case
and the national label (one Omaha station is pinned to Omaha), and matches on that. It writes the table to
`data/interim/station_markets.csv` and lists the stations with several labels. The
Sherman-Ada stations' label became a crosswalk row.

Stage 5 then applies three rules to all three runs' output:

- **Analysis window.** Stage 3 is configured to search −2/+14 days, but the runs covered
  different spans. The main run searched days −3 to +12: the whole window landed one day
  early at run time, though the code is the same in every version. The 2026-11-02 and
  2026-11-05 runs searched −2 to +13, because the end bound is midnight at the start of
  day +14. (Both bounds are midnight in the time zone of the machine running stage 3,
  America/Denver, so in Central and Eastern markets the first hour or two of day −2 falls
  outside those two runs.) Stage 5
  counts only segments aired −2 to +12 days from the incident, the span searched for
  every victim (`ANALYSIS_WINDOW` in `pipeline/config.py`).
- **Duplicate segments.** Some newscast segments appear in the corpus twice: same
  station, airtime, program and full text. Each counts once, as matched if either copy
  was. This removes 1,005 extra matches. In 232 duplicate groups the identical copies got
  different Pass 2 verdicts.
- **Station market.** Candidates from a station in another market than the victim's are
  dropped: the 238 Omaha-station segments found for Houston victims (`--keep-out-of-market` skips
  this).

Together: 605,605 candidates → 559,146 distinct segments in the window → 48,690 matches
covering 5,141 victims. The numbers sheet has the full flow.

What has been checked:

- Stages 1 and 2 reproduce the as-run incident files exactly (18,866 rows, every cell).
- Stage 5 with `--keep-duplicates --window -3 13 --keep-out-of-market`, run on the main
  run and the 2026-09-06 re-run, reproduces the earlier version of
  `gva_victim_coverage.csv` in every cell (with its `tier` column corrected) and the rows
  of its story file.
- The station-market search reproduces the earlier searches exactly in four control
  markets: Tampa, Little Rock and Fargo, row for row against the 2026-11-02 search, and
  Denver against the main run (days −2 to +12). In Houston it drops exactly the 238 Omaha-station
  rows. In the affected markets it finds every candidate the main run found, except 5
  Omaha segments aired just after midnight on day −2; the main run's copies of those
  remain in the data.
- In the frozen dataset only the coverage columns (`n_candidates`, `coverage`, `any`,
  `tier`) differ from that earlier version; the 7,646 victims and every other column are
  unchanged.
- The 2026-11-02 and 2026-11-05 stage 4 runs had no errors. The main run left 13 candidate rows
  unclassified after API errors; they count as unmatched.

Other notes:

- The Pass 2 prompt describes the search window as "±2 days, +30 days". That wording is
  stale. It is left unchanged so that every victim is classified with the same prompt.
- 5 of the 7,651 GVA victims from 2021 on have no media market and are not searched.
  - **Two in rural Alaska** (Golovin and Kotzebue).
  - **One with no location.**
  - **Two the market lookup missed:** LaPlace, LA (New Orleans) and LaSalle County, IL
    (Chicago). The county table spells their counties "ST JOHN THE BAP" and "LA SALLE".
    They are left out: a victim's ID is its position among victims with a market, so
    adding them would renumber about 5,300 victims already classified in the main run.

## Data sources and licenses

- Gun Violence Archive, <https://www.gunviolencearchive.org>
- The Washington Post, Fatal Force Database 2015–2024, CC BY-NC-SA 4.0,
  <https://github.com/washingtonpost/data-police-shootings>
- U.S. Census Bureau: county population estimates (cc-est2023), Gazetteer files,
  cartographic boundary files
- County presidential returns 2016 and 2020,
  <https://github.com/tonmcg/US_County_Level_Election_Results_08-20>
- County → Nielsen DMA, <https://github.com/alex-patton/US-TVDMA-BY-COUNTY>

`data/final/story_matches.csv.gz` contains short excerpts of licensed news transcripts.
Check the corpus license before making this repository public.
