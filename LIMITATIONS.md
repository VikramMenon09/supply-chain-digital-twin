# LIMITATIONS

## Data
- **The input-output structure is from 2014.** The newer OECD ICIO tables (to 2024, 95 economies) could not be fetched automatically; a loader for a manually downloaded copy is not written.
- **43 economies plus one "rest of world" block.** Most of Africa, the Middle East, Latin America and South-East Asia sit inside the aggregate. Ports there (Singapore, Jebel Ali, Santos and many more) cannot be shocked.
- **No firm-level supplier links and no live shipping data.** Both are commercial. The app never shows either.
- **Taiwan is missing from the WITS trade layer; Russia is missing for 2022.** WITS has no records.
- **WITS partner-code mappings and some licence terms were not checked against a second source** (see `DATA_SOURCES.md`).
- **Chokepoint closures (Suez, Panama, Hormuz) are not available:** the public data has no country exposure for chokepoints.

## Model
- Linear and static: no prices, substitution, inventories, capacity limits or recovery path.
- The downstream (Ghosh) figures are an exposure measure and are labelled `estimated`. The uncertainty band is a scenario range from the pass-through and maritime-share parameters, not a confidence interval.
- Upstream and downstream effects are summed for the headline and may overlap.
- Not validated against any real historical disruption.
- Results are in 2014 US$ million of gross output and value added; they are not adjusted to current prices.

## Engineering
- Single user, local only, bound to 127.0.0.1. No authentication.
- The `Dockerfile` is untested (no Docker on the build machine).
- The "data source is down at first start" path is written but was never exercised with a source actually down.
- No protection against DNS rebinding (no Host-header check) and no request-size cap. Acceptable on localhost; fix before exposing it.
- Listing scenarios parses every stored result, so it slows as saved scenarios grow.
- Not deployed. No CI is configured.
- About 250 MB of memory while running.

## Use
Educational. Not a forecast, and not advice for trading, policy or procurement decisions.
