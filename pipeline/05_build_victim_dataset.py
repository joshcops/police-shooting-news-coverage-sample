"""
Stage 5. Build the victim-level analysis dataset (data/final/gva_victim_coverage.csv)
and the story-level match file (data/final/story_matches.csv.gz).

One row per GVA victim in the search universe (incident on/after 2021-01-01 with a
media market). Steps:
  1. Victim roster + coverage counts from the classified candidates: segments aired in
     config.ANALYSIS_WINDOW (days -2..+12 from the incident) by a station in the victim's
     market, duplicate corpus segments counted once
  2. County demographics (Census cc-est2023, 2023 Gazetteer land area)
  3. County -> Nielsen TV DMA crosswalk, and DMA-level demographics
  4. Fatal / named / imputation helper columns
  5. Washington Post Fatal Force merge (name + state + date)
  6. Partisan lean (county and DMA, 2016+2020 presidential vote)
  7. Same-market incident load and rolling competition counts
  8. Suicide flag from GVA incident characteristics

Consolidated from the interactive steps that produced the paper's dataset; the
logic and constants are unchanged.

Usage:
  python pipeline/05_build_victim_dataset.py
  python pipeline/05_build_victim_dataset.py --classified a.csv b.csv --out x.csv   # custom inputs
  # the original (pre-freeze) files: --keep-duplicates --window -3 13 --keep-out-of-market
"""
import argparse
import re
import unicodedata

import duckdb
import numpy as np
import pandas as pd

import config

START_DATE = '2021-01-01'
RACE = ['hispanic', 'nh_white', 'nh_black', 'nh_asian', 'nh_native', 'nh_tom', 'nh_other']
RACECOLS = [f'n_{k}' for k in RACE]

HART = 'Hartford & New Haven, CT DMA'
NY = 'New York, NY - CT - NJ - PA DMA'
# Connecticut's 2022 planning regions -> DMA, and Alaska boroughs the Patton
# crosswalk lacks (anchored to the DMA of their main city).
CT_REGION_DMA = {'09110': HART, '09120': NY, '09130': HART, '09140': HART, '09150': HART,
                 '09160': HART, '09170': HART, '09180': HART, '09190': NY}
AK_BOROUGH_DMA = {'02020': 'Anchorage, AK DMA', '02170': 'Anchorage, AK DMA',
                  '02122': 'Anchorage, AK DMA', '02090': 'Fairbanks, AK DMA',
                  '02110': 'Juneau, AK DMA'}
# Old CT counties (in GVA incidents) -> the 2022 planning region holding most of their population.
OLD_CT_TO_REGION = {'09001': '09120', '09003': '09110', '09005': '09160', '09007': '09130',
                    '09009': '09170', '09011': '09180', '09013': '09110', '09015': '09150'}
# ...and back, for joining to election returns, which still use the old counties.
REGION_TO_OLD_CT = {'09110': '09003', '09120': '09001', '09130': '09007', '09140': '09009',
                    '09150': '09015', '09160': '09005', '09170': '09009', '09180': '09011',
                    '09190': '09001'}

STATE_ABBR = {'Alabama': 'AL', 'Alaska': 'AK', 'Arizona': 'AZ', 'Arkansas': 'AR', 'California': 'CA',
    'Colorado': 'CO', 'Connecticut': 'CT', 'Delaware': 'DE', 'District of Columbia': 'DC',
    'Florida': 'FL', 'Georgia': 'GA', 'Hawaii': 'HI', 'Idaho': 'ID', 'Illinois': 'IL',
    'Indiana': 'IN', 'Iowa': 'IA', 'Kansas': 'KS', 'Kentucky': 'KY', 'Louisiana': 'LA',
    'Maine': 'ME', 'Maryland': 'MD', 'Massachusetts': 'MA', 'Michigan': 'MI', 'Minnesota': 'MN',
    'Mississippi': 'MS', 'Missouri': 'MO', 'Montana': 'MT', 'Nebraska': 'NE', 'Nevada': 'NV',
    'New Hampshire': 'NH', 'New Jersey': 'NJ', 'New Mexico': 'NM', 'New York': 'NY',
    'North Carolina': 'NC', 'North Dakota': 'ND', 'Ohio': 'OH', 'Oklahoma': 'OK', 'Oregon': 'OR',
    'Pennsylvania': 'PA', 'Rhode Island': 'RI', 'South Carolina': 'SC', 'South Dakota': 'SD',
    'Tennessee': 'TN', 'Texas': 'TX', 'Utah': 'UT', 'Vermont': 'VT', 'Virginia': 'VA',
    'Washington': 'WA', 'West Virginia': 'WV', 'Wisconsin': 'WI', 'Wyoming': 'WY'}


