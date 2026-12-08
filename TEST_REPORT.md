# TEST_REPORT

All results below were run on 2026-12-07 on the build machine.

## Automated tests
Command: `.venv/bin/python -m pytest -q`
Result: **266 passed, 1 warning in 15.90s** (2026-12-07, after the move) (the warning is a Starlette deprecation notice about its test client). Three of the 266 call the live WITS and PortWatch APIs; without them: `-m "not network"`.

| File | Tests | Covers |
|---|---|---|
| `tests/test_model_hand.py` | 39 | A 2-economy example with the arithmetic written out in comments: coefficients, Leontief inverse, a demand drop, an export ban upstream and downstream at each pass-through, band ordering, port-closure mapping |
| `tests/test_model_invariants.py` | 85 | On three small models and the real table: Leontief residual, zero shock changes nothing, linearity, a 100% drop empties world output, no economy gains from a demand drop, exporters never cut deliveries to themselves, totals add up, the fast path equals a dense re-solve |
| `tests/test_api.py` | 78 | Every endpoint, contract fields, 422 and 404 cases, scenarios, CSV, compare, settings, the rate limit, path-traversal probes |
| `tests/test_ingest.py` | 41 | WITS parser on a trimmed real response, unit conversion, aliases, dropped aggregates, the zip byte-range logic on a zip built in the test, storage; 3 live API checks |
| `tests/test_model_purity.py` | 5 | The model module does no file or network I/O |
| `tests/test_db.py` | 8 | Migrations, settings, `.env` loading |
| `tests/test_review_fixes.py` | 9 | Regression tests for the review findings below |

22 deliberate code mutations were applied to a throwaway copy; 21 were caught and the survivor was an equivalent change. (Not re-run since.)

## Clean-checkout test
A fresh `git clone` into a temporary folder, then `./run.sh --check`: built the environment, downloaded the real WIOD member by byte range (42.9 MB), converted it, stored 297 countries and 2,071 ports, **passed in 1 min 58 s**. `./run.sh` then served the UI (HTTP 200) and a Rotterdam 30-day closure returned −102,912 US$ million (band −79,457 to −143,124), matching the main copy. The trade layer correctly reported `unavailable` until ingested.

Repeated on 2026-12-07 after the project moved out of iCloud and `run.sh` gained its `.nosync` step: fresh clone, `./run.sh --check` **passed in 3 min 43 s** (the WIOD download took most of it), creating `.venv`, `data` and `logs` as `.nosync` folders with symlinks and leaving `git status` clean. `./run.sh` then answered `/api/health` (WIOD loaded, residual 2.857e-10) and served the UI (HTTP 200). A shock was not re-run on this second clone.

Third run on 2026-12-08 (read-only on the project, fresh clone of commit `8938884`, port 5115): `./run.sh --check` exit 0, then the three example shocks through `POST /api/shock` returned −2,833,946.08 (China demand drop), −274,400.82 (Taiwan chips ban) and −102,912.35 (Rotterdam 30 days) US$ million, the same as the main copy. `pytest -m "not network"` on the clone: `263 passed, 3 deselected`. Not covered on the clone: the three network tests, the trade-layer background download, and the UI in a browser. The clone was removed and port 5115 left free.

## Browser checks (Chromium)
At 1440 and 375 px wide: all three shocks, client and server validation errors, save, compare, delete and open scenarios, settings changing a result, both trade layers, data status with live progress, and simulated 429 and offline states. Re-checked: Rotterdam result at desktop width (numbers match the API), Taiwan result at 375 px (page width measured 375, no sideways scroll), and the three review fixes. Console: no errors from the current code.

Screenshots (22 files, not included in this repository): nine states at desktop and phone width as PNG from the first build, plus port-closure result and map shots added after the polish pass. The nine older states were not re-shot after the polish pass; they were re-checked live.

Re-check after the design polish pass (2026-12-07, 1440 and 375 px): China demand drop −2,833,946 US$M, Taiwan chips ban −274,401, Rotterdam 30 days −102,912, all matching the API; page width equals viewport width on every page at both sizes; no console errors from the current page loads. One defect found and fixed: the port-closure upstream figure was drawn as measured although labelled estimated.

Re-check after the design critique fixes (2026-12-08, 1440 x 900 and 375 x 812):
- China example −2.83 tn; Taiwan example −274,400.82 mn; Rotterdam example −102,912.35 mn.
- Zoomed to Europe at 1440 px, Spain and Portugal are uncovered and a line under the map reads "Rest of world has no map location. Output −140 bn US$ (historical)".
- Changing the shock size from 10 to 20 shows "Previous run. The form has changed since. Press Run shock to run what it now describes."; Run shock removes the note and gives −5,667,892.17 mn.
- Typing "Spa", Down, Return picks Spain.
- At 375 px the note (351 px wide) and the off-map line fit; page width equals the viewport; no console errors.
- Full suite afterwards: `266 passed, 1 warning in 12.51s`.

A design critique was done on 2026-12-08; its notes and screenshots are not included in this repository. Four phone-width findings are open.

## Code review
A read-only review of all source found no defect in the model maths, SQL, path handling or XSS, and ten findings. Fixed and re-tested: validation panel reading the wrong key; port-closure upstream labelled `historical` though it depends on an estimated setting; opening a scenario after a reload doing nothing; CSV export lacking labels, band and assumptions; HTTP 500 on a null-byte path and on an oversized scenario id; whitespace-only scenario names; CSV guard missing tab and carriage return; a crashed ingest worker not being reported. Left open and listed in `LIMITATIONS.md`: scenario listing cost, no Host-header check, no request-size cap.

## Not tested
- Safari and Firefox.
- A full keyboard-only or screen-reader pass (combobox keyboard use and focus return were checked).
- Starting WITS ingestion from empty through the UI (resume from partial was tested; the full pull ran once through the API: 83 of 86).
- The app's behaviour with PortWatch or the World Bank API actually down.
- The Dockerfile.
- The model against any real historical disruption.
- No dependency vulnerability scan and no automated contrast check were run.
