# ARCHITECTURE: AI Supply Chain Digital Twin (Project 15)

This file is also the build spec. Backend and frontend are built to the contract below.

## Stack decision (ADR-15-001, 2026-12-07)

| Layer | Chosen | Alternatives weighed | Why |
|---|---|---|---|
| Language | Python 3.12 (uv-managed venv) | Python 3.15 (system), Julia, R | The model is dense linear algebra on a 2,464 × 2,464 matrix; numpy does it in about a second. 3.12 has wheels for everything; system 3.15 has no numpy and a broken certificate store. |
| Numerics | numpy only | scipy sparse, networkx | The matrix is dense enough that sparse solvers do not help, and scipy would add about 100 MB against a 400 MB project budget. |
| API | FastAPI + uvicorn | Flask, Django | Typed request validation, async background ingestion, small footprint. |
| Storage | SQLite (scenarios, settings, trade flows, ports, ingest log) + one `.npz` for the matrices | Postgres, DuckDB | Single user, local first, no server to install (no Docker on this machine). Matrices are arrays, not rows, so they live in `.npz`. |
| Frontend | No-build static app: ES modules + a vendored copy of D3 v7, served by FastAPI | React + Vite, Svelte | A Node toolchain costs 150 MB or more of `node_modules` on a machine with under 5 GB free, and this UI is one screen family. D3 gives the network and map views directly. |
| RData parsing | `rdata` (pure Python) at ingest time only | pyreadr, converting by hand | WIOD ships `.RData`; `rdata` reads it in 0.2 s. |

The app is served on **port 8115** (API and UI together). Port 5115 is reserved but unused because there is no separate frontend server.

## Data sources actually used

| Source | What | Label in UI | How fetched |
|---|---|---|---|
| WIOD 2016 release, year 2014 (`WIOT2014_October16_ROW.RData`) | World input-output table, 44 economies (43 + rest of world) × 56 sectors, US$ millions | `historical` (2014) | One 42.9 MB member pulled by HTTP byte range from `https://dataverse.nl/api/access/datafile/199101` (the full zip is 642 MB) |
| World Bank WITS TradeStats | Bilateral exports by partner and product group, per reporter and year | `historical` (year shown) | `https://wits.worldbank.org/API/V1/SDMX/V21/datasource/tradestats-trade/reporter/{iso3}/year/{year}/partner/all/product/all/indicator/XPRT-TRD-VL?format=JSON`, values in US$ thousand, one call per reporter (about 13 s, 550 KB) |
| IMF PortWatch (ArcGIS) | Ports with coordinates, vessel counts, share of the country's maritime imports and exports | `cached` (retrieved date shown) | `https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/PortWatch_ports_database/FeatureServer/0/query` paged with `resultOffset` |
| World Bank API | Country names and capital coordinates for layout | `cached` | `https://api.worldbank.org/v2/country?format=json&per_page=400` |

Not used, and why: see `API_INTEGRATIONS.md`.

## WIOD file layout (verified by loading it)

`rdata.read_rda(path)["wiot"]` is a DataFrame of shape (2472, 2690).

- Columns: `IndustryCode, IndustryDescription, Country, RNr, Year`, then 2,464 intermediate-use columns named `{ISO3}{1..56}` (for example `AUS1`), then 220 final-demand columns `{ISO3}{57..61}` (five categories per economy), then `TOT`.
- Rows: first 2,464 are supplying country-sectors, ordered by country then `RNr` 1..56. Countries in order: AUS AUT BEL BGR BRA CAN CHE CHN CYP CZE DEU DNK ESP EST FIN FRA GBR GRC HRV HUN IDN IND IRL ITA JPN KOR LTU LUX LVA MEX MLT NLD NOR POL PRT ROU RUS SVK SVN SWE TUR TWN USA ROW. The last 8 rows have `Country == "TOT"` and `IndustryCode` in `II_fob, TXSP, EXP_adj, PURR, PURNR, VA, IntTTM, GO`.
- Goods sectors are those whose `IndustryCode` starts with `A`, `B` or `C` (agriculture, mining, manufacturing).

## Model

Notation: n = 2,464. `Z` (n × n) intermediate flows; `F` (n × 44) final demand by destination economy (sum of its five categories); `x` (n) gross output from the `GO` row; `va` (n) from the `VA` row.

- Technical coefficients `A[i,j] = Z[i,j] / x[j]` (0 where `x[j] == 0`).
- Leontief: `x = (I − A)^-1 f`, with `f = F.sum(axis=1)`. On load, check `max |x − solve(I − A, f)| / x.sum() < 1e-6` and store the residual; expose it in `/api/health`.
- Ghosh allocation coefficients `B[i,j] = Z[i,j] / x[i]`; supply-side propagation of a vector `d` of lost inputs by buyer: `dx_down = solve((I − B).T, d)`.
- Value-added change: `dva = (va / x) * dx`.

Shock types (all percentages are fractions 0..1):

