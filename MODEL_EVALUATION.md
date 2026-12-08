# MODEL_EVALUATION

There is no machine-learning model in this project. The "model" is deterministic linear algebra on a published table, so evaluation means: does the arithmetic hold, does the data agree with an independent source, and what do the assumptions rule out.

## Measured checks (run on 2026-12-07)

| Check | Result | What it shows |
|---|---|---|
| Leontief identity on the real table, `max |x − L f| / Σx` | 2.86e-10 | The stored matrices are internally consistent and the inverse is accurate |
| Low-rank extraction against a dense re-solve (Taiwan C26 case) | max difference 1.6e-8 on a largest effect of 92,674 | The fast path gives the same answer as the slow one (reported by the builder; covered by a test, see `TEST_REPORT.md`) |
| WIOD 2014 goods exports against WITS 2014 merchandise exports, same country pairs | 1,722 pairs from 42 reporters, Pearson r on logs = 0.970, median ratio WIOD/WITS = 0.818 (interquartile range 0.619 to 1.060); totals US$ 8.82 tn against US$ 10.66 tn | Two independently compiled sources agree closely on which bilateral flows are large. WIOD is lower overall, as expected: it records goods-producing sectors at basic prices and reallocates re-exports, while WITS records customs values. Largest gaps are small entrepôt economies (Cyprus, Malta). |
| 10% drop in all Chinese final demand | world output −US$ 2.83 tn (−1.76%), China −7.82% | Sign and size are sane: negative, and far below 10% of world output |
| Timing on this machine | model build 0.5 s; shocks 20 to 150 ms | No per-request inversion |

Live figures are at `/api/validation` and `/api/health`.

## What has not been evaluated
- **No backtest against a real event.** The model has not been compared with observed output losses from, say, the 2011 Tōhoku earthquake or the 2021 Suez blockage. That would be the real test of usefulness and it has not been done.
- **The pass-through values (0.25, 0.5, 1.0) and the 0.8 maritime share are not estimated from data.** They are stated defaults, editable in settings, and the band they produce is a scenario range, not a statistical confidence interval.
- **Structure drift.** The table is from 2014. Nothing here measures how far 2024 input structures have moved.

## Assumptions
1. Fixed input proportions (no substitution between suppliers or inputs) in the upstream model.
2. No prices, inventories, capacity limits or timing: results are a new static level, not a path.
3. Downstream effects use the Ghosh allocation and are an exposure measure. Upstream and downstream effects are added for the headline number; they can overlap, so the total is indicative.
4. A port closure removes the port's share of its country's maritime trade for the closed days, spread evenly over the year, with no re-routing to other ports.
5. All goods sectors (agriculture, mining, manufacturing) are assumed to use ports in proportion; services are unaffected directly.
