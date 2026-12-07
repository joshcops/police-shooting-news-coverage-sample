"""
Stage 4. Two-pass LLM classification of the candidate transcripts.

  Pass 1 (gpt-5-nano): keep snippets about a police shooting (no victim info shown).
  Pass 2 (gpt-5-mini): of those, keep snippets about THIS victim (victim info shown).

Prompts, schemas and model settings live in prompts.py.

Processes victims in chunks of CHUNK_VICTIMS. After each chunk, results are
appended to the output CSV and completed victim_ids are written to a state file,
so an interrupted run resumes where it left off (a half-finished chunk is redone).

Usage:
  export OPENAI_API_KEY=...
  python pipeline/04_classify_transcripts.py
  # to start over: delete data/interim/candidate_transcripts_classified.csv and classify_state.json
  CLASSIFY_INPUT=in.csv CLASSIFY_OUTPUT=out.csv python pipeline/04_classify_transcripts.py
"""

import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd
from openai import OpenAI, RateLimitError

sys.stdout.reconfigure(line_buffering=True)

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


import config
from prompts import (
    PASS1_SYSTEM, PASS2_SYSTEM_INSTRUCTIONS, PASS1_SCHEMA, PASS2_SCHEMA,
    PASS1_MODEL, PASS2_MODEL, PASS1_BATCH_SIZE, PASS2_BATCH_SIZE,
    PASS1_REASONING_EFFORT, PASS2_REASONING_EFFORT,
    MAX_COMPLETION_TOKENS_PASS1, MAX_COMPLETION_TOKENS_PASS2,
    build_pass1_user, build_pass2_user, extract_json as extract_json_from_response,
)

# --- Configuration ---
# Set TEST_LIMIT_VICTIMS=N to process only the first N victims (a trial run).
# Trial output uses a separate filename so it doesn't overwrite the real run.
_test_limit_env = os.environ.get('TEST_LIMIT_VICTIMS', '').strip()
TEST_LIMIT_VICTIMS = int(_test_limit_env) if _test_limit_env else None

_suffix = f'_trial{TEST_LIMIT_VICTIMS}' if TEST_LIMIT_VICTIMS else ''
# CLASSIFY_INPUT / CLASSIFY_OUTPUT classify another candidate file (e.g. a partial
# re-search) without touching the main run's output; the state file sits beside it.
INPUT_CSV = Path(os.environ.get('CLASSIFY_INPUT', config.CANDIDATES_CSV))
_out = Path(os.environ.get('CLASSIFY_OUTPUT', config.CLASSIFIED_CSV))
_state = _out.with_name(_out.stem + '_state.json') if 'CLASSIFY_OUTPUT' in os.environ else config.CLASSIFY_STATE
OUTPUT_CSV = _out.with_name(_out.stem + _suffix + '.csv')
STATE_FILE = _state.with_name(_state.stem + _suffix + '.json')

MAX_CONCURRENT_REQUESTS = 5      # holds within 200k TPM for nano
CHUNK_VICTIMS = 50               # checkpoint granularity

MAX_RETRIES = 5
INITIAL_BACKOFF = 2

OUTPUT_COLS = [
    # All input columns are preserved + these classification columns appended:
    'llm_verified', 'llm_confidence', 'llm_reason', 'pass1_result', 'pass2_result',
]


# ---------------- Classifier calls (using imported batch prompts) ----------------

def classify_pass1(client, candidates):
    """Pass 1: police-shooting filter (PASS1_SYSTEM, 15 worked examples) + strict JSON schema."""
    user_msg = build_pass1_user(candidates)
    for attempt in range(MAX_RETRIES):
        try:
            resp = client.chat.completions.create(
                model=PASS1_MODEL,
                max_completion_tokens=MAX_COMPLETION_TOKENS_PASS1,
                reasoning_effort=PASS1_REASONING_EFFORT,
                response_format=PASS1_SCHEMA,
                timeout=60.0,
                messages=[
                    {"role": "system", "content": PASS1_SYSTEM},
                    {"role": "user", "content": user_msg},
                ],
            )
            text = resp.choices[0].message.content
            if not text:
                refusal = getattr(resp.choices[0].message, 'refusal', None)
                return {}, f"Pass 1 empty response (refusal={refusal})"
            result = extract_json_from_response(text)
            return {it["id"]: {"is_police_shooting": it.get("is_police_shooting", False)}
                    for it in result.get("classifications", [])}, None
        except RateLimitError as e:
            if attempt < MAX_RETRIES - 1:
                time.sleep(INITIAL_BACKOFF * (2 ** attempt))
                continue
            return {}, f"Pass 1 rate limit after {MAX_RETRIES} retries: {e}"
        except json.JSONDecodeError as e:
            return {}, f"Pass 1 JSON error: {e}"
        except Exception as e:
            return {}, f"Pass 1 API error: {e}"


