"""
Stage 1. Extend the 2014-2021 GVA merge CSV with 2022-01-01 through 2025-01-22 rows from
the raw GVA xlsx.

Strategy:
  1. Read merge CSV (2014-2021, 13,060 rows) - kept untouched
  2. Read xlsx, filter to date >= 2022-01-01 and type=perpetrator
  3. Dedup to one row per Incident ID (worst-status wins)
  4. Map columns to merge-CSV schema
  5. Reverse-geocode lat/lon -> county FIPS via Census TIGER/Line shapefile
  6. Concat and write data/interim/gva_incidents_2014-2025.csv
"""

import os

import pandas as pd
import geopandas as gpd

import config

MERGE_CSV = config.GVA_MERGE_2014_2021
XLSX = config.GVA_XLSX
COUNTY_SHP = config.COUNTY_SHP_2024
OUT = config.GVA_EXTENDED

START_DATE = '2022-01-01'

STATUS_SEVERITY = {
    'Killed': 7,
    'Killed,Arrested': 6,
    'Injured,Arrested': 5,
    'Injured': 4,
    'Arrested': 3,
    'Unharmed,Arrested': 2,
    'Unharmed': 1,
}


def collapse_status(s):
    """Collapse compound GVA statuses to {Killed, Injured} when applicable."""
    if s in ('Killed', 'Killed,Arrested'):
        return 'Killed'
    if s in ('Injured', 'Injured,Arrested'):
        return 'Injured'
    return s

STATE_ABBREV = {
    'Alabama':'AL','Alaska':'AK','Arizona':'AZ','Arkansas':'AR','California':'CA',
    'Colorado':'CO','Connecticut':'CT','Delaware':'DE','District of Columbia':'DC',
    'Florida':'FL','Georgia':'GA','Hawaii':'HI','Idaho':'ID','Illinois':'IL',
    'Indiana':'IN','Iowa':'IA','Kansas':'KS','Kentucky':'KY','Louisiana':'LA',
    'Maine':'ME','Maryland':'MD','Massachusetts':'MA','Michigan':'MI','Minnesota':'MN',
    'Mississippi':'MS','Missouri':'MO','Montana':'MT','Nebraska':'NE','Nevada':'NV',
    'New Hampshire':'NH','New Jersey':'NJ','New Mexico':'NM','New York':'NY',
    'North Carolina':'NC','North Dakota':'ND','Ohio':'OH','Oklahoma':'OK','Oregon':'OR',
    'Pennsylvania':'PA','Rhode Island':'RI','South Carolina':'SC','South Dakota':'SD',
    'Tennessee':'TN','Texas':'TX','Utah':'UT','Vermont':'VT','Virginia':'VA',
    'Washington':'WA','West Virginia':'WV','Wisconsin':'WI','Wyoming':'WY',
    'Puerto Rico':'PR',
}


def load_xlsx_full():
    """Load full xlsx (no date filter) for status lookup across all years."""
    print('Reading xlsx (full)...')
    df = pd.read_excel(XLSX)
    df['Date'] = pd.to_datetime(df['Date'])
    return df


def build_status_lookup(xlsx_full):
    """For every Incident ID in xlsx, pick worst-status row and collapse to {Killed, Injured, ...}."""
    perp = xlsx_full[xlsx_full['Type'] == 'perpetrator'].copy()
    perp['_sev'] = perp['Status'].map(STATUS_SEVERITY).fillna(0)
    perp = perp.sort_values('_sev', ascending=False).drop_duplicates(subset='Incident ID', keep='first')
    lookup = perp.set_index('Incident ID')['Status'].apply(collapse_status)
    return lookup


def load_and_filter_xlsx(xlsx_full=None):
    if xlsx_full is None:
        xlsx_full = load_xlsx_full()
    df = xlsx_full.copy()
    print(f'  raw rows: {len(df):,}')

    # Filter to new years
    df = df[df['Date'] >= START_DATE].copy()
    print(f'  after date filter ({START_DATE}+): {len(df):,}')

    # Filter to perpetrators (matches merge CSV's 100% type=perpetrator)
    df = df[df['Type'] == 'perpetrator'].copy()
    print(f'  after type=perpetrator filter: {len(df):,}')

    # Filter to Status in {Killed, Injured} — matches merge CSV's selection rule
    df = df[df['Status'].isin(['Killed', 'Injured'])].copy()
    print(f'  after status in {{Killed, Injured}} filter: {len(df):,}')

    # Dedup to one row per Incident ID — keep worst-status row
    df['_sev'] = df['Status'].map(STATUS_SEVERITY).fillna(0)
    df = df.sort_values('_sev', ascending=False)
    before = len(df)
    df = df.drop_duplicates(subset='Incident ID', keep='first').drop(columns='_sev')
    print(f'  after dedup by Incident ID (worst-status wins): {len(df):,} (removed {before-len(df):,})')

    return df


def add_county_via_shapefile(df):
    print('\nReverse-geocoding lat/lon -> county FIPS...')
    counties = gpd.read_file(COUNTY_SHP)[['GEOID', 'NAME', 'STATE_NAME', 'geometry']]

    # Build GeoDataFrame from points
    mask = df['Latitude'].notna() & df['Longitude'].notna()
    pts = df[mask].copy()
    gdf = gpd.GeoDataFrame(
        pts,
        geometry=gpd.points_from_xy(pts['Longitude'], pts['Latitude']),
        crs='EPSG:4326',
    ).to_crs(counties.crs)

    joined = gpd.sjoin(gdf, counties, how='left', predicate='within')
    # join may produce dup rows when a point lies exactly on a county boundary
    joined = joined.drop_duplicates(subset='Incident ID', keep='first')

    df['county_fips'] = pd.NA
    df['county_name'] = pd.NA
    df.loc[joined.index, 'county_fips'] = joined['GEOID'].values
    df.loc[joined.index, 'county_name'] = joined['NAME'].values

    n_with = df['county_fips'].notna().sum()
    print(f'  county_fips assigned: {n_with:,} / {len(df):,}')

    # Strip leading zero (merge CSV stores county_fips as int)
    df['county_fips'] = pd.to_numeric(df['county_fips'], errors='coerce').astype('Int64')
    return df


