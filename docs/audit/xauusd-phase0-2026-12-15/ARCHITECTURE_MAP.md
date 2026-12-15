# Architecture map (as built, XAUUSD view)

Commit `a19d560`. VERIFIED from source unless marked. "Not in repo" means referenced by tracked code but its source is not tracked.

## 1. Pipeline against the directive's reference flow

```
Directive stage                 What exists for XAUUSD                                             Status
-----------------------------   ----------------------------------------------------------------   -----------------------------
Raw market data                 Twelve Data 15m (from 2020-01-24) + daily (from 1988-12), mid      VERIFIED code; depth UNVERIFIED
                                quotes -> market.price_bars; older daily closes -> price_closes    (provider of price_closes: not in repo)
Data cleaning                   Parser drops malformed / high<low rows; forming bars never stored; VERIFIED
                                weekend rows filtered inside each research query
Fundamental data                FRED/ALFRED yields incl. US 10Y real, policy rates, CFTC TFF (FX), VERIFIED code
                                FRED reference series (VIX, GVZ, T10YIE, DTWEXBGS, DFF), FOMC dates,
                                BLS calendar, central-bank RSS; no gold ETF flows / CB purchases / gold COT
Technical indicators            Swings, BOS bias, Fib levels (SQL + src/smc.js); momentum; rollingZ VERIFIED
Feature engineering             Inside each rule; ml.feature_definitions (9 rows) unused             No feature store in use
Signal generation               Research-only SQL functions; nothing produces trading.trade_setups   VERIFIED (no producer in repo)
Label construction              None (no ML)                                                       —
Model training / prediction     None                                                               VERIFIED absent
Fund./tech./ML integration      None; generate_decision_records always "no_trade"                  VERIFIED
Risk management                 SQL risk gate + auto risk engine (5%/trade, 10% day, 20% week,      VERIFIED
                                30% DD kill switch, 300% margin floor)
Trade execution                 Paper (instant fill) + MT5 demo host (pull model, dry-run default)  VERIFIED code; connection BLOCKED
Monitoring                      pipeline health checks, broker reconciliation flags, audit events  VERIFIED code
Performance reporting           intelligence.backtest_runs, research ledger page                    VERIFIED code
```

## 2. System diagram

```
                       ┌──────────────── Supabase project ieocpcapgwusbojzrrxr (Postgres + pg_cron + Edge Functions) ───────────────┐
 Twelve Data ─────────►│ intraday-twelvedata (hourly fwd) ─► market.price_bars (15m, daily)                                         │
 Alpha Vantage ───────►│ fx-daily-refresh / market-data-ingestion* ─► market.price_bars (FX daily)                                  │
 FRED / ALFRED ───────►│ yield-ingestion, scheduled-refresh, alfred-vintage-ingestion, reference-series-ingestion                  │
                       │      ─► market.yield_observations, macro.alfred_vintage_observations, market.reference_observations       │
 BIS / CB sites ──────►│ policy-rate-ingestion, policy-rates-global ─► macro.policy_rate_observations ─► derive_policy_decisions   │
 CFTC ────────────────►│ cot-ingestion ─► macro.cot_observations (FX currencies only)                                               │
 Forex Factory ───────►│ calendar-ingestion ─► macro.calendar_events (forward only, no actuals)                                     │
 CB RSS ──────────────►│ news-ingestion ─► market.news_events ─► news-intelligence (Claude; needs key) ─► intelligence.news_analyses│
                       │                                                                                                            │
                       │ RESEARCH (SQL, service role only):                                                                         │
                       │   smc_fib_backtest(_v2), trades_release_continuation, gold_session_windows, gold_daily_tsmom_days,         │
                       │   trade_stats / judge_and_store ─► intelligence.backtest_runs ◄─ backtest-runner (TS walk-forward)          │
                       │   research_hypotheses + status history (pre-registration ledger)                                           │
                       │ DECISION: generate_decision_records ─► always no_trade (no validated strategy)                             │
                       │ CONTEXT ONLY: compute_macro_regime (rules_v1, not PIT), pair_scores (producer not in repo)                 │
                       │ TRADING: submit_paper_idea ─► evaluate_execution_risk ─► approve_and_fill_paper (instant fill)             │
                       │          refresh_risk_limits (auto risk engine) ; execution-host-api ◄──┐                                  │
                       └────────────────────────────────────────────────────────────────────────┼───────────────────────────────────┘
                                                                                                │ HTTPS pull, x-host-token
 React app (Cloudflare Workers) ─► data-health, live-candles, get_* RPCs                       ▼
   Live chart: src/smc.js currentLeg() on vendor candles      execution-host/mt5_host.py (Windows, MT5, DEMO only, SEND_DEMO_ORDERS=0 default)
```
`*` not in repo.

