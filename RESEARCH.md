# RESEARCH

## Question
Which openly available data can support a computed model of how a trade shock spreads across countries and sectors, and what model is defensible on that data?

## Method
On 2026-12-07 every candidate source was sent a small real request and the response recorded . Licence and terms pages were read where they could be fetched; where they could not, the record says "not verified". Sources were then chosen on four tests: does it return data without a key, does it fit in 400 MB, is the licence known, and does it supply something the model needs.

## Findings
1. **A full inter-country input-output matrix is the scarce input.** OECD publishes the best one (ICIO 2026 edition) but blocks automated downloads (HTTP 403). The OECD SDMX API exposes only derived TiVA indicators, not the matrix. WIOD's 2016 release is open under CC BY 4.0; its zips are 640 to 920 MB, but Dataverse honours byte ranges, so one year (42.9 MB) can be taken alone.
2. **Bilateral trade is easy to get at product-group level and hard at commodity level without a key.** WITS is keyless; Comtrade and WTO need keys; BACI is too large.
3. **Port-level exposure is available from IMF PortWatch** as each port's share of its country's maritime imports and exports. Its chokepoint layer has no country exposure (those fields are null), so chokepoint closures cannot be modelled from it.
4. **Firm-level supplier links and live vessel positions are commercial data.** Nothing open was found, and the app does not pretend otherwise.

## Model choice
- **Leontief demand-driven model** for upstream effects. It is the standard input-output model, solves exactly on the table (`x = (I − A)^-1 f`), and its assumptions are well understood: fixed input proportions, no prices, no capacity limits.
- **Hypothetical extraction** for export bans and port closures: remove a share of specific deliveries and re-solve. The app does this with a low-rank update instead of re-inverting, which matches a dense re-solve to 1.6e-8.
- **Ghosh supply-driven model** for downstream exposure, scaled by a pass-through parameter. The Ghosh model is widely criticised as a forecast because it assumes buyers cannot substitute; it is used here only as an allocation of exposure, shown at three pass-through values and labelled `estimated`.
- **Not used:** computable general equilibrium models (need elasticities and price data the project does not have) and agent-based firm networks (need firm-level links).

## Sources read
- WIOD dataset record and terms, DataverseNL, doi:10.34894/PJ2M1C (read 2026-12-07).
- OECD Inter-Country Input-Output tables dataset page (read 2026-12-07): two versions, regular and extended; regular covers 95 economies.
- World Bank WITS API introduction page (read 2026-12-07).
- IMF PortWatch ArcGIS layer metadata (field lists read from live responses, 2026-12-07).

The model descriptions above are standard input-output theory written from general knowledge; no methodology paper was fetched and cited, so treat the theory notes as uncited background.