def generate_incident_ids(df, existing_ids):
    """Generate YYYYMMDDNNN ids unique against existing merge CSV ids."""
    df = df.sort_values(['Date', 'Incident ID']).copy()
    existing = set(existing_ids)
    out = []
    counter_by_date = {}
    for d in df['Date']:
        key = d.strftime('%Y%m%d')
        n = counter_by_date.get(key, 0) + 1
        # find next NNN not in existing set
        while True:
            cand = int(f'{key}{n:03d}')
            if cand not in existing:
                break
            n += 1
        existing.add(cand)
        counter_by_date[key] = n
        out.append(cand)
    df['incident_id'] = out
    return df


def main():
    print(f'Loading merge CSV...')
    merge = pd.read_csv(MERGE_CSV, low_memory=False)
    print(f'  rows: {len(merge):,}, gva_id unique: {merge["gva_id"].nunique():,}')

    xlsx_full = load_xlsx_full()

    # Re-derive status for merge CSV rows from current xlsx
    print('\nRe-deriving 2014-2021 status from current xlsx...')
    status_lookup = build_status_lookup(xlsx_full)
    new_status = merge['gva_id'].map(status_lookup)
    n_changed = (merge['status'] != new_status).sum()
    print(f'  status changes: {n_changed} of {len(merge):,} rows')
    print(f'  change breakdown:')
    print('   ', pd.crosstab(merge['status'], new_status, margins=True).to_string().replace('\n', '\n    '))
    n_missing = new_status.isna().sum()
    if n_missing:
        print(f'  WARNING: {n_missing} rows have gva_id not in xlsx; keeping original status for those')
    # Only overwrite where lookup returned a value
    merge['status'] = new_status.fillna(merge['status'])

    xlsx = load_and_filter_xlsx(xlsx_full)

    # Safety: make sure none of the new Incident IDs overlap with existing gva_id
    existing_gva = set(merge['gva_id'].astype(int))
    overlap = xlsx['Incident ID'].isin(existing_gva).sum()
    print(f'\nxlsx Incident IDs already in merge CSV (should be 0 since we filtered to 2022+): {overlap}')

    xlsx = add_county_via_shapefile(xlsx)

    # Generate synthetic incident_id
    xlsx = generate_incident_ids(xlsx, existing_ids=set(merge['incident_id'].astype(int)))

    # Build new rows with merge CSV's column order
    print('\nBuilding output rows...')
    new_rows = pd.DataFrame({
        'incident_id': xlsx['incident_id'],
        'county_name': xlsx['county_name'],
        'county_fips': xlsx['county_fips'],
        'state.x': xlsx['State'].map(STATE_ABBREV),
        'date.x': xlsx['Date'].dt.strftime('%Y-%m-%dT00:00:00Z'),
        'year': xlsx['Date'].dt.year,
        'source': 'GVA only',
        'gva_url': 'https://www.gunviolencearchive.org/incident/' + xlsx['Incident ID'].astype(str),
        'admin_url': pd.NA,
        'gva_id': xlsx['Incident ID'],
        'fe_id': pd.NA,
        'fe_id2': pd.NA, 'fe_id3': pd.NA, 'fe_id4': pd.NA, 'fe_id5': pd.NA,
        'fe_id6': pd.NA, 'fe_id7': pd.NA, 'fe_id8': pd.NA, 'fe_id9': pd.NA,
        'admin_id': pd.NA,
        'date.y': xlsx['Date'].dt.strftime('%Y-%m-%d'),
        'state.y': xlsx['State'],
        'city': xlsx['City'],
        'business_or_school': xlsx['Business or School'],
        'address': xlsx['Address'],
        'latitude': xlsx['Latitude'],
        'longitude': xlsx['Longitude'],
        'name': xlsx['Name'],
        'gender': xlsx['Gender'],
        'age': xlsx['Age'],
        'age_group': xlsx['Age Group'],
        'type': xlsx['Type'],
        'status': xlsx['Status'],
        'incident_characteristics': xlsx['Incident Characteristics'],
        'duplicate_flag': False,
        'match': False,
        'match_la': False,
        'match_atl': False,
        'match_chi': False,
    })
    # Verify column parity
    missing_in_new = set(merge.columns) - set(new_rows.columns)
    extra_in_new = set(new_rows.columns) - set(merge.columns)
    assert not missing_in_new, f'new_rows missing cols: {missing_in_new}'
    assert not extra_in_new, f'new_rows extra cols: {extra_in_new}'
    new_rows = new_rows[merge.columns]

    print(f'  new rows: {len(new_rows):,}')
    print('\nSample new row:')
    print(new_rows.head(2).to_string())

    # Concat
    extended = pd.concat([merge, new_rows], ignore_index=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    extended.to_csv(OUT, index=False)
    print(f'\n=== DONE ===')
    print(f'Output: {OUT}')
    print(f'Total rows: {len(extended):,}  (merge: {len(merge):,}  + new: {len(new_rows):,})')
    print(f'Date range: {extended["date.y"].min()} -> {extended["date.y"].max()}')
    print(f'By year:')
    print(pd.to_datetime(extended['date.y']).dt.year.value_counts().sort_index().to_string())


if __name__ == '__main__':
    main()