# ---------- 1. roster ----------

def load_segments(classified_paths, keep_duplicates=False, window=None, station_markets=None):
    """Classified candidates as one row per distinct segment per victim, in a DuckDB table.

    The corpus holds some newscast segments twice (same station, airtime, program and
    full text). By default each counts once, as matched if either copy was matched.
    `window` = (first_day, last_day) keeps only segments aired that many days from the
    incident date. `station_markets` (station, market) drops candidates from a station in
    another market than the victim's. A segment found in more than one input file is an
    error: it would be counted twice. A later file may add new candidates for a victim.
    """
    paths = ', '.join(f"'{p}'" for p in classified_paths)
    con = duckdb.connect()
    con.execute(f"""
        CREATE TABLE raw AS
        SELECT victim_id, victim_date, search_market, transcript_datetime, transcript_market,
               transcript_source, transcript_headline, md5(coalesce(transcript_text, '')) AS text_md5,
               mentions_victim_city, mentions_victim_last_name, llm_confidence, llm_reason,
               pass2_result = 'matched' AS matched,
               CASE WHEN pass2_result = 'matched' THEN snipped_transcript END AS snippet, filename,
               date_diff('day', CAST(victim_date AS DATE),
                         CAST(substr(transcript_datetime, 1, 10) AS DATE)) AS day
        FROM read_csv_auto([{paths}], all_varchar=true, max_line_size=20000000,
                           union_by_name=true, filename=true)""")
    shared = con.sql("""
        SELECT victim_id FROM raw
        GROUP BY victim_id, transcript_source, transcript_datetime, transcript_headline, text_md5
        HAVING count(DISTINCT filename) > 1""").df()
    if len(shared):
        raise SystemExit(f"{len(shared)} segments appear in more than one --classified file, "
                         f"e.g. for {shared.victim_id.drop_duplicates().head(3).tolist()}")
    if window:
        con.execute(f"DELETE FROM raw WHERE day NOT BETWEEN {int(window[0])} AND {int(window[1])}")
    if station_markets is not None:
        # the main run matched segment labels, which put one Omaha station's segments in HOUSTON
        con.register('sm', station_markets)
        con.register('xw', pd.read_csv(config.MARKET_CROSSWALK))
        con.execute("""
            CREATE TABLE out_of_market AS
            SELECT r.search_market, r.transcript_source, count(*) AS n
            FROM raw r LEFT JOIN xw ON r.search_market = xw.gva_market
                       LEFT JOIN sm ON r.transcript_source = sm.station
            WHERE sm.market IS DISTINCT FROM upper(coalesce(xw.corpus_market, r.search_market))
            GROUP BY ALL""")
        for r in con.sql("SELECT * FROM out_of_market ORDER BY n DESC").fetchall():
            print(f"dropped {r[2]:,} candidates from {r[1]} (another market) for {r[0]} victims")
        con.execute("""
            DELETE FROM raw USING out_of_market o
            WHERE raw.search_market = o.search_market AND raw.transcript_source = o.transcript_source""")
    n_raw, n_raw_matched = con.sql("SELECT count(*), count(*) FILTER (WHERE matched) FROM raw").fetchone()
    if keep_duplicates:
        con.execute("ALTER TABLE raw RENAME TO seg")
    else:
        # one row per (victim, station, airtime, program, text); a matched copy wins (ties by reason)
        con.execute("""
            CREATE TABLE seg AS
            SELECT victim_id, transcript_source, transcript_datetime, transcript_headline, text_md5,
                   bool_or(matched) AS matched,
                   first(victim_date ORDER BY matched DESC, llm_reason, llm_confidence) AS victim_date,
                   first(search_market ORDER BY matched DESC, llm_reason, llm_confidence) AS search_market,
                   first(transcript_market ORDER BY matched DESC, llm_reason, llm_confidence) AS transcript_market,
                   first(mentions_victim_city ORDER BY matched DESC, llm_reason, llm_confidence) AS mentions_victim_city,
                   first(mentions_victim_last_name ORDER BY matched DESC, llm_reason, llm_confidence) AS mentions_victim_last_name,
                   first(llm_confidence ORDER BY matched DESC, llm_reason, llm_confidence) AS llm_confidence,
                   first(llm_reason ORDER BY matched DESC, llm_reason, llm_confidence) AS llm_reason,
                   first(snippet ORDER BY matched DESC, llm_reason, llm_confidence) AS snippet
            FROM raw
            GROUP BY victim_id, transcript_source, transcript_datetime, transcript_headline, text_md5""")
    n_seg, n_matched = con.sql("SELECT count(*), count(*) FILTER (WHERE matched) FROM seg").fetchone()
    print(f"candidates: {n_raw:,} rows -> {n_seg:,} segments | matches: {n_raw_matched:,} -> {n_matched:,}"
          + (f" | window {window[0]}..{window[1]} days" if window else ""))
    return con


