# PROJECT_STATUS

Last updated 2026-12-08.

| Field | Value |
|---|---|
| Phase | built, tested locally and independently reviewed |
| Application status | works locally: `./run.sh` verified from a clean clone; all three shock types run on real data and show in the UI |
| API integration status | 4 integrated (WIOD, WITS, PortWatch, World Bank API); 15 sources tested in total, see `API_INTEGRATIONS.md` |
| Testing status | 266 automated tests pass; browser-checked at desktop and 375 px in one browser |
| Research status | sources tested and recorded; model theory notes are uncited background |
| Acceptance decision | **Functional with documented limitations** (independent acceptance review, 2026-12-07, commit 9c1ebc6). Scores: functionality 90, documentation 88, data integrity 88, engineering 88, UX 86, reproducibility 84, sophistication 82, reliability 82, research 80, security 78, model performance 70, deployment readiness 45. No critical or major defects; six minor |
| Deployment URL | none (local only, not pushed, not deployed) |
| Outstanding blockers | none that stop local use; see below |

## Open items
1. Input structure is from 2014; the 2020-2024 OECD tables need a manual download and a loader that is not written.
2. WITS has no data for Taiwan, or for Russia in 2022.
3. No backtest against a real disruption.
4. No CI, no deployment, Dockerfile untested.
5. Hardening needed before any network exposure (`SECURITY.md`).
6. Minor defects from the acceptance review, not yet fixed: NaN gets a misleading message; `/docs` is served; any Host header accepted; scenario list cost.
7. A design critique was done on 2026-12-08. Three high-severity items fixed (stale result note, Down + Return in the search, map tile over Spain and Portugal). Open at phone width: small map with overlapping Europe labels, long scroll to the map after a run, two touch targets under 44 px.
