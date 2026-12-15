# Root-cause register

Commit `a19d560`. Question: why does the XAUUSD system not produce a reliable edge? Ranked CRITICAL → LOW.

## Ranked issues

### C1 — CRITICAL — No ML component exists; the directive's premise does not match the system
- **Evidence:** zero ML code (search in ML_DIAGNOSTIC_REPORT); `ml.*` only in RLS migration `20261012071430_*.sql:7-10`; UI "No model output yet".
- **Consequence:** "the ML model fails" cannot be the cause. Any plan that starts by tuning a model is mis-aimed.
- **Correction (PROPOSED):** owner confirms; if a model exists elsewhere, provide access. Otherwise treat ML as a later Phase 5 add-on.
- **Verification test:** owner confirmation; re-run the search on any newly provided code.

### C2 — CRITICAL — No primary XAUUSD rule has a demonstrated positive net edge
- **Evidence:** UNVERIFIED (prior doc) results in BACKTEST_REPRODUCTION_REPORT: SMC −0.83R; release continuation −0.97 USD/oz; session drift 5/9 checks; momentum below buy-and-hold.
- **Consequence:** nothing for ML to filter; nothing to deploy. "No edge found yet" is the current honest status.
- **Correction:** Phase 1 data first, then re-test the best candidate (session drift) with correct units and benchmarks; continue the forward test unchanged.
- **Verification:** stored runs reproduced from checksummed data.

### H1 — HIGH — Gold P&L in USD/oz and long-only rules benchmarked against zero
- **Evidence:** `gold_session_windows` / `run_batch4` (`20261013160000_*`) compute `asia_close - asia_open - 0.40`; `gold_daily_tsmom_days` in USD/oz/day.
- **Consequence:** results are dominated by the recent high-price period and by gold's uptrend (beta), inflating apparent drift and hiding regime dependence.
- **Correction:** percent or ATR-normalised returns; benchmark against same-days unconditional drift per hour and a random-window, exposure-matched null.
- **Verification:** recompute session drift both ways; report the difference.

### H2 — HIGH — No broker-grade prices, spreads, swaps or contract specs
- **Evidence:** `intraday-twelvedata/index.ts` stores `spread: null`; fixed 0.40 USD/oz cost; paper specs `specs_assumed: true` (`20261013050000_*`); `broker_symbol_specs` populated only by the MT5 host.
- **Consequence:** net results are unverifiable; news/rollover spread widening and swap are ignored.
- **Correction:** connect the demo MT5 host; record ticks/spreads (`copy_ticks`) and `symbol_info` swap/contract data.
- **Verification:** compare vendor mid vs broker mid; spread distribution by session/news window.

### H3 — HIGH — Live SMC annotation ≠ backtested SMC rule
- **Evidence:** `src/smc.js` uses one timeframe for bias and legs and runs on bars including the forming candle (`currentLeg(bars)` in `src/main.jsx`); SQL uses 1h BOS bias + 15m legs on closed bars.
- **Consequence:** tickets prefilled from the chart are not the tested strategy; levels can repaint.
- **Correction:** drop the forming bar before `currentLeg`; compute bias from 1h closed bars; one shared implementation.
- **Verification:** a test that runs `smc.js` and the SQL on the same bars and asserts identical signals.

### H4 — HIGH — Risk policy 5% per trade on 120 USD; gold position granularity
- **Evidence:** `20261013140000_enable_auto_risk_option_2.sql` (`risk_per_trade_fraction 0.05`); `20261013240000_*` balance 120.
- **Consequence:** 6 USD risk on 1 oz minimum ⇒ stop ≈ 6 USD minus costs, within ordinary 15m noise; drawdown kill switch at 36 USD. Strategy design is forced by account size, not by the market. 5% is 5–10× the directive's research range.
- **Correction:** owner decision (Rule 7): research at 0.5–1% on a notional account; trading only once size permits.
- **Verification:** sizing simulation with broker specs.

