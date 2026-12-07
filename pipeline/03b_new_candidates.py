"""
Stage 3b (supplement runs only). Keep the candidates of a partial re-search that no
classified file already holds, so stage 4 classifies only those and stage 5 adds them to
the earlier runs' verdicts. A candidate is already held if a classified file has the same
victim, station, airtime, program and full text (stage 5's duplicate key).

Usage:
  python pipeline/03b_new_candidates.py --candidates re-search.csv --out new.csv \\
      --classified <main-run classified file> data/interim/reclassify_classified.csv
"""
import argparse

import duckdb

COLS = ['victim_id', 'transcript_source', 'transcript_datetime', 'transcript_headline']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--candidates', required=True)
    ap.add_argument('--classified', nargs='+', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()

    con = duckdb.connect()
    con.execute(f"""CREATE TABLE cand AS SELECT * FROM read_csv_auto('{a.candidates}', all_varchar=true,
                                                                     max_line_size=20000000)""")
    paths = ', '.join(f"'{p}'" for p in a.classified)
    con.execute(f"""
        CREATE TABLE held AS
        SELECT DISTINCT {', '.join(COLS)}, md5(coalesce(transcript_text, '')) AS text_md5
        FROM read_csv_auto([{paths}], all_varchar=true, max_line_size=20000000, union_by_name=true)
        WHERE victim_id IN (SELECT victim_id FROM cand)""")
    same = ' AND '.join(f'h.{c} IS NOT DISTINCT FROM c.{c}' for c in COLS)
    con.execute(f"""
        CREATE TABLE new AS SELECT c.* FROM cand c
        WHERE NOT EXISTS (SELECT 1 FROM held h
                          WHERE {same} AND h.text_md5 = md5(coalesce(c.transcript_text, '')))""")
    con.execute(f"COPY new TO '{a.out}' (HEADER, DELIMITER ',')")
    n_cand, n_new = con.sql("SELECT (SELECT count(*) FROM cand), (SELECT count(*) FROM new)").fetchone()
    n_v = con.sql("SELECT count(DISTINCT victim_id) FROM new").fetchone()[0]
    print(f"{n_cand:,} candidates -> {n_new:,} not yet classified ({n_v:,} victims) -> {a.out}")


if __name__ == '__main__':
    main()
