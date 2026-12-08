# DATA_SOURCES

Every dataset in the app, where it came from, and how it is labelled. Retrieved dates are UTC.

| Dataset | Label | Source | Retrieved | Licence | Stored as | Size |
|---|---|---|---|---|---|---|
| World input-output table, 2014 | `historical` | WIOD 2016 release, file `WIOT2014_October16_ROW.RData`, member of `WIOTS_in_R.zip` at `https://dataverse.nl/api/access/datafile/199101` (doi:10.34894/PJ2M1C) | 2026-12-08 | CC BY 4.0 (read from the dataset's terms-of-use metadata) | `data/raw/*.RData` (41 MB), converted to `data/processed/wiod2014.npz` (24 MB) | 44 economies × 56 sectors, US$ million |
| Bilateral exports by product group, 2014 and 2022 | `historical` | World Bank WITS TradeStats API | 2026-12-08 | World Bank dataset terms; the exact licence line was not read | SQLite `wits_flows`, `wits_totals` | 83 of 86 reporter-years |
| Ports | `cached` | IMF PortWatch ports database (ArcGIS FeatureServer) | 2026-12-08T05:36:22Z | Not verified (the terms page needs a browser render that was not available) | SQLite `ports` | 2,071 ports |
| Country names and capital coordinates | `cached` | World Bank API `v2/country` | 2026-12-08T05:36:21Z | World Bank dataset terms; exact line not read | SQLite `countries` | 297 rows (219 non-aggregate) |

## Cleaning and normalisation
- **WIOD:** the first 2,464 rows and intermediate columns become `Z`; the five final-demand categories per economy are summed into one column each (`F`); gross output and value added come from the `GO` and `VA` rows. Stored as float32, computed in float64. The Leontief identity holds on the stored data with a residual of 2.86e-10 of world output.
- **WITS:** values arrive in US$ thousand and are stored in US$ million. Only partners that are countries are kept for the network; aggregates such as World and regional groups are dropped. The `Total` product row is stored separately from the product groups. Partner codes WITS uses that differ from ISO3 are mapped (`ROM`→`ROU`, `ZAR`→`COD`, `TMP`→`TLS`, `SER`→`SRB`); these mappings were made from the names in the real responses and were not checked against a second source.
- **PortWatch:** shares of the country's maritime imports and exports are kept in percent as published.

## Missing data, stated plainly
- **Taiwan** has no records in WITS (HTTP 404 `NoRecordsFound` for 2014 and 2022) and is not a WITS partner code. It is in the WIOD model but absent from the WITS trade layer.
- **Russia 2022** has no records in WITS (HTTP 404).
- **Rest of world** in WIOD is one aggregate with no coordinates. Ports in countries outside the 43 WIOD economies cannot be shocked.
- **Taiwan's coordinates** are a static supplement (Taipei), because the World Bank API has no Taiwan entry.
- **Synthetic data:** none. **Estimated:** the pass-through values and the maritime share of goods trade are parameters, not data, and every result that depends on them is labelled `estimated`.

## Updating
`./run.sh` skips anything already present. Delete `data/processed/wiod2014.npz` to reconvert, or the rows in the `layers` table to refetch ports and countries. WITS ingestion resumes from `wits_log` and can be restarted from the app's data status view.