def classify_pass2(client, victim_info, candidates):
    """Pass 2: specific-victim ID (PASS2_SYSTEM_INSTRUCTIONS: disqualifier rules +
    8 worked examples) + strict JSON schema."""
    user_msg = build_pass2_user(victim_info, candidates)
    for attempt in range(MAX_RETRIES):
        try:
            resp = client.chat.completions.create(
                model=PASS2_MODEL,
                max_completion_tokens=MAX_COMPLETION_TOKENS_PASS2,
                reasoning_effort=PASS2_REASONING_EFFORT,
                response_format=PASS2_SCHEMA,
                timeout=120.0,
                messages=[
                    {"role": "system", "content": PASS2_SYSTEM_INSTRUCTIONS},
                    {"role": "user", "content": user_msg},
                ],
            )
            text = resp.choices[0].message.content
            if not text:
                refusal = getattr(resp.choices[0].message, 'refusal', None)
                return {}, f"Pass 2 empty response (refusal={refusal})"
            result = extract_json_from_response(text)
            return {it["id"]: {"match": it.get("match", False),
                               "confidence": it.get("confidence", "unknown"),
                               "reason": it.get("evidence", it.get("reason", ""))}
                    for it in result.get("classifications", [])}, None
        except RateLimitError as e:
            if attempt < MAX_RETRIES - 1:
                time.sleep(INITIAL_BACKOFF * (2 ** attempt))
                continue
            return {}, f"Pass 2 rate limit after {MAX_RETRIES} retries: {e}"
        except json.JSONDecodeError as e:
            return {}, f"Pass 2 JSON error: {e}"
        except Exception as e:
            return {}, f"Pass 2 API error: {e}"


# ---------------- State / output helpers ----------------

def load_state():
    if STATE_FILE.exists():
        with open(STATE_FILE) as f:
            return json.load(f)
    return {"completed_victim_ids": []}


def save_state(state):
    tmp = STATE_FILE.with_suffix('.json.tmp')
    with open(tmp, 'w') as f:
        json.dump(state, f, indent=2)
    tmp.replace(STATE_FILE)


def append_results(rows, header_cols):
    """Append rows to OUTPUT_CSV. Writes header only if file doesn't exist."""
    write_header = not OUTPUT_CSV.exists()
    out_df = pd.DataFrame(rows)
    # Ensure column order matches header_cols
    out_df = out_df.reindex(columns=header_cols)
    out_df.to_csv(OUTPUT_CSV, mode='a', header=write_header, index=False)


# ---------------- Per-chunk pipeline ----------------

