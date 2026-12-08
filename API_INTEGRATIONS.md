# API_INTEGRATIONS

15 sources were each tested with a real request and the response recorded. Summary as of 2026-12-07:

| Source | Status | Role | What happened |
|---|---|---|---|
| WIOD 2016 release (DataverseNL) | integrated | primary, input-output structure | One 42.9 MB zip member pulled by byte range (HTTP 206), loaded, converted, used by every shock |
| World Bank WITS TradeStats | integrated | primary, bilateral trade | 83 of 86 reporter-years ingested, 4 to 5 s per call, keyless |
| IMF PortWatch | integrated | primary, ports | 2,071 ports ingested, keyless |
| World Bank API | integrated | country metadata | 297 rows, keyless |
| UN Comtrade | endpoint tested | fallback | Keyless preview returned data; the full API needs a subscription key |
| IMF Data API (SDMX) | endpoint tested | fallback | Dataflow list returned; not used |
| World Bank Pink Sheet | endpoint tested | none | File reachable; not used because the model has no prices |
| OECD SDMX (TiVA) | documentation verified | fallback | Dataflows listed; the one data query tried returned HTTP 500 |
| OECD ICIO 2026 bulk files | unavailable | none | HTTP 403 Cloudflare browser challenge to automated clients; not bypassed |
| WTO Timeseries API | authentication required | none | HTTP 401, needs a subscription key |
| US Census trade API | authentication required | none | Returned a "Missing Key" page |
| USITC DataWeb | authentication required | none | Lookup endpoint open; data reports need a token |
| CEPII BACI | rejected | none | 691 MB download, over the disk budget |
| NGA World Port Index | unavailable | none | HTTP 503 at test time |
| OSM Overpass | unavailable | none | HTTP 502, server at capacity; PortWatch already supplies port coordinates |

## Why these choices
- **Input-output data.** The best current source is the OECD ICIO 2026 edition (95 economies, to 2024), but its file server blocks automated downloads. WIOD is older (2014) but open, CC BY, and fetchable as a single year. The app says "2014" wherever the structure matters.
- **Bilateral trade.** WITS returns a reporter's whole partner × product-group matrix in one keyless call. Comtrade has finer commodity detail but needs a key for real volumes; BACI is the cleanest reconciled data but is 691 MB.
- **Ports.** PortWatch is the only keyless source found that gives each port's share of its country's maritime trade, which the port-closure shock needs.

## Client behaviour
One WITS request at a time with a 1 s pause and a 60 s timeout; failures are recorded per reporter and the run resumes. If PortWatch or the World Bank API is down at first start, the app still starts and marks that layer `unavailable` with the reason (this path is written but was not exercised with the services actually down).

## Keys that would improve the app (none are required)
| Key | Why | How to get it |
|---|---|---|
| UN Comtrade subscription key | Commodity-level (HS 6-digit) trade and Taiwan-adjacent detail | Free account at comtradeplus.un.org (sign-up is yours to do) |
| WTO API key | Tariff and trade-policy series | Free account at apiportal.wto.org |
| A manual download of `2020-2024_SML.zip` from the OECD ICIO page | Replaces the 2014 structure with 2020-2024 and 95 economies; needs a loader that is not written yet | Download in a browser from the OECD ICIO dataset page |
