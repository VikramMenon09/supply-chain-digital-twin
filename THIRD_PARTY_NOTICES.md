# Third-party notices

Files copied into this repository under `frontend/vendor/` and `frontend/css/fonts/`. Name and version are taken from each file's own header; the publishers' licence texts are bundled beside the files (`frontend/vendor/LICENSE-*.txt`, `frontend/css/fonts/OFL-*.txt`).

| File | Name | Version | Copyright line in the file | Licence |
|---|---|---|---|---|
| `frontend/vendor/d3.min.js` | D3 (https://d3js.org) | 7.9.0 | Copyright 2010-2023 Mike Bostock | ISC, `frontend/vendor/LICENSE-d3.txt` |
| `frontend/vendor/topojson-client.min.js` | topojson-client (https://github.com/topojson/topojson-client) | 3.1.0 | Copyright 2019 Mike Bostock | ISC, `frontend/vendor/LICENSE-topojson-client.txt` |
| `frontend/vendor/countries-110m.json` | world-atlas `countries-110m.json` (country boundaries from Natural Earth) | 2.0.2 | Copyright 2013-2019 Michael Bostock | ISC, `frontend/vendor/LICENSE-world-atlas.txt` |
| `frontend/css/fonts/source-serif-4-latin.woff2`, `frontend/css/fonts/source-serif-4-latin-ext.woff2` | Source Serif 4 (latin and latin-ext subsets, variable font) | not stated in the font files | not stated in the font files | SIL Open Font License 1.1 |
| `frontend/css/fonts/source-sans-3-latin.woff2`, `frontend/css/fonts/source-sans-3-latin-ext.woff2` | Source Sans 3 (latin and latin-ext subsets, variable font) | not stated in the font files | not stated in the font files | SIL Open Font License 1.1 |

## Data sources

Copied from `DATA_SOURCES.md` (data files are downloaded at first run and are not stored in the repository):

- World input-output table, 2014: WIOD 2016 release, file `WIOT2014_October16_ROW.RData`, member of `WIOTS_in_R.zip` at https://dataverse.nl/api/access/datafile/199101 (doi:10.34894/PJ2M1C). Licence: CC BY 4.0 (read from the dataset's terms-of-use metadata).
- Bilateral exports by product group, 2014 and 2022: World Bank WITS TradeStats API. Licence: World Bank dataset terms; the exact licence line was not read.
- Ports: IMF PortWatch ports database (ArcGIS FeatureServer). Licence: not verified (the terms page needs a browser render that was not available).
- Country names and capital coordinates: World Bank API `v2/country`. Licence: World Bank dataset terms; exact line not read.