def build_roster(gva, con):
    """Rebuild the matcher's victim universe with the exact victim_id it used."""
    v = gva.rename(columns={'date.y': 'date', 'state.x': 'state'})
    v['date'] = pd.to_datetime(v['date'])
    run = v[(v['date'] >= START_DATE) & v['closest_markets'].notna()].reset_index(drop=True)
    run['victim_id'] = [f"{i}_{r['name'] if pd.notna(r.get('name')) else 'gva_' + str(r['gva_id'])}"
                        for i, r in run.iterrows()]
    ros = pd.DataFrame({
        'victim_id': run.victim_id, 'incident_id': run.incident_id, 'gva_id': run.gva_id,
        'victim_name': run['name'], 'victim_date': run['date'].dt.date, 'victim_age': run.age,
        'victim_gender': run.gender, 'victim_city': run.city, 'victim_county': run.county_name,
        'victim_state': run.state, 'search_market': run.closest_markets,
    })
    counts = con.sql("""
        SELECT victim_id, count(*) AS n_candidates, count(*) FILTER (WHERE matched) AS n_transcripts
        FROM seg GROUP BY victim_id""").df()
    ros = ros.merge(counts, on='victim_id', how='left')
    ros[['n_candidates', 'n_transcripts']] = ros[['n_candidates', 'n_transcripts']].fillna(0).astype(int)
    ros['tier'] = np.where(ros.n_transcripts > 0, 'A_matched',
                           np.where(ros.n_candidates > 0, 'B_no_match', 'C_no_candidate'))
    return ros


# ---------- 2-3. demographics and DMA crosswalk ----------

def county_base():
    cc = pd.read_csv(config.CC_EST2023, encoding='latin-1', dtype={'STATE': str, 'COUNTY': str})
    cc = cc[(cc.YEAR == 5) & (cc.AGEGRP == 0)].copy()      # YEAR 5 = 7/1/2023, AGEGRP 0 = all ages
    cc['fips'] = cc.STATE.str.zfill(2) + cc.COUNTY.str.zfill(3)
    rc = lambda p: cc[p + '_MALE'] + cc[p + '_FEMALE']
    cb = pd.DataFrame({'fips': cc.fips, 'pop': cc.TOT_POP.astype(float), 'n_hispanic': rc('H'),
                       'n_nh_white': rc('NHWA'), 'n_nh_black': rc('NHBA'), 'n_nh_asian': rc('NHAA'),
                       'n_nh_native': rc('NHIA') + rc('NHNA'), 'n_nh_tom': rc('NHTOM')})
    cb['n_nh_other'] = cb['pop'] - cb[RACECOLS[:-1]].sum(axis=1)
    g = pd.read_csv(config.GAZ_2023, sep='\t', dtype={'GEOID': str})
    g.columns = [c.strip() for c in g.columns]
    g['fips'] = g.GEOID.str.zfill(5)
    cb = cb.merge(g[['fips', 'ALAND_SQMI']], on='fips', how='left')
    cb['loc_density'] = cb['pop'] / cb.ALAND_SQMI
    return cb


def _norm_county(n):
    n = unicodedata.normalize('NFKD', str(n)).encode('ascii', 'ignore').decode()
    n = n.upper().strip()
    n = re.sub(r'\s+\d+$', '', n)
    n = re.sub(r'\bBOR\.?\b|\bC\.?A\.?\b', '', n)
    for s in [' COUNTY', ' PARISH', ' BOROUGH', ' CENSUS AREA', ' MUNICIPALITY', ' CITY AND BOROUGH']:
        if n.endswith(s):
            n = n[:-len(s)]
    return n.replace("'", '').replace('.', '').replace(' CITY', '').replace(' ', '').strip()