def process_chunk(client, chunk_victims, victim_info_map, input_cols, executor):
    """Run Pass 1 + Pass 2 for one chunk of victims. Returns a list of result rows."""
    chunk_rows = []   # list of dicts, one per input candidate row

    # Map of (idx -> input row dict) for the entire chunk so we can build the
    # final output rows that include input + classification columns.
    idx_to_input = {}
    for victim_id, victim_df in chunk_victims:
        for idx, row in victim_df.iterrows():
            idx_to_input[idx] = {col: row[col] for col in input_cols}

    # ---- Pass 1: concurrent across all batches in this chunk ----
    pass1_futures = {}
    for victim_id, victim_df in chunk_victims:
        for start in range(0, len(victim_df), PASS1_BATCH_SIZE):
            batch_df = victim_df.iloc[start:start + PASS1_BATCH_SIZE]
            f = executor.submit(classify_pass1, client, batch_df)
            pass1_futures[f] = (victim_id, batch_df)

    pass1_passed = {}  # victim_id -> [indices that passed]
    for future in as_completed(pass1_futures):
        victim_id, batch_df = pass1_futures[future]
        cls, err = future.result()
        pass1_passed.setdefault(victim_id, [])
        if err:
            for idx in batch_df.index:
                chunk_rows.append({**idx_to_input[idx], 'llm_verified': None,
                                   'llm_confidence': 'error', 'llm_reason': err,
                                   'pass1_result': 'error', 'pass2_result': 'skipped'})
        else:
            for idx in batch_df.index:
                if idx in cls:
                    if cls[idx]["is_police_shooting"]:
                        pass1_passed[victim_id].append(idx)
                    else:
                        chunk_rows.append({**idx_to_input[idx], 'llm_verified': False,
                                           'llm_confidence': 'high',
                                           'llm_reason': 'Pass 1 rejection',
                                           'pass1_result': 'rejected', 'pass2_result': 'skipped'})
                else:
                    # Missing classification - let through to Pass 2 (same fallback as original)
                    pass1_passed[victim_id].append(idx)

    # ---- Pass 2: concurrent across batches of passed candidates ----
    pass2_futures = {}
    for victim_id, victim_df in chunk_victims:
        passed_indices = pass1_passed.get(victim_id, [])
        if not passed_indices:
            continue
        pass2_df = victim_df.loc[passed_indices]
        vinfo = victim_info_map[victim_id]
        for start in range(0, len(pass2_df), PASS2_BATCH_SIZE):
            batch_df = pass2_df.iloc[start:start + PASS2_BATCH_SIZE]
            f = executor.submit(classify_pass2, client, vinfo, batch_df)
            pass2_futures[f] = (victim_id, batch_df)

    for future in as_completed(pass2_futures):
        victim_id, batch_df = pass2_futures[future]
        cls, err = future.result()
        if err:
            for idx in batch_df.index:
                chunk_rows.append({**idx_to_input[idx], 'llm_verified': None,
                                   'llm_confidence': 'error', 'llm_reason': err,
                                   'pass1_result': 'passed', 'pass2_result': 'error'})
        else:
            for idx in batch_df.index:
                if idx in cls:
                    chunk_rows.append({**idx_to_input[idx],
                                       'llm_verified': cls[idx]['match'],
                                       'llm_confidence': cls[idx]['confidence'],
                                       'llm_reason': cls[idx]['reason'],
                                       'pass1_result': 'passed',
                                       'pass2_result': 'matched' if cls[idx]['match'] else 'rejected'})
                else:
                    chunk_rows.append({**idx_to_input[idx], 'llm_verified': None,
                                       'llm_confidence': 'missing',
                                       'llm_reason': 'Pass 2 did not return classification',
                                       'pass1_result': 'passed', 'pass2_result': 'missing'})
    return chunk_rows


# ---------------- main ----------------

