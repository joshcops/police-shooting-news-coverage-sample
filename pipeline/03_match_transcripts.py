"""
Stage 3. Retrieve candidate transcripts for every GVA victim (SQL matching).

Reads the DMA-tagged GVA incidents (data/interim/gva_incidents_with_markets.csv)
and runs one DuckDB join against the news corpus, then streams the hits through
snippet extraction.

Schema differences vs the WaPo script:
  - date          ←  date.y   (YYYY-MM-DD string)
  - state         ←  state.x  (two-letter abbreviation)
  - race / armed / police_departments_involved: absent in GVA → output NaN

Filters applied in the SQL join:
  - DMA match  (the market of the segment's station == incident's closest_markets,
    after translating the 14 GVA DMA labels that are spelled differently in the corpus
    via data/raw/reference/market_name_crosswalk.csv). Each station gets one market
    (build_station_markets), because the corpus does not label a station's segments
    consistently.
  - Date window: −DAYS_BEFORE to +DAYS_AFTER from incident date (stage 5 then counts
    only −2..+12; see ANALYSIS_WINDOW in config.py)
  - LE×violence keyword filter on transcript text
  - Per-victim identifier filter: transcript text must contain the victim's
    first OR last name OR shooting city OR shooting county OR age phrase
    ('21-year-old' etc.). Word-boundary regex, case-insensitive. Name/city/
    county terms <3 chars are skipped to avoid noise. Age catches breaking-news
    coverage that runs before the victim's name is released.

Snippet extraction (±SNIPPET_WINDOW chars per anchor) centers on BOTH the
LE/violence keywords AND the per-victim identifier patterns above, so the
LLM sees context around whichever signal(s) actually fired the filter.

Output schema matches the WaPo script so downstream LLM-classification stages
work unchanged.
"""

import os
import re
import time
from datetime import timedelta

import duckdb
import pandas as pd
import pyarrow.parquet as pq

import config

# --- Configuration ---
PARQUET_FILE = str(config.CORPUS_PARQUET)
INPUT_CSV = config.GVA_WITH_MARKETS
OUTPUT_CSV = str(config.CANDIDATES_CSV)
INTERMEDIATE_PARQUET = str(config.INTERIM / '_match_intermediate.parquet')

# GVA DMA label -> corpus "Market" label, for the 14 markets whose names differ.
MARKET_CROSSWALK = dict(pd.read_csv(config.MARKET_CROSSWALK)[['gva_market', 'corpus_market']].values)

# The corpus labels each segment's market, and some stations' segments carry several
# labels (two spellings of a market, a regional or "NATIONAL" label, or another market).
# Stations are matched on one market each (build_station_markets). Hand-pinned stations
# for close calls are read from an optional local file (station,market), kept out of this
# repository because it names corpus stations.
_OVERRIDES = config.REF / 'station_market_overrides.csv'
STATION_MARKET_OVERRIDES = (dict(pd.read_csv(_OVERRIDES)[['station', 'market']].values)
                            if _OVERRIDES.exists() else {})

# Optional partial re-search: MATCH_MARKETS="LABEL A|LABEL B" (GVA-side labels) searches
# only those markets' victims, keeping the victim_ids a full run assigns; MATCH_OUTPUT
# writes the candidates somewhere other than OUTPUT_CSV.
MATCH_MARKETS = set(filter(None, os.environ.get('MATCH_MARKETS', '').split('|')))
OUTPUT_CSV = os.environ.get('MATCH_OUTPUT', OUTPUT_CSV)

# Victim-date window. Transcripts start 2015-06-14, but 2016-2019 have missing
# months, so the study uses incidents from 2021-01-01 on.
START_DATE = '2021-01-01'

DAYS_BEFORE = 2
DAYS_AFTER = 14

LE_KEYWORDS = ["police", "sheriff", "officer", "deput", "trooper", "highway patrol", "law enforcement"]
VIOLENCE_KEYWORDS = ["shot", "shooting", "killed", "fatal", "opened fire", "firing", "gunfire", "wounded", "injured"]

CONTENT_KEYWORDS = LE_KEYWORDS + VIOLENCE_KEYWORDS
SNIPPET_WINDOW = 400

CHUNK_ROWS = 10_000


# ---------- snippet + flag helpers (unchanged from original) ----------