def county_to_tvdma():
    """Patton county->TVDMA table keyed to 2020 county FIPS (saved for the map figures)."""
    gz = pd.read_csv(config.GAZ_2020, sep='\t', dtype={'GEOID': str})
    gz.columns = [c.strip() for c in gz.columns]
    gz['fips'] = gz.GEOID.str.zfill(5)
    gz['key'] = gz.USPS + '|' + gz.NAME.map(_norm_county)
    tv = pd.read_csv(config.TVDMA_FILE)
    tv = tv[tv.STATE_AB != 'STATE_AB'].copy()                   # drop embedded header rows
    tv['key'] = tv.STATE_AB.str.strip() + '|' + tv.COUNTY.map(_norm_county)
    tv = tv.merge(gz[['key', 'fips']].drop_duplicates('key'), on='key', how='left')
    patch = {'FL|DADE': '12086', 'LA|STJOHNTHEBAP': '22095', 'MN|LAKEOFWOODS': '27077', 'SD|SHANNON': '46102'}
    tv['fips'] = tv.fips.fillna(tv.key.map(patch))
    tv = tv.dropna(subset=['fips'])
    tv.to_parquet(config.TV_FIPS)
    return tv


def bridged_tvdma(tv):
    tv = tv[['fips', 'TVDMA']].drop_duplicates('fips')
    bridge = {**CT_REGION_DMA, **AK_BOROUGH_DMA}
    add = pd.DataFrame({'fips': list(bridge), 'TVDMA': list(bridge.values())})
    return pd.concat([tv[~tv.fips.isin(list(bridge))], add]).drop_duplicates('fips')


def market_to_tvdma(markets, tv, tvb, gva):
    """Corpus-style market label -> Patton TVDMA name. Data-driven (modal TVDMA of
    each market's incident counties), falling back to shared-token matching."""
    stop = {'DMA', 'AND', 'OF', 'THE', 'FT', 'ST', 'NEW'}
    toks = lambda s: set(re.findall(r'[A-Z]+', s.upper()))
    tvdmas = set(tv.TVDMA.unique()) | {HART}
    score = lambda mk, t: len((toks(mk) - stop) & (toks(t.split(' DMA')[0]) - stop))
    token = {}
    for mk in markets:
        best = max(tvdmas, key=lambda t: (score(mk, t), -len(t)))
        if score(mk, best) >= 1:
            token[mk] = best

    mg = gva[['county_fips', 'closest_markets']].dropna().copy()
    mg['fips'] = mg.county_fips.astype(int).astype(str).str.zfill(5).map(lambda x: OLD_CT_TO_REGION.get(x, x))
    mg['tv'] = mg.fips.map(tvb.set_index('fips').TVDMA)
    modal = mg.dropna(subset=['tv']).groupby('closest_markets').tv.agg(lambda s: s.value_counts().index[0])
    out = {m: (modal.get(m) if pd.notna(modal.get(m)) else token.get(m)) for m in markets}
    out['JUNEAU'] = out.get('JUNEAU') or 'Juneau, AK DMA'
    return {k: v for k, v in out.items() if v}