## 3. Module responsibilities (XAUUSD-relevant)

| Path | Responsibility |
|---|---|
| `supabase/functions/intraday-twelvedata/` | 15m and daily bar backfill and hourly forward ingestion; drops forming bars; `spread: null` |
| `supabase/functions/live-candles/` | Read-only vendor candles for the chart, flags forming last bar, 10 s cache |
| `supabase/functions/backtest-runner/backtest.ts` | Pure walk-forward engine (9 configs, expanding selection, 252-day holdout, block bootstrap, shift permutation, deflated Sharpe) |
| `supabase/functions/backtest-runner/index.ts` | Loads gold closes from `market.price_closes` and US 10Y real yield by availability; runs the engine |
| `supabase/migrations/20261012190000_*`, `..200000_*` | SMC + Fibonacci 15m backtests (v1 nearest-swing target, v2 leg-extreme target) |
| `supabase/migrations/20261013080000_*` | Event-study engine: release continuation, `trade_stats` |
| `supabase/migrations/20261013160000_*`, `..170000_*`, `..180000_*` | Gold session drift: windows, judge, replication runner, forward test + crons |
| `supabase/migrations/20261013200000_*` | Gold daily 12-month momentum |
| `supabase/migrations/20261013040000_*` | Rules-based US macro regime (display only, not PIT) |
| `supabase/migrations/20261012110000_*` | Decision records (always no_trade today) |
| `supabase/migrations/20261012080000_*` … `20261013150000_*` | Risk gate, paper dispatch, account controls, auto risk engine, broker state |
| `supabase/migrations/20261013050000_*` | Paper ticket: assumed contract specs (XAUUSD 100 oz/lot, tick 0.01), instant fill |
| `src/smc.js` | Chart annotation of SMC levels (not a signal) |
| `execution-host/` | MT5 demo bridge: spec sync, snapshot, deals, order re-validation |

## 4. Entry points, jobs, external services

- Edge Functions in repo: 21 (`supabase/functions/*`). Auth: user JWT + `institutional_access` allowlist, or `x-cron-secret` from Vault.
- pg_cron jobs defined in tracked migrations include: `intraday-forward-xauusd` (03 * * * 1-5), `gold-session-forward-monthly`,
  `daily-macro-regime` (07:40), `daily-decision-records` (07:30), `risk-engine-refresh` (15 min), reference/FX/COT/calendar/news refreshes.
- External: Twelve Data, Alpha Vantage, FRED/ALFRED, BIS, CFTC, Forex Factory feed, 8 central-bank RSS feeds, federalreserve.gov,
  Anthropic API (inactive), Exness MT5 (demo, not connected per prior doc).
- Frontend deploy: Cloudflare Workers (`wrangler.jsonc`, `.github/workflows/deploy.yml`).

## 5. Duplicated and conflicting implementations

| Item | Assessment |
|---|---|
| `backtest.ts`, `yields.ts`, `policy.ts`, `twelve.ts` copied across functions | Byte-identical (VERIFIED with `cmp`), guarded by `tests/shared-code.test.mjs`. Intentional; LOW risk |
| SMC rule: SQL backtest vs `src/smc.js` | **Conflict**: backtest takes bias from 1h BOS and legs from 15m; the chart takes both from whatever timeframe is displayed, and includes the forming bar (HIGH, see register H3) |
| `research.backtest_*` vs `intelligence.backtest_runs` | Duplicate storage; prior doc says the first is retired/empty (UNVERIFIED) |
| `macro_upsert_calendar_events` v1, `news_upsert_articles` v1 | Unused DB functions left in place (prior doc) |
| Gold daily: `market.price_closes` (backtest-runner) vs `market.price_bars` daily Twelve Data (momentum test) | Two different gold daily series used by different tests; not reconciled |
| Untracked backend (`pair_scores` producer, `market-data-ingestion`, most migrations) | Cannot be audited; reproducibility gap (MEDIUM) |
| Committed `execution-host/__pycache__/*.pyc` | Build artefacts in git; running tests dirties the tree (LOW) |
