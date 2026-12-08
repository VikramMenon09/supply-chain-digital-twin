# AI Supply Chain Digital Twin

Pick a trade shock, see who is hit. A local web app that propagates a demand drop, an export ban or a port closure through a real world input-output table and shows the loss by country and sector, with an uncertainty band and the assumptions written out.

Educational model, not a forecast.

## Run it

```bash
./run.sh
```

Then open http://127.0.0.1:8115. No API keys are needed.

The script creates a local Python 3.12 environment with [uv](https://docs.astral.sh/uv/), installs pinned dependencies, fetches the data it needs and starts the server. `./run.sh --check` does everything except start the server.

First run on a clean checkout downloads one 43 MB file (the 2014 world input-output table) and the port and country lists. Bilateral trade for the trade explorer is pulled in the background when you press Start on the Data page (about five minutes).

Requirements: macOS or Linux, `uv`, about 300 MB of disk, about 250 MB of memory while running.

## What you can do
- **Shock model:** three shock types, each with one-click examples (China demand −10%, Taiwan electronics exports −50%, Rotterdam closed 30 days).
- **Results:** headline loss with a band, a map, and sortable tables by economy, sector, economy-sector and trade flow.
- **Trade explorer:** real bilateral trade, by product group.
- **Scenarios:** save, search, compare two, export CSV.
- **Settings:** the estimated parameters (pass-through, maritime share).
- **Data and limits:** ingestion status, the measured data checks, and what is missing.

## Data
| What | Source | Label |
|---|---|---|
| Input-output structure, 44 economies × 56 sectors | WIOD 2016 release, year 2014 (CC BY 4.0) | historical |
| Bilateral exports by product group, 2014 and 2022 | World Bank WITS | historical |
| Ports and their share of national maritime trade | IMF PortWatch | cached |

Details in `DATA_SOURCES.md`; every source tried, including the ones that failed, in `API_INTEGRATIONS.md`.

## How the numbers are computed
Linear algebra, no language model. Upstream losses come from the Leontief model, export bans and port closures from hypothetical extraction, downstream exposure from the Ghosh model scaled by a pass-through setting. See `ARCHITECTURE.md` and `MODEL_EVALUATION.md`.

## Tests

```bash
.venv/bin/python -m pytest -q
```

Add `-m "not network"` to skip the three tests that call the live APIs.

## Layout
`backend/` API, model and ingestion · `frontend/` static UI (no build step) · `tests/` · `data/` generated, git-ignored.

## Limits
Read `LIMITATIONS.md` before relying on any figure: the structure is from 2014, most of the global south is one "rest of world" block, there are no firm-level links or live shipping data, and the model has not been checked against a real disruption.