### M1 — MEDIUM — Fixed-UTC session windows ignore DST
- `gold_session_windows` uses 23:00/12:45/13:00/20:45 UTC year-round. London and New York shift by an hour twice a year, mixing session content. Correction: session clock in local exchange time; test both.

### M2 — MEDIUM — Paper fills are instant at the entered price
- `approve_and_fill_paper` (`fill_model: instant_at_entered_price`). Paper P&L will overstate. Correction: fill against the next real quote with spread.

### M3 — MEDIUM — Optimistic stop fills on gaps
- `smc_fib_backtest` exits at `S − p_slip` even if the bar opens beyond the stop. Correction: `least(open, S) − slip` for longs.

### M4 — MEDIUM — Backend not fully in source control
- 81 migrations / 21 functions in repo vs 125 / 24 applied (prior doc); `pair_scores` producer, `market-data-ingestion` absent. Stored runs cannot all be tied to a commit (Rule 5). Correction: `supabase db pull` / function download into the repo.

### M5 — MEDIUM — Missing-bar handling silently drops days; no gap report
- Inner joins in `gold_session_windows`; hourly aggregation skips incomplete hours. Selection bias is possible if gaps cluster (holidays, vendor outages). Correction: gap table and dropped-day counts in each run.

### M6 — MEDIUM — Two unreconciled gold daily series
- `market.price_closes` (construction break 2013-03-27) vs Twelve Data daily in `price_bars`. Correction: reconcile, choose one, document.

### M7 — MEDIUM — Multiplicity across the programme
- ~31 hypotheses tested on overlapping data; per-test α 0.025 vs programme Bonferroni ≈ 0.0016–0.002 (prior doc notes this). Any future gold "pass" must be judged against the full trial count.

### L1 — LOW — Regime engine uses latest revisions (flagged not PIT); display only.
### L2 — LOW — Weekend vendor quotes stored and filtered per query rather than at source.
### L3 — LOW — Committed `__pycache__/*.pyc`; tests dirty the tree.
### L4 — LOW — Duplicated module files (byte-identical, test-guarded).
### L5 — LOW — Gold COT, ETF flows, central-bank purchases not ingested (limits future fundamental features).

## Directive checklist (section I, items 1-20)

| # | Issue | Status in this system |
|---|---|---|
| 1 | Lookahead leakage | Not found in research code (VERIFIED); live chart repaints (H3) |
| 2 | Revised fundamental data | Only in regime engine, flagged, unused (L1) |
| 3 | Random time-series splitting | Not used; walk-forward is chronological (VERIFIED) |
| 4 | Incorrect labels | N/A (no ML) |
| 5 | Horizon mismatch | N/A |
| 6 | Class imbalance | N/A |
| 7 | Model collapse | N/A |
| 8 | Insufficient independent observations | Yes for SMC (36 trades); 15m history only from 2020 (C2) |
| 9 | Feature dimensionality | N/A |
| 10 | Non-stationary features | P&L units non-stationary (H1); rollingZ normalises yields (OK) |
| 11 | Redundant indicators | Not material |
| 12 | Fundamental frequency mismatch | Daily real yield vs daily rule: matched; no gold intraday macro |
| 13 | Excessive transaction costs | Unmeasured (H2); account size makes costs large in R terms (H4) |
| 14 | Overlapping labels | N/A; session/day trades do not overlap |
| 15 | Incorrect scaling | N/A |
| 16 | Feature-selection leakage | N/A; walk-forward selection isolated (VERIFIED) |
| 17 | Backtest execution assumptions | Fixed spread, gap fills, no swap (H2, M3) |
| 18 | Signal-to-order mapping bugs | Chart vs backtest mismatch (H3); paper instant fill (M2) |
| 19 | Regime instability | Likely (session first half negative; 2020-26 one gold regime) — INFERRED |
| 20 | Model complexity | N/A |