def add_geography(ros, gva):
    cb = county_base()
    tv = county_to_tvdma()
    tvb = bridged_tvdma(tv)

    d = cb.merge(tvb, on='fips', how='inner')
    dma = d.groupby('TVDMA').agg(dma_pop=('pop', 'sum'), dma_land=('ALAND_SQMI', 'sum'),
                                 **{f'd_{c}': (c, 'sum') for c in RACECOLS}).reset_index()
    dma['dma_density'] = dma.dma_pop / dma.dma_land
    for c in RACECOLS:
        dma[f'dma_pct_{c[2:]}'] = dma[f'd_{c}'] / dma.dma_pop
    dma = dma.drop(columns=[f'd_{c}' for c in RACECOLS])

    m2t = market_to_tvdma(sorted(ros.search_market.dropna().unique()), tv, tvb, gva)

    mg = gva[['incident_id', 'county_fips']].dropna(subset=['county_fips']).drop_duplicates('incident_id')
    mg['fips'] = mg.county_fips.astype(int).astype(str).str.zfill(5)
    v = ros.merge(mg[['incident_id', 'fips']], on='incident_id', how='left')
    v['fips_loc'] = v['fips'].astype('object').map(lambda x: OLD_CT_TO_REGION.get(x, x))
    v.loc[v.victim_id == '7591_Benjamin Prowell', 'fips_loc'] = '05119'   # Maumelle AR -> Pulaski

    loc = cb.rename(columns={'pop': 'loc_pop'})[['fips', 'loc_pop', 'loc_density'] + RACECOLS].copy()
    for c in RACECOLS:
        loc[f'loc_pct_{c[2:]}'] = loc[c] / loc['loc_pop']
    loc = loc.drop(columns=RACECOLS).rename(columns={'fips': 'fips_loc'})
    v = v.merge(loc, on='fips_loc', how='left')
    v['TVDMA'] = v.search_market.map(m2t)
    v = v.merge(dma, on='TVDMA', how='left')
    v['loc_share_of_dma_pop'] = v.loc_pop / v.dma_pop
    v['ak_dma_approx'] = v.TVDMA.str.endswith('AK DMA').fillna(False)

    cols = (['victim_id', 'incident_id', 'gva_id', 'victim_name', 'victim_date', 'victim_age',
             'victim_gender', 'victim_city', 'victim_county', 'victim_state', 'search_market', 'fips',
             'fips_loc', 'TVDMA', 'n_candidates', 'n_transcripts', 'tier', 'loc_pop', 'loc_density']
            + [f'loc_pct_{k}' for k in RACE] + ['dma_pop', 'dma_density']
            + [f'dma_pct_{k}' for k in RACE] + ['loc_share_of_dma_pop', 'ak_dma_approx'])
    out = v[cols].rename(columns={'n_transcripts': 'coverage', 'fips': 'county_fips', 'TVDMA': 'dma_name'})
    return out, m2t, tv


# ---------- 4. victim covariates ----------

def add_victim_flags(o, gva):
    fat = gva.groupby('gva_id').agg(fatal=('status', lambda s: int((s == 'Killed').any())))
    o = o.merge(fat, on='gva_id', how='left')
    o['named'] = (~o.victim_name.astype(str).str.strip().isin(['', 'nan', 'None'])).astype(int)
    o['any'] = (o.coverage > 0).astype(int)
    o['female'] = (o.victim_gender == 'female').astype(int)
    o['gender_missing'] = o.victim_gender.isna().astype(int)
    o['age_missing'] = o.victim_age.isna().astype(int)
    o['age_i'] = o.victim_age.fillna(o.victim_age.median())
    return o


# ---------- 5. Washington Post merge ----------

WAPO_COLS = ['race', 'armed', 'flee', 'body_camera', 'signs_of_mental_illness']


def wapo_match(o):
    """Pass A: exact normalized full name + state, nearest date within 10 days.
    Pass B (victims left over): first + last name token + state, within 3 days."""
    w = pd.read_csv(config.WAPO_CSV)
    w['dtw'] = pd.to_datetime(w.date, errors='coerce')
    w['stab'] = w.state.map(lambda x: x if x in STATE_ABBR.values() else STATE_ABBR.get(x, x))
    o = o.copy()
    o['dt'] = pd.to_datetime(o.victim_date, errors='coerce')
    named = o[o.named == 1]

    nm = lambda s: re.sub(r'\s+', ' ', re.sub(r'[^a-z ]', '', str(s).lower().strip()))
    w['kname'] = w.name.map(nm)
    w2 = w[['kname', 'stab', 'dtw'] + WAPO_COLS]
    w2 = w2[w2.kname.notna() & (w2.kname != '')]
    a = named.assign(kname=named.victim_name.map(nm))[['victim_id', 'victim_state', 'kname', 'dt']].merge(
        w2, left_on=['kname', 'victim_state'], right_on=['kname', 'stab'], how='inner')
    a['dd'] = (a.dt - a.dtw).abs().dt.days
    a = a.sort_values('dd').groupby('victim_id', as_index=False).first()
    a = a[a.dd <= 10][['victim_id'] + WAPO_COLS + ['dd']]

    suf = {'jr', 'sr', 'ii', 'iii', 'iv', 'v'}
    toks = lambda s: [t for t in re.sub(r'[^a-z ]', '', str(s).lower()).split() if t and t not in suf]
    fl = lambda s: (lambda t: (t[0], t[-1]) if len(t) >= 2 else (t[0], t[0]) if t else ('', ''))(toks(s))
    w['fl'] = w.name.map(fl)
    rem = named[~named.victim_id.isin(set(a.victim_id))].copy()
    rem['fl'] = rem.victim_name.map(fl)
    b = rem[['victim_id', 'victim_state', 'fl', 'dt']].merge(
        w[['fl', 'stab', 'dtw'] + WAPO_COLS], left_on=['fl', 'victim_state'], right_on=['fl', 'stab'], how='inner')
    b['dd'] = (b.dt - b.dtw).abs().dt.days
    b = b[b.dd <= 3].sort_values('dd').groupby('victim_id', as_index=False).first()

    m = pd.concat([a.assign(pass_='A'), b[['victim_id'] + WAPO_COLS + ['dd']].assign(pass_='B')],
                  ignore_index=True).drop_duplicates('victim_id')
    return m