1. `demand_drop` `{country, sectors: [codes] | "all", pct}`: `df = −pct · F[rows of those sectors from every origin, column country]`; `dx = solve(I − A, df)`. Upstream only. No band beyond the central value (exact under the model's assumptions).
2. `export_ban` `{exporter, sectors, destinations: [iso3] | "all", pct}`: hypothetical extraction. Build `A*` and `F*` from `A`, `F` by scaling rows (exporter, sectors) by `(1 − pct)` in the columns belonging to the destination economies (never the exporter itself). **Upstream** `dx_up = solve(I − A*, f*) − x`. **Downstream** lost deliveries by buyer `d[j] = −pct · Σ_rows Z[row, j]` for j in destinations; `dx_down_full = solve((I − B).T, d)`; reported at pass-through φ: `low = φ_low · dx_down_full`, `central = φ_c · …`, `high = φ_high · …` (defaults 0.25, 0.5, 1.0, editable in settings). Total central = upstream + central downstream; band = [upstream + low, upstream + high]. Downstream numbers are labelled `estimated`.
3. `port_closure` `{port_id, days, direction: "both" | "imports" | "exports"}`: from PortWatch take the port's `share_country_maritime_export` and `share_country_maritime_import` (percent). `θ_x = share_export/100 · days/365 · maritime_share`, `θ_m` likewise (`maritime_share` default 0.8, labelled `estimated`, editable; band uses ±0.1 on it combined with the φ band). Export side = `export_ban` on the country's goods sectors to all foreign destinations at `θ_x`. Import side = scale rows (every foreign origin, goods sectors) by `(1 − θ_m)` in the columns of the port's country, upstream on foreign suppliers by extraction, downstream on the port country's industries by Ghosh. A port whose country is not one of the 43 WIOD economies is refused with a clear message (it sits inside the rest-of-world aggregate).

Every result carries `assumptions` (list of plain sentences) and `labels` naming which numbers are `historical` and which `estimated`.

Known limits (also in `LIMITATIONS.md`): fixed 2014 input structure; no prices, inventories or substitution dynamics; Ghosh model is an upper-bound style allocation, not a forecast; no firm-level links; no live shipping.

## API contract (all JSON, base `http://127.0.0.1:8115`)

- `GET /api/health` → `{status, version, wiod:{loaded, year, n, leontief_residual, label}, wits:{status: "idle"|"running"|"done"|"error"|"partial", done, total, years, errors}, ports:{count, retrieved, label}}`
- `GET /api/meta` → `{countries:[{iso3, name, lat, lon, in_model}], sectors:[{code, name, is_goods}], sources:[{name, label, url, retrieved, licence, note}], unit: "US$ million"}`
- `GET /api/network?layer=wiod|wits&product=all|<group>&year=&top=150` → `{layer, year, label, unit, products:[...], nodes:[{iso3, name, lat, lon, exports, imports}], edges:[{source, target, value}]}`; `wits` returns `{status:"unavailable", reason}` with HTTP 200 until ingested.
- `GET /api/ports?country=&q=&limit=` → `[{id, name, iso3, country, lat, lon, share_import, share_export, vessel_count, in_model}]`
- `POST /api/shock` body `{type, params}` → `{type, params, summary:{d_output, d_va, pct_world_output}, band:{low, central, high} (world output change), by_country:[{iso3, name, d_output, d_va, pct_output, upstream, downstream}], by_sector:[{code, name, d_output, d_va}], top_rows:[{iso3, sector_code, sector_name, d_output, pct_output}] (top 50 by absolute loss), edges:[{source, target, d_value}] (top 100 bilateral flow changes), labels, assumptions, elapsed_ms}`. Validation errors → HTTP 422 with `{detail}`; unknown codes → 404.
- `POST /api/scenarios` `{name, type, params}` runs and saves; `GET /api/scenarios` (optional `?q=`); `GET /api/scenarios/{id}`; `DELETE /api/scenarios/{id}`; `GET /api/scenarios/{id}/export.csv` (by-country and top rows); `GET /api/compare?a=&b=` → per-country side by side.
- `GET /api/settings`, `PUT /api/settings` `{phi_low, phi_central, phi_high, maritime_share}` validated to 0..1 and ordered.
- `POST /api/ingest/wits` starts or resumes the background WITS pull (one request at a time, 1 s pause, resumable, failures recorded per reporter); `GET /api/ingest/status`.
- `GET /api/validation` → measured comparison of WIOD 2014 bilateral goods exports with WITS 2014 bilateral exports for the same pairs (n pairs, Pearson r on logs, median ratio), or `unavailable` until WITS 2014 is ingested.
- Rate limit: 30 `POST /api/shock` or `/api/scenarios` per minute per client, HTTP 429 beyond that. Requests logged to `logs/app.log`.

## Layout

```
run.sh                 one command: venv, deps, ingest (WIOD, ports, countries), start server
requirements.txt       pinned
.env.example           PORT, WITS_YEARS, optional keys (none required)
backend/app.py         FastAPI app and routes
backend/model.py       matrices, shocks (pure functions, no I/O)
backend/ingest.py      WIOD range download, PortWatch, World Bank, WITS
backend/db.py          SQLite schema and migrations (schema_version table)
frontend/              index.html, css, js modules, vendor/d3.min.js
tests/                 pytest
data/raw, data/processed   git-ignored
Dockerfile             written, untested (no Docker on this machine)
```