def main():
    if not os.environ.get('OPENAI_API_KEY'):
        print("Error: OPENAI_API_KEY environment variable not set.")
        return

    print(f"[{datetime.now()}] Loading candidates from {INPUT_CSV}...")
    # 22GB CSV won't fit in a small VM's RAM if loaded all at once. Use chunked
    # reading. For TEST_LIMIT_VICTIMS: do a fast first pass over the victim_id
    # column only to pick which ids to keep, then a second pass to filter rows.
    # For the full run: stream all chunks and concat (caller is responsible for
    # having enough RAM).
    CHUNK_READ = 100_000

    if TEST_LIMIT_VICTIMS:
        print(f"  TRIAL MODE: scanning for first {TEST_LIMIT_VICTIMS} victim_ids...")
        seen = []
        seen_set = set()
        for chunk in pd.read_csv(INPUT_CSV, usecols=['victim_id'], chunksize=CHUNK_READ):
            for vid in chunk['victim_id']:
                if vid not in seen_set:
                    seen_set.add(vid)
                    seen.append(vid)
                    if len(seen) >= TEST_LIMIT_VICTIMS:
                        break
            if len(seen) >= TEST_LIMIT_VICTIMS:
                break
        keep_ids = set(seen)
        print(f"  TRIAL MODE: keeping {len(keep_ids)} victim_ids; loading rows for them...")
        parts = []
        for chunk in pd.read_csv(INPUT_CSV, chunksize=CHUNK_READ, low_memory=False):
            parts.append(chunk[chunk['victim_id'].isin(keep_ids)])
        df = pd.concat(parts, ignore_index=True)
        print(f"  TRIAL: {len(df):,} candidates loaded")
        print(f"  TRIAL output: {OUTPUT_CSV}")
        print(f"  TRIAL state:  {STATE_FILE}")
    else:
        # Full-run mode — same as before. Warning: needs RAM proportional to the
        # full CSV's expanded pandas size; not workable on small VMs.
        parts = []
        for chunk in pd.read_csv(INPUT_CSV, chunksize=CHUNK_READ, low_memory=False):
            parts.append(chunk)
        df = pd.concat(parts, ignore_index=True)

    df = df.reset_index(drop=True)
    input_cols = list(df.columns)
    output_cols = input_cols + OUTPUT_COLS
    print(f"  {len(df):,} candidates across {df['victim_id'].nunique():,} victims")

    state = load_state()
    completed_ids = set(state["completed_victim_ids"])
    if completed_ids:
        print(f"  resuming: {len(completed_ids):,} victim_ids already completed")
        df = df[~df['victim_id'].isin(completed_ids)]
        print(f"  remaining: {len(df):,} candidates across {df['victim_id'].nunique():,} victims")

    if df.empty:
        print("Nothing to do.")
        return

    # Pre-compute victim_info for Pass 2
    victims = list(df.groupby('victim_id'))
    victim_info_map = {}
    for vid, vdf in victims:
        first = vdf.iloc[0]
        victim_info_map[vid] = {
            'victim_name': first.get('victim_name'),
            'victim_date': first.get('victim_date'),
            'victim_city': first.get('victim_city'),
            'victim_state': first.get('victim_state'),
            'victim_age': first.get('victim_age'),
            'victim_gender': first.get('victim_gender'),
            'victim_race': first.get('victim_race'),
            'victim_armed': first.get('victim_armed'),
            'police_departments_involved': first.get('police_departments_involved'),
        }

    client = OpenAI()
    total_victims = len(victims)
    n_chunks = (total_victims + CHUNK_VICTIMS - 1) // CHUNK_VICTIMS
    print(f"\nProcessing {total_victims:,} victims in {n_chunks:,} chunks of "
          f"{CHUNK_VICTIMS} (concurrency={MAX_CONCURRENT_REQUESTS})")
    print(f"  Pass 1: {PASS1_MODEL}, Pass 2: {PASS2_MODEL}\n")

    start_time = datetime.now()
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_REQUESTS) as executor:
        for ci in range(n_chunks):
            chunk = victims[ci * CHUNK_VICTIMS:(ci + 1) * CHUNK_VICTIMS]
            chunk_t0 = datetime.now()
            n_cands = sum(len(vdf) for _, vdf in chunk)
            print(f"[{datetime.now()}] Chunk {ci+1}/{n_chunks}: "
                  f"{len(chunk)} victims, {n_cands:,} candidates")

            rows = process_chunk(client, chunk, victim_info_map, input_cols, executor)
            append_results(rows, output_cols)
            state["completed_victim_ids"].extend(vid for vid, _ in chunk)
            save_state(state)

            chunk_secs = (datetime.now() - chunk_t0).total_seconds()
            elapsed = (datetime.now() - start_time).total_seconds()
            done = ci + 1
            eta_secs = elapsed * (n_chunks - done) / done if done else 0
            n_matches = sum(1 for r in rows if r.get('llm_verified') is True)
            print(f"  → wrote {len(rows):,} rows, {n_matches} matches "
                  f"({chunk_secs:.0f}s; total elapsed {elapsed/60:.0f}m; ETA {eta_secs/60:.0f}m)")

    print(f"\n[{datetime.now()}] All chunks complete. Output: {OUTPUT_CSV}")
    print(f"State: {STATE_FILE} ({len(state['completed_victim_ids']):,} victim_ids)")


if __name__ == "__main__":
    main()