def add_wapo(o):
    wm = wapo_match(o)[['victim_id'] + WAPO_COLS]
    out = o.merge(wm, on='victim_id', how='left').rename(columns={
        'signs_of_mental_illness': 'wapo_mental_illness', 'body_camera': 'wapo_body_camera',
        'race': 'wapo_race', 'armed': 'wapo_armed', 'flee': 'wapo_flee'})
    out['wapo_matched'] = out.wapo_race.notna().astype(int)
    return out


# ---------- 6. partisan lean ----------

def add_pvi(o, tv, m2t):
    def load(f, fips, dem, gop):
        d = pd.read_csv(f)
        d['fips'] = d[fips].astype(str).str.replace('.0', '', regex=False).str.zfill(5)
        return d.groupby('fips').agg(dem=(dem, 'sum'), gop=(gop, 'sum')).reset_index()
    e16 = load(config.PRES_2016, 'combined_fips', 'votes_dem', 'votes_gop')
    e20 = load(config.PRES_2020, 'county_fips', 'votes_dem', 'votes_gop')
    nat16 = e16.dem.sum() / (e16.dem.sum() + e16.gop.sum())
    nat20 = e20.dem.sum() / (e20.dem.sum() + e20.gop.sum())
    for e in (e16, e20):
        e['dsh'] = e.dem / (e.dem + e.gop)
    e16['lean'] = e16.dsh - nat16
    e20['lean'] = e20.dsh - nat20
    cty = e16[['fips', 'lean']].merge(e20[['fips', 'lean']], on='fips', suffixes=('16', '20'), how='inner')
    cty['loc_pvi'] = 100 * (cty.lean16 + cty.lean20) / 2          # points; + = Democratic

    tvd = tv[['fips', 'TVDMA']].drop_duplicates('fips')
    def dma_year(e):
        g = e.merge(tvd, on='fips', how='inner').groupby('TVDMA').agg(dem=('dem', 'sum'), gop=('gop', 'sum'))
        return g.dem / (g.dem + g.gop)
    dma = pd.DataFrame({'dma_pvi': 100 * ((dma_year(e16) - nat16) + (dma_year(e20) - nat20)) / 2}).reset_index()

    p = o[['victim_id', 'fips_loc', 'search_market']].copy()
    p['fips_loc'] = p.fips_loc.astype(str).str.replace(r'\.0$', '', regex=True).str.zfill(5)
    p['fips_elec'] = p.fips_loc.map(lambda x: REGION_TO_OLD_CT.get(x, x)).astype(str)
    p = p.merge(cty[['fips', 'loc_pvi']].rename(columns={'fips': 'fips_elec'}), on='fips_elec', how='left')
    p['TVDMA'] = p.search_market.map(m2t)
    p = p.merge(dma, on='TVDMA', how='left')
    return o.merge(p[['victim_id', 'loc_pvi', 'dma_pvi']], on='victim_id', how='left')


# ---------- 7. market incident load ----------