def extract_snippets(text, keywords=None, identifier_patterns=None, window=SNIPPET_WINDOW):
    """Extract ±window-char windows around every occurrence of:
      - any literal keyword in `keywords` (default: LE + violence), AND
      - any regex in `identifier_patterns` (per-victim: first/last name, city,
        county, age phrase — same patterns used by the SQL filter).

    Overlapping windows are merged. Including identifier matches as snippet
    anchors ensures the LLM sees the context around the victim-specific
    evidence, not just around the LE/violence terms."""
    if keywords is None:
        keywords = CONTENT_KEYWORDS
    if not isinstance(text, str) or not text:
        return ''
    text_lower = text.lower()
    matches = []
    for kw in keywords:
        for m in re.finditer(re.escape(kw.lower()), text_lower):
            keyword_center = (m.start() + m.end()) // 2
            start = max(0, keyword_center - window)
            end = min(len(text), keyword_center + window)
            matches.append((start, end))
    if identifier_patterns:
        for pat in identifier_patterns:
            if not pat:
                continue
            for m in re.finditer(pat, text, re.IGNORECASE):
                keyword_center = (m.start() + m.end()) // 2
                start = max(0, keyword_center - window)
                end = min(len(text), keyword_center + window)
                matches.append((start, end))
    if not matches:
        return ''
    matches.sort()
    merged = [matches[0]]
    for start, end in matches[1:]:
        if start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    snippets = [f'...{text[s:e]}...' for s, e in merged]
    return ' [...] '.join(snippets)


def get_last_name(full_name):
    if not isinstance(full_name, str) or not full_name.strip():
        return ''
    parts = full_name.replace('.', '').strip().split()
    if not parts:
        return ''
    suffixes = {'JR', 'SR', 'II', 'III', 'IV', 'V'}
    if len(parts) > 1 and parts[-1].upper() in suffixes:
        parts = parts[:-1]
    return parts[-1] if parts else ''


def get_first_name(full_name):
    if not isinstance(full_name, str) or not full_name.strip():
        return ''
    parts = full_name.replace('.', '').strip().split()
    return parts[0] if parts else ''


def word_boundary_pattern(term):
    """Build a case-insensitive \\bterm\\b regex pattern; return None if term is empty/short.
    Names/cities/counties shorter than 3 chars are too noisy (e.g. 'Le', 'Jo') so we skip them."""
    if not isinstance(term, str):
        return None
    t = term.strip()
    if len(t) < 3:
        return None
    return r'\b' + re.escape(t) + r'\b'


def age_phrase_pattern(age):
    """Build a regex that matches '{age}-year-old', '{age} year old', '{age} years old',
    etc. in transcript text. Returns None if age isn't a sensible integer.

    Why this helps: breaking-news coverage often runs before a name is released and
    refers to the victim only by age ('a 34-year-old man was shot...'). The exact-name
    filter misses these; the age filter catches them."""
    try:
        a = int(float(age))
    except (TypeError, ValueError):
        return None
    if a < 1 or a > 120:
        return None
    return r'\b' + str(a) + r'[\s-]?years?[\s-]?old\b'


def check_text_contains(text, search_term, word_boundary=False):
    if not isinstance(text, str) or not isinstance(search_term, str):
        return False
    if not text or not search_term:
        return False
    if word_boundary:
        return bool(re.search(r'\b' + re.escape(search_term) + r'\b', text, re.IGNORECASE))
    return search_term.lower() in text.lower()


def build_station_markets(con, first_day, last_day):
    """One market per corpus station: its most common "Market" label from first_day to
    last_day (YYYY-MM-DD), ignoring case and the "NATIONAL" label, then
    STATION_MARKET_OVERRIDES. Stations labeled only "NATIONAL" get no market. Writes the
    table to config.STATION_MARKETS and prints every station filed under several labels."""
    sm = con.execute(f"""
        WITH c AS (
            SELECT "Source Name" AS station, upper(trim("Market")) AS label, count(*) AS n
            FROM '{PARQUET_FILE}'
            WHERE substr("Date Time", 1, 10) BETWEEN ? AND ? AND "Market" IS NOT NULL
            GROUP BY 1, 2)
        SELECT station, arg_max(label, n) FILTER (WHERE label != 'NATIONAL') AS market,
               string_agg(label || ' ' || n, '; ' ORDER BY n DESC) AS labels,
               count(*) AS n_labels
        FROM c GROUP BY station ORDER BY station""", [first_day, last_day]).df()
    for station, market in STATION_MARKET_OVERRIDES.items():
        sm.loc[sm.station == station, 'market'] = market
    sm.to_csv(config.STATION_MARKETS, index=False)
    print(f"  {len(sm):,} stations, {sm.market.notna().sum():,} with a market -> {config.STATION_MARKETS}")
    for r in sm[sm.n_labels > 1].itertuples():
        print(f"    {r.station:<9} -> {r.market}   (labels: {r.labels})")
    return sm[sm.market.notna()][['station', 'market']]


