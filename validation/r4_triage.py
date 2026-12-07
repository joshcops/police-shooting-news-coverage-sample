#!/usr/bin/env python3
"""
R4 web-story recall check, step 1: candidate triage for the victims in
R4_webstory_recall_frame.csv. Writes counts and Pass 2's stated reasons only; no
transcript text.

Candidates are counted as in stage 5: segments aired -2..+12 days from the incident
(ANALYSIS_WINDOW in pipeline/config.py) by a station in the victim's market (the table
stage 3 writes), each duplicate corpus segment once, so n_cand
equals n_candidates in data/final/gva_victim_coverage.csv. A duplicated segment counts as
passing Pass 1 if any copy did. The frame's station is a ';'-separated list when GVA
cites stories from several stations; a candidate from any of them counts.

Output columns, after the frame's in_sample, victim_id, gva_incident_id, fatal, station:
  n_cand            all candidates
  n_stn             candidates from the frame's station(s)
  n_stn_2d          those aired within 2 days of the incident date (days -2..+2)
  n_p1pass_stn_2d   those Pass 1 passed
  n_p1rej_stn_2d    those Pass 1 rejected
  n_matched         the victim's matched segments in the frozen data (0 = uncovered)
  pass2_reasons     Pass 2's reason for each n_p1pass_stn_2d segment, in airtime order (ties by text),
                    separated by " | "

Usage:
  python validation/r4_triage.py --frame <.../R4_webstory_recall_frame.csv> \\
      --classified <main-run classified file> data/interim/reclassify_classified.csv \\
                   data/interim/labelfix_classified.csv
"""
import argparse
import re
import sys
from pathlib import Path

import duckdb
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'pipeline'))
import config  # noqa: E402

KEEP = ['in_sample', 'victim_id', 'gva_incident_id', 'fatal', 'station']


def call_sign(s):
    """'KGET-TV' / 'kget' -> 'KGET'."""
    s = str(s).strip().upper()
    return re.sub(r'[-\s](TV|DT|CD|LD|CA)\d*$', '', s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--frame', required=True, type=Path)
    ap.add_argument('--classified', nargs='+', required=True)
    ap.add_argument('--out', type=Path, help='default: R4_triage.csv next to the frame')
    a = ap.parse_args()
    out = a.out or a.frame.with_name('R4_triage.csv')

    frame = pd.read_csv(a.frame)
    if frame.victim_id.duplicated().any():
        raise SystemExit('frame has more than one row per victim_id')
    fs = (frame[['victim_id', 'station']].assign(stn=frame.station.str.split(';'))
          .explode('stn').assign(stn=lambda d: d.stn.map(call_sign))[['victim_id', 'stn']]
          .drop_duplicates())
    lo, hi = config.ANALYSIS_WINDOW

    con = duckdb.connect()
    con.register('fs', fs)
    paths = ', '.join(f"'{p}'" for p in a.classified)
    con.execute(f"""
        CREATE TABLE raw AS
        SELECT victim_id, search_market, transcript_source, transcript_datetime, transcript_headline,
               md5(coalesce(transcript_text, '')) AS text_md5, pass1_result, pass2_result, llm_reason,
               date_diff('day', CAST(victim_date AS DATE),
                         CAST(substr(transcript_datetime, 1, 10) AS DATE)) AS day
        FROM read_csv_auto([{paths}], all_varchar=true, max_line_size=20000000,
                           union_by_name=true)
        WHERE victim_id IN (SELECT victim_id FROM fs)""")
    # as in stage 5: drop candidates from a station in another market than the victim's
    con.register('sm', pd.read_csv(config.STATION_MARKETS)[['station', 'market']].dropna())
    con.register('xw', pd.read_csv(config.MARKET_CROSSWALK))
    con.execute("""
        CREATE TABLE allowed AS
        SELECT r.search_market, sm.station
        FROM (SELECT DISTINCT search_market FROM raw) r
        LEFT JOIN xw ON r.search_market = xw.gva_market
        JOIN sm ON sm.market = upper(coalesce(xw.corpus_market, r.search_market))""")
    con.execute("""
        DELETE FROM raw WHERE NOT EXISTS (
            SELECT 1 FROM allowed a
            WHERE a.search_market = raw.search_market AND a.station = raw.transcript_source)""")
    # one row per (victim, station, airtime, program, text), as in stage 5
    con.execute(f"""
        CREATE TABLE seg AS
        SELECT victim_id, upper(trim(transcript_source)) AS stn, transcript_datetime, any_value(day) AS day,
               bool_or(pass2_result = 'matched') AS matched,
               bool_or(pass1_result = 'passed') AS p1pass,
               NOT bool_or(pass1_result = 'passed') AND bool_or(pass1_result = 'rejected') AS p1rej,
               first(llm_reason ORDER BY pass1_result = 'passed' DESC, llm_reason) AS reason
        FROM raw WHERE day BETWEEN {lo} AND {hi}
        GROUP BY victim_id, transcript_source, transcript_datetime, transcript_headline, text_md5""")
    counts = con.sql("""
        WITH s AS (
            SELECT seg.*, fs.stn IS NOT NULL AS at_stn, fs.stn IS NOT NULL AND abs(day) <= 2 AS at_stn_2d
            FROM seg LEFT JOIN fs USING (victim_id, stn))
        SELECT v.victim_id,
               count(s.victim_id) AS n_cand,
               count(*) FILTER (WHERE s.at_stn) AS n_stn,
               count(*) FILTER (WHERE s.at_stn_2d) AS n_stn_2d,
               count(*) FILTER (WHERE s.at_stn_2d AND s.p1pass) AS n_p1pass_stn_2d,
               count(*) FILTER (WHERE s.at_stn_2d AND s.p1rej) AS n_p1rej_stn_2d,
               count(*) FILTER (WHERE s.matched) AS n_matched,
               string_agg(s.reason, ' | ' ORDER BY s.transcript_datetime, s.reason)
                   FILTER (WHERE s.at_stn_2d AND s.p1pass) AS pass2_reasons
        FROM (SELECT DISTINCT victim_id FROM fs) v
        LEFT JOIN s USING (victim_id)
        GROUP BY v.victim_id""").df()

    res = frame[KEEP].merge(counts, on='victim_id', how='left')
    res.to_csv(out, index=False)
    n_err = (res.n_stn_2d - res.n_p1pass_stn_2d - res.n_p1rej_stn_2d).sum()
    print(f"wrote {out} ({len(res)} victims)")
    print(f"victims with no candidates at all: {(res.n_cand == 0).sum()}; "
          f"none from the frame station(s): {(res.n_stn == 0).sum()}; "
          f"covered in the frozen data: {(res.n_matched > 0).sum()}")
    print(f"station +-2-day candidates: {int(res.n_stn_2d.sum()):,} "
          f"(Pass 1 passed {int(res.n_p1pass_stn_2d.sum()):,}, rejected {int(res.n_p1rej_stn_2d.sum()):,}, "
          f"Pass 1 error {int(n_err)})")


if __name__ == '__main__':
    main()
