# PRD: AI Supply Chain Digital Twin (Project 15)

## Problem
When a port closes, a country bans an export, or demand collapses somewhere, it is hard to see who else is hit and by how much. The data to answer that exists publicly (input-output tables, bilateral trade, port statistics) but not in a form anyone can poke at.

## Product
A local web app that holds a model of the world economy as 44 economies × 56 sectors, built from a real input-output table, alongside real bilateral trade and real port data. The user picks a shock, the model propagates it with computed linear algebra (Leontief for upstream effects, Ghosh for downstream exposure), and the app shows which countries and sectors lose output and value added, with an uncertainty band and the assumptions spelled out.

## Users
Students, analysts and journalists who want a transparent first-order estimate. It is an educational model, not a forecast.

## Must have (v1)
1. Three shock types: demand drop, export ban, port closure.
2. Results as a network or map view and as sortable, filterable tables by country, by sector and by country-sector.
3. An uncertainty band and a plain list of assumptions on every result.
4. Every number labelled `historical`, `cached` or `estimated`, with the source and year.
5. Save, list, search, delete, compare and export scenarios (CSV).
6. Settings for the estimated parameters (pass-through, maritime share).
7. A trade-network explorer on real bilateral trade, filterable by product group.
8. Starts with one command and no API keys; background trade ingestion with visible progress; clear empty, loading and error states.
9. A statement of what is missing: firm-level links and live shipping are commercial data and are not in the app.

## Not in v1
Prices, inventories, dynamic recovery paths, firm-level networks, live vessel tracking, chokepoint closures (PortWatch lists chokepoints but gives no country exposure for them), any LLM-written narrative.

## Build plan
1. Test every candidate source for real and record the result.
2. Backend thin slice: load WIOD, one demand shock through the API.
3. Widen backend: export ban, port closure, scenarios, settings, WITS ingestion, validation.
4. Frontend against the real API.
5. Tests: hand-computed 3-sector example, conservation checks, ingestion test.
6. Review, browser check at desktop and phone width, docs, commit.

## Done when
`./run.sh` starts the app from a clean checkout with no keys, a shock on the real table runs and shows in the UI, tests pass.
