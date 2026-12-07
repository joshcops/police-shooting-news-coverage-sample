"""
Stage 0. Download the public reference files too large to keep in the repo.

  - Census county population estimates by race/ethnicity, 2020-2023 (cc-est2023-alldata)
  - Census cartographic county boundaries, 2024 (reverse-geocoding in stage 1)
  - Census cartographic county boundaries, 2020 (map figures)

Everything else under data/raw/ is committed. Files already present are skipped.
"""
import io
import urllib.request
import zipfile

import config

CC_EST_URL = 'https://www2.census.gov/programs-surveys/popest/datasets/2020-2023/counties/asrh/cc-est2023-alldata.csv'
SHP_URLS = {
    config.COUNTY_SHP_2024: 'https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_county_500k.zip',
    config.COUNTY_SHP_2020: 'https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_county_500k.zip',
}


def fetch(url):
    print(f'  downloading {url}')
    with urllib.request.urlopen(url) as r:
        return r.read()


def main():
    if not config.CC_EST2023.exists():
        config.CC_EST2023.write_bytes(fetch(CC_EST_URL))
    for shp, url in SHP_URLS.items():
        if not shp.exists():
            shp.parent.mkdir(parents=True, exist_ok=True)
            zipfile.ZipFile(io.BytesIO(fetch(url))).extractall(shp.parent)
    print('reference data ready')


if __name__ == '__main__':
    main()