# ---------- main ----------

def main():
    t0 = time.time()
    print(f"Loading victim data from {INPUT_CSV}...")
    victim_df = pd.read_csv(INPUT_CSV, low_memory=False)

    # Map GVA schema -> matching-script's expected column names
    victim_df = victim_df.rename(columns={'date.y': 'date', 'state.x': 'state'})
    victim_df['date'] = pd.to_datetime(victim_df['date'])
    victim_df = victim_df[victim_df['date'] >= START_DATE]
    print(f"  {len(victim_df):,} rows after date filter ({START_DATE}+)")

    # TEST MODE: same toggles as original script
    TEST_LIMIT = None
    RANDOM_SAMPLE = False
    SPECIFIC_VICTIM = None

    if SPECIFIC_VICTIM:
        victim_df = victim_df[victim_df['name'].str.contains(SPECIFIC_VICTIM, case=False, na=False)]
        print(f"TEST MODE: Specific victim '{SPECIFIC_VICTIM}' ({len(victim_df)} found)")
    elif TEST_LIMIT:
        if RANDOM_SAMPLE:
            victim_df = victim_df.sample(n=TEST_LIMIT, random_state=42)
            print(f"TEST MODE: Random sample of {TEST_LIMIT} victims")
        else:
            victim_df = victim_df.head(TEST_LIMIT)
            print(f"TEST MODE: Limited to first {TEST_LIMIT} victims")

    victim_df = victim_df[victim_df['closest_markets'].notna()].reset_index(drop=True)
    print(f"Processing {len(victim_df)} victims with valid markets "
          f"({victim_df['closest_markets'].nunique()} distinct markets).")
    if MATCH_MARKETS:
        print(f"  MATCH_MARKETS: searching only {victim_df.closest_markets.isin(MATCH_MARKETS).sum()} "
              f"victims in {len(MATCH_MARKETS)} markets -> {OUTPUT_CSV}")

    # Build the victim_filters DataFrame for the join, plus victim_info for snippet/flag pass.
    victim_filters_rows = []
    victim_info = {}
    n_skipped_no_match_terms = 0
    for idx, row in victim_df.iterrows():
        # GVA rows can have NaN name (~19%); include gva_id to keep ids unique and traceable
        name_str = row['name'] if pd.notna(row.get('name')) else f"gva_{row['gva_id']}"
        victim_id = f"{idx}_{name_str}"
        if MATCH_MARKETS and row['closest_markets'] not in MATCH_MARKETS:
            continue
        start_date = row['date'] - timedelta(days=DAYS_BEFORE)
        end_date = row['date'] + timedelta(days=DAYS_AFTER)
        first_name = get_first_name(row.get('name'))
        last_name = get_last_name(row.get('name'))
        city_val = row.get('city') if pd.notna(row.get('city')) else ''
        county_val = row.get('county_name') if pd.notna(row.get('county_name')) else ''
        first_pat = word_boundary_pattern(first_name)
        last_pat = word_boundary_pattern(last_name)
        city_pat = word_boundary_pattern(city_val)
        county_pat = word_boundary_pattern(county_val)
        age_pat = age_phrase_pattern(row.get('age'))
        if not any([first_pat, last_pat, city_pat, county_pat, age_pat]):
            # No usable identifier at all (no name, no city, no county, no age) — can't
            # filter, so skip this victim entirely rather than letting the whole DMA/date
            # window through unfiltered.
            n_skipped_no_match_terms += 1
            continue
        victim_filters_rows.append({
            'victim_id': victim_id,
            'market': MARKET_CROSSWALK.get(row['closest_markets'], row['closest_markets']).upper(),
            'start_date': start_date,
            'end_date': end_date,
            'first_name_pat': first_pat,
            'last_name_pat': last_pat,
            'city_pat': city_pat,
            'county_pat': county_pat,
            'age_pat': age_pat,
        })
        victim_info[victim_id] = {
            'victim_name': row.get('name'),
            'victim_last_name': last_name,
            'victim_date': row['date'],
            'victim_age': row.get('age'),
            'victim_gender': row.get('gender'),
            'victim_race': row.get('race'),                       # absent in GVA -> NaN
            'victim_city': row.get('city'),
            'victim_state': row.get('state'),
            'victim_armed': row.get('armed'),                     # absent in GVA -> NaN
            'police_departments_involved': row.get('police_departments_involved'),  # absent in GVA -> NaN
            'search_market': row['closest_markets'],
            'search_start_date': start_date,
            'search_end_date': end_date,
            # Identifier patterns reused for snippet centering — same regexes used
            # by the SQL filter, so the snippet captures context around whichever
            # identifier(s) actually matched in the text.
            'identifier_patterns': [p for p in (first_pat, last_pat, city_pat, county_pat, age_pat) if p],
        }
    victim_filters_df = pd.DataFrame(victim_filters_rows)
    if n_skipped_no_match_terms:
        print(f"  Skipped {n_skipped_no_match_terms:,} victims with no usable name/city/county term "
              f"(can't filter without one).")
    n_with_first = victim_filters_df['first_name_pat'].notna().sum()
    n_with_last = victim_filters_df['last_name_pat'].notna().sum()
    n_with_city = victim_filters_df['city_pat'].notna().sum()
    n_with_county = victim_filters_df['county_pat'].notna().sum()
    n_with_age = victim_filters_df['age_pat'].notna().sum()
    print(f"  Victim-match-term coverage: first={n_with_first:,}  last={n_with_last:,}  "
          f"city={n_with_city:,}  county={n_with_county:,}  age={n_with_age:,}  "
          f"(of {len(victim_filters_df):,})")

    # ---------- single-pass query ----------
    if os.path.exists(INTERMEDIATE_PARQUET):
        os.remove(INTERMEDIATE_PARQUET)

    con = duckdb.connect()
    con.execute("INSTALL icu; LOAD icu;")
    # Streaming-friendly settings: COPY doesn't need globally-sorted output (we sort
    # downstream if needed) and allowing a larger working set avoids OOM on large
    # victim pools.
    con.execute("SET preserve_insertion_order=false")
    con.execute("SET memory_limit='5GB'")          # leave headroom on 8GB machine
    con.execute("SET threads=4")                    # limit concurrent memory use
    con.execute("SET temp_directory='/tmp/duckdb_spill'")  # spill to disk on overflow
    con.register('victim_filters', victim_filters_df)

    # Station markets over the span any victim is searched in
    print("\nAssigning each station one market...")
    station_markets = build_station_markets(
        con, (victim_df['date'].min() - timedelta(days=DAYS_BEFORE)).strftime('%Y-%m-%d'),
        (victim_df['date'].max() + timedelta(days=DAYS_AFTER)).strftime('%Y-%m-%d'))
    con.register('station_markets', station_markets)
    unmatched = sorted(set(victim_filters_df.market) - set(station_markets.market))
    if unmatched:
        print(f"  markets with victims but no station in the corpus: {unmatched}")

    le_or = " OR ".join(f'"Full Text" ILIKE \'%{kw}%\'' for kw in LE_KEYWORDS)
    violence_or = " OR ".join(f'"Full Text" ILIKE \'%{kw}%\'' for kw in VIOLENCE_KEYWORDS)
    keyword_filter = f"(({le_or}) AND ({violence_or}))"

    # Per-victim identifier filter: text must contain victim's first OR last name OR
    # city OR county. Patterns are pre-built in Python with re.escape + word boundaries
    # to avoid partial-word false positives (e.g. "Lee" inside "fleet"). DuckDB's
    # regexp_matches takes a per-row pattern and 'i' flag for case-insensitive match.
    # NULL pattern columns (when a term was missing/too short) short-circuit to FALSE.
    identifier_filter = (
        '('
        '(v.first_name_pat IS NOT NULL AND regexp_matches(t."Full Text", v.first_name_pat, \'i\'))'
        ' OR (v.last_name_pat IS NOT NULL AND regexp_matches(t."Full Text", v.last_name_pat, \'i\'))'
        ' OR (v.city_pat IS NOT NULL AND regexp_matches(t."Full Text", v.city_pat, \'i\'))'
        ' OR (v.county_pat IS NOT NULL AND regexp_matches(t."Full Text", v.county_pat, \'i\'))'
        ' OR (v.age_pat IS NOT NULL AND regexp_matches(t."Full Text", v.age_pat, \'i\'))'
        ')'
    )

    query = f"""
        COPY (
            SELECT
                v.victim_id                              AS victim_id,
                t."Date Time"                            AS transcript_datetime,
                t."Market"                               AS transcript_market,
                t."Headline"                             AS transcript_headline,
                t."Source Name"                          AS transcript_source,
                t."Full Text"                            AS transcript_text
            FROM '{PARQUET_FILE}' AS t
            JOIN station_markets AS s ON t."Source Name" = s.station
            JOIN victim_filters AS v
              ON s.market = v.market
             AND CAST(t."Date Time" AS TIMESTAMPTZ) >= CAST(v.start_date AS TIMESTAMPTZ)
             AND CAST(t."Date Time" AS TIMESTAMPTZ) <= CAST(v.end_date AS TIMESTAMPTZ)
            WHERE {keyword_filter}
              AND {identifier_filter}
        ) TO '{INTERMEDIATE_PARQUET}' (FORMAT PARQUET)
    """

    print("\nRunning single-pass parquet scan + join...")
    print("  (one scan of the 24GB parquet, hash-joined with victim_filters in RAM)")
    t_query_start = time.time()
    con.execute(query)
    query_seconds = time.time() - t_query_start
    print(f"  done in {query_seconds:.1f}s")

    # ---------- streaming post-processing ----------
    pf = pq.ParquetFile(INTERMEDIATE_PARQUET)
    n_candidates = pf.metadata.num_rows
    print(f"\nFound {n_candidates:,} candidate transcripts. Computing snippets + flags...")

    if os.path.exists(OUTPUT_CSV):
        os.remove(OUTPUT_CSV)

    total_written = 0
    flag_city_count = 0
    flag_name_count = 0
    flag_both_count = 0
    matches_per_victim = {}
    first_chunk = True

    for batch in pf.iter_batches(batch_size=CHUNK_ROWS):
        chunk = batch.to_pandas()
        out_rows = []
        for _, r in chunk.iterrows():
            vi = victim_info[r['victim_id']]
            snippet = extract_snippets(r['transcript_text'],
                                       identifier_patterns=vi['identifier_patterns'])
            mentions_city = (
                check_text_contains(snippet, vi['victim_city']) if vi['victim_city'] else False
            )
            mentions_last_name = (
                check_text_contains(snippet, vi['victim_last_name'], word_boundary=True)
                if vi['victim_last_name'] else False
            )
            out_rows.append({
                'victim_id': r['victim_id'],
                'victim_name': vi['victim_name'],
                'victim_date': vi['victim_date'],
                'victim_age': vi['victim_age'],
                'victim_gender': vi['victim_gender'],
                'victim_race': vi['victim_race'],
                'victim_city': vi['victim_city'],
                'victim_state': vi['victim_state'],
                'victim_armed': vi['victim_armed'],
                'police_departments_involved': vi['police_departments_involved'],
                'search_market': vi['search_market'],
                'search_start_date': vi['search_start_date'],
                'search_end_date': vi['search_end_date'],
                'transcript_datetime': r['transcript_datetime'],
                'transcript_market': r['transcript_market'],
                'transcript_headline': r['transcript_headline'],
                'transcript_source': r['transcript_source'],
                'transcript_text': r['transcript_text'],
                'snipped_transcript': snippet,
                'mentions_victim_city': mentions_city,
                'mentions_victim_last_name': mentions_last_name,
            })
            flag_city_count += int(mentions_city)
            flag_name_count += int(mentions_last_name)
            if mentions_city and mentions_last_name:
                flag_both_count += 1
            matches_per_victim[r['victim_id']] = matches_per_victim.get(r['victim_id'], 0) + 1
        out_df = pd.DataFrame(out_rows)
        out_df.to_csv(OUTPUT_CSV, mode='w' if first_chunk else 'a',
                      header=first_chunk, index=False)
        first_chunk = False
        total_written += len(out_df)
        print(f"  written {total_written:,} / {n_candidates:,}")

    con.close()

    # ---------- summary ----------
    elapsed = time.time() - t0
    print(f"\nSaved {total_written:,} rows to {OUTPUT_CSV}")
    print(f"Total wall time: {elapsed:.1f}s "
          f"({elapsed/60:.1f} min; query: {query_seconds:.1f}s)")
    if matches_per_victim:
        n_victims = len(matches_per_victim)
        counts = list(matches_per_victim.values())
        print("\n--- Summary ---")
        print(f"Unique victims with matches: {n_victims:,}")
        print(f"Total candidate transcripts: {total_written:,}")
        print(f"Average candidates per victim: {total_written/n_victims:.1f}")
        print(f"Min / median / max per victim: "
              f"{min(counts)} / {int(sorted(counts)[len(counts)//2])} / {max(counts)}")
        print("\nRelevance flags:")
        print(f"  Mentions victim city:      {flag_city_count:,} "
              f"({100*flag_city_count/total_written:.1f}%)")
        print(f"  Mentions victim last name: {flag_name_count:,} "
              f"({100*flag_name_count/total_written:.1f}%)")
        print(f"  Mentions both:             {flag_both_count:,} "
              f"({100*flag_both_count/total_written:.1f}%)")
    print(f"\nNote: rows are not globally sorted (streaming write). Sort downstream if needed.")
    print(f"Intermediate parquet kept at {INTERMEDIATE_PARQUET} "
          f"(delete to reclaim space).")


if __name__ == "__main__":
    main()
