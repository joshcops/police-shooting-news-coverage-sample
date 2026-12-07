"""
Stage 2. Assign each GVA incident to a Nielsen TV media market (DMA).

Imports the DMA resolver, reference-data setup, and all manual override tables
from dma_resolver.py (the resolver built for the earlier WaPo pipeline) and applies them to the GVA
extended CSV's schema:

    geocoding script.py reads      -> we map from
    city                              city
    state            (abbrev)         state.x
    police_departments_involved       (not present -> None)
    date                              date.y
    name                              name

Output preserves the input CSV's column order and adds:
    closest_markets, closest_markets_secondary
"""

import importlib.util
import os
import sys
from collections import Counter

import pandas as pd

import config

HERE = os.path.dirname(os.path.abspath(__file__))
INPUT_CSV = config.GVA_EXTENDED
OUTPUT_CSV = config.GVA_WITH_MARKETS


def import_geocoding_module():
    """Load dma_resolver.py as the 'geocoding' module."""
    path = os.path.join(HERE, 'dma_resolver.py')
    spec = importlib.util.spec_from_file_location('geocoding', path)
    mod = importlib.util.module_from_spec(spec)
    # Make the module discoverable so anything in it that does relative-ish imports works
    sys.modules['geocoding'] = mod
    spec.loader.exec_module(mod)
    return mod


def main():
    geo = import_geocoding_module()

    # Ensure reference data is present (geocoding script downloads on demand)
    geo.download_if_missing(geo.CITY_DB_URL, geo.CITY_DB_FILE, 'kelvins US Cities (~2MB)')
    geo.download_if_missing(geo.CITY_DB2_URL, geo.CITY_DB2_FILE, 'grammakov US Cities (~3MB)')
    geo.download_if_missing(geo.CITY_DB3_URL, geo.CITY_DB3_FILE, 'scpike ZIP-county (~1MB)')
    geo.download_if_missing(geo.TVDMA_URL, geo.TVDMA_FILE, 'Nielsen TV DMA by County (~150KB)')

    print('Loading reference data...')
    cities_primary = pd.read_csv(geo.CITY_DB_FILE)
    cities_secondary = pd.read_csv(geo.CITY_DB2_FILE, sep='|')
    cities_tertiary = pd.read_csv(geo.CITY_DB3_FILE)
    tvdma_df = pd.read_csv(geo.TVDMA_FILE)

    print(f'Loading input data from: {INPUT_CSV}')
    df = pd.read_csv(INPUT_CSV, low_memory=False)
    print(f'  {len(df):,} rows')

    resolver = geo.DMAResolver(
        [
            (cities_primary, 'CITY', 'STATE_CODE', 'COUNTY'),
            (cities_secondary, 'City', 'State short', 'County'),
            (cities_tertiary, 'city', 'state_abbr', 'county'),
        ],
        tvdma_df,
        geo.DMA_LIST,
    )

    print(f'\nProcessing {len(df):,} rows...\n')
    markets, errors, secondaries = [], [], []
    source_counts = {'incident_override': 0, 'split_county': 0, 'city_override': 0,
                     'county': 0, 'city_fallback': 0, 'none': 0}

    for idx, row in df.iterrows():
        city_raw = row.get('city')
        state_ab = row.get('state.x')
        state = str(state_ab).strip().upper() if pd.notna(state_ab) else ''
        date_raw = row.get('date.y')
        name_raw = row.get('name')
        county_raw = row.get('county_name')

        dma, err, used = None, None, None

        # 1. Per-incident override (highest priority — handcrafted edge cases)
        ov_key = (str(date_raw).strip(), str(name_raw).strip())
        if ov_key in geo.INCIDENT_DMA_OVERRIDES:
            dma, used = geo.INCIDENT_DMA_OVERRIDES[ov_key], 'incident_override'

        # 2. Split-county override (city in a county whose simple county->DMA map is wrong)
        c_token = geo._token(str(city_raw).strip()) if pd.notna(city_raw) else ''
        if dma is None and c_token and state:
            split = geo.SPLIT_COUNTY_CITY_OVERRIDES.get((state, c_token))
            if split:
                dma, used = split[0], 'split_county'

        # 3. CITY_OVERRIDES (manual corrections to known alex-patton county->DMA errors,
        # e.g., Wilhoit AZ should be PHOENIX even though Yavapai->TUCSON in alex-patton).
        if dma is None and c_token and state:
            ov = geo.CITY_OVERRIDES.get((state, c_token))
            if ov:
                dma, used = ov, 'city_override'

        # 4. County-based lookup (DEFAULT — lat/lon-derived county FIPS is most precise)
        if dma is None and pd.notna(county_raw) and state:
            county_norm = geo.normalize_county(str(county_raw))
            if county_norm:
                dma2, _ = resolver._county_to_user_dma(state, county_norm, source='gva-county')
                if dma2:
                    dma, used = dma2, 'county'

        # 5. Full city-based resolver as last resort (handles NYC boroughs, city DBs, etc.)
        if dma is None:
            dma, err = resolver.lookup(city_raw, state_ab,
                                       pd_string=None, date_raw=date_raw, name_raw=name_raw)
            if dma:
                used = 'city_fallback'

        if dma is None:
            used = 'none'
        source_counts[used] = source_counts.get(used, 0) + 1

        markets.append(dma)
        errors.append(err)
        secondaries.append(resolver.secondary_dma(city_raw, state_ab))
        if (idx + 1) % 2000 == 0:
            print(f'  processed {idx + 1:,}/{len(df):,}')

    print(f'\nLookup source counts:')
    for k, v in source_counts.items():
        print(f'  {k:>18}: {v:>6,}')

    df['closest_markets'] = markets
    df['closest_markets_secondary'] = secondaries

    matched = sum(1 for m in markets if m)
    print(f'\nMatched {matched:,}/{len(df):,} rows ({100*matched/len(df):.1f}%).')

    fail_kinds = Counter(e.split('::')[0] for e in errors if e)
    if fail_kinds:
        print('\nFailure breakdown:')
        for kind, n in fail_kinds.most_common():
            print(f'  {kind}: {n}')

    unresolved = Counter(
        (row['city'], row['state.x'])
        for (_, row), e in zip(df.iterrows(), errors)
        if e and (e.startswith('city_not_found') or e.startswith('county_not_in_dma_db'))
    )
    if unresolved:
        print('\nTop 20 unresolved (city, state.x):')
        for (c, s), n in unresolved.most_common(20):
            print(f'  {n:5d} × {c}, {s}')

    df.to_csv(OUTPUT_CSV, index=False)
    print(f'\nSaved augmented data to {OUTPUT_CSV}')


if __name__ == '__main__':
    main()