def add_competition(o, gva):
    inc = pd.DataFrame({'incident_id': gva.incident_id, 'date': pd.to_datetime(gva['date.y'], errors='coerce'),
                        'market': gva.closest_markets})
    inc = inc.dropna(subset=['date', 'market'])
    inc = inc[inc.market != ''].drop_duplicates('incident_id')

    vmax = pd.to_datetime(o.victim_date).max()
    sw = inc[(inc.date >= START_DATE) & (inc.date <= vmax)]
    sat = sw.groupby('market').size().rename('mkt_incidents').reset_index()
    # dplyr::ntile(x, 4): rank with ties broken by order, then equal-size bins
    r = sat.mkt_incidents.rank(method='first').astype(int) - 1
    sat['mkt_inc_q'] = (r * 4 // len(sat)) + 1

    # other same-market incidents dated d-7..d-1 and d-30..d-1 (all years of GVA)
    parts = []
    for _, g in inc.groupby('market'):
        s = np.sort(g.date.values)
        cnt = lambda days: np.searchsorted(s, (g.date - pd.Timedelta(days=days)).values, side='right')
        parts.append(pd.DataFrame({'incident_id': g.incident_id,
                                   'comp_7': cnt(1) - cnt(8), 'comp_30': cnt(1) - cnt(31)}))
    comp = pd.concat(parts).merge(inc[['incident_id', 'market']], on='incident_id').merge(sat, on='market', how='left')
    comp = comp[['incident_id', 'mkt_incidents', 'mkt_inc_q', 'comp_7', 'comp_30']].drop_duplicates('incident_id')
    return o.merge(comp, on='incident_id', how='left')


# ---------- 8. suicide flag ----------

def add_suicide(o, gva):
    ic = gva.incident_characteristics.fillna('').astype(str)
    # precise tags only (not the generic "Shot - Dead (murder, accidental, or suicide)")
    flag = ic.str.contains(r'Suicide\^', regex=True) | ic.str.contains('perpetrator suicide', case=False)
    sui = flag.groupby(gva.gva_id).max().rename('suicide')
    o = o.merge(sui, on='gva_id', how='left')
    o['suicide'] = o.suicide.fillna(False).astype(int)
    return o


def write_story_matches(con, ros, out):
    # search_market from the roster: the GVA-side label, also for victims searched under a
    # crosswalked corpus label
    con.register('roster', ros[['victim_id', 'search_market']])
    con.execute(f"""
        COPY (SELECT s.victim_id, s.victim_date, r.search_market, s.transcript_datetime, s.transcript_market,
                     s.transcript_source, s.transcript_headline, s.mentions_victim_city,
                     s.mentions_victim_last_name, s.llm_confidence AS pass2_confidence,
                     s.llm_reason AS pass2_evidence, s.snippet
              FROM seg s JOIN roster r USING (victim_id)
              WHERE s.matched
              ORDER BY s.victim_id, s.transcript_datetime, s.transcript_source, s.transcript_headline,
                       s.text_md5)
        TO '{out}' (HEADER, COMPRESSION gzip)""")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--classified', nargs='+', default=[str(config.CLASSIFIED_CSV)])
    ap.add_argument('--out', default=str(config.VICTIM_DATASET))
    ap.add_argument('--stories-out', default=str(config.STORY_MATCHES))
    ap.add_argument('--skip-stories', action='store_true')
    ap.add_argument('--keep-duplicates', action='store_true',
                    help='count duplicate corpus segments separately (as the original run did)')
    ap.add_argument('--window', nargs=2, type=int, metavar=('FIRST_DAY', 'LAST_DAY'),
                    default=config.ANALYSIS_WINDOW,
                    help='keep only segments aired FIRST_DAY..LAST_DAY days from the incident '
                         f'(default {config.ANALYSIS_WINDOW[0]} {config.ANALYSIS_WINDOW[1]})')
    ap.add_argument('--keep-out-of-market', action='store_true',
                    help="keep candidates from stations in another market (as the original run did); "
                         f"otherwise reads {config.STATION_MARKETS.name}, written by stage 3")
    args = ap.parse_args()

    gva = pd.read_csv(config.GVA_WITH_MARKETS, low_memory=False)
    sm = None if args.keep_out_of_market else pd.read_csv(config.STATION_MARKETS)[['station', 'market']].dropna()
    con = load_segments(args.classified, args.keep_duplicates, args.window, sm)
    ros = build_roster(gva, con)
    print(f"victims: {len(ros):,} | with >=1 match: {(ros.n_transcripts > 0).sum():,}")
    o, m2t, tv = add_geography(ros, gva)
    o = add_victim_flags(o, gva)
    o = add_wapo(o)
    print(f"WaPo matched: {o.wapo_matched.sum():,}")
    o = add_pvi(o, tv, m2t)
    o = add_competition(o, gva)
    o = add_suicide(o, gva)
    o.to_csv(args.out, index=False)
    print(f"wrote {args.out}: {o.shape}")
    if not args.skip_stories:
        write_story_matches(con, ros, args.stories_out)
        print(f"wrote {args.stories_out}")


if __name__ == '__main__':
    main()
