# Data integrity report (XAUUSD)

Commit `a19d560`. The database could not be queried (BLOCKED, see AUDIT_REPORT). This report audits **how data is produced and consumed**
from source code (VERIFIED) and quotes stored-data facts from prior documents (UNVERIFIED (prior doc)). No data quality statistic below was
recomputed in this session.

## 1. Market data

| Item | Finding | Label |
|---|---|---|
| Provider (research) | Twelve Data `time_series`, symbol `XAU/USD`, `timezone=UTC` (`intraday-twelvedata/twelve.ts`, `index.ts`) | VERIFIED |
| Provider (older daily) | `market.price_closes`, read by `backtest-runner`; provider not identifiable from repo; series changes construction on 2013-03-27 (weekday 2-decimal closes before, 7-day long-decimal after) | PARTIAL (constant in `backtest-runner/index.ts:7-10`) |
| Price type | Vendor quotes treated as **mid**; no bid, no ask, `spread: null`, `volume: null` stored (`intraday-twelvedata/index.ts`, row build) | VERIFIED |
| Broker feed | None stored. `trading.broker_symbol_specs` empty until an MT5 host connects | VERIFIED code; state UNVERIFIED (prior doc) |
| Depth | 15m from 2020-01-24 (vendor limit), daily from 1988-12-23 | UNVERIFIED (prior doc) |
| Timestamp convention | Bar timestamp = bar **open**, UTC; daily rows stamped 00:00 UTC | VERIFIED (parser) |
| Forming bars | Never stored (both backfill and forward modes filter `ts + interval <= now`) | VERIFIED |
| Validation on ingest | Rows with non-finite or non-positive OHLC, or high < max(o,c,l), or low > min(o,c,h), are rejected and counted, never repaired | VERIFIED |
| Duplicates | Upsert on `(instrument_id, timeframe, ts)`; dedup by timestamp inside a response | VERIFIED |
| Weekend rows | Vendor returns weekend quotes for gold (daily from 2024, 15m some); not removed at ingest, filtered inside each research query by ISO weekday (and Friday ≥ 22:00 in SMC) | VERIFIED code |
| Gaps / missing bars | No gap table. SMC hourly aggregation skips hours with a missing 15m bar; session windows require their boundary bars (inner join) so a missing 23:00 or 12:45 bar silently drops the day | VERIFIED code; gap counts BLOCKED |
| Outliers / bad ticks | No detector. Prior doc: "for gold, a few suspect bars" | UNVERIFIED (prior doc) |
| Spreads | Fixed assumptions only: 0.40 USD/oz session/release tests, `p_spread` parameter in SMC, 2 bp in walk-forward | VERIFIED |
| Broker rollover / DST | Not modelled. Session windows are fixed UTC (23:00–12:45, 13:00–20:45) and do not move with London/New York DST | VERIFIED |
| Holidays | No holiday calendar; holidays appear as thin or missing bars | VERIFIED (absence) |
| Contract spec | Assumed 100 oz/lot, tick 0.01 in paper path, flagged `specs_assumed: true` | VERIFIED |

**Resemblance to execution environment: poor.** Research prices are a data vendor's composite mid; execution would be at Exness bid/ask
with variable spreads that widen around news and the daily rollover. No broker tick history exists to measure the gap. (INFERRED)

## 2. Fundamental data

| Input | Source / table | Availability handling | Revisions | Used by any XAUUSD rule? |
|---|---|---|---|---|
| US 10Y real yield (TIPS) | FRED via yield ingestion → `market.yield_observations.real_yield` | `metadata.available_at`, fallback ts + 2 days (`backtest-runner/index.ts:385-392`) | Market close, not revised | **Yes**: walk-forward real-yield rules |
| US 2Y/10Y nominal, JGBs | same | stored availability | not revised | No (USDJPY) |
| Fed funds / policy rates (8 banks) | `macro.policy_rate_observations` | `available_at` column | not revised | No |
| CPI, core CPI, unemployment | ALFRED vintages → `macro.alfred_vintage_observations` | promoted to scheduled release time; **not** flagged PIT-eligible (publication second not verified) | first release kept | No |
| Raw macro observations | `macro.provider_observations` | `point_in_time_ready` flag; regime engine ignores it and takes **latest revision** (`20261013040000_*`, `order by observation_revision desc`) | **Revised values used** | No — regime row says `point_in_time_safe: false` |
| VIX, GVZ, breakevens, broad dollar, credit spread | FRED → `market.reference_observations` | per-series lag (+1 day 14:00 UTC; H.10 dollar +8 days) | not revised | No |
| CFTC positioning | `macro.cot_observations` | report date + 6 days | — | No — **gold COT not ingested** (FX currencies only) |
| Gold ETF flows, central-bank gold purchases | — | — | — | Not available |
| Consensus / surprises | `macro.calendar_events` forward-only; paid-data tables empty | consensus at/after release rejected on import | — | Not available historically |
| FOMC dates & statements | `macro.fomc_meetings`, `macro.central_bank_documents` | scheduled dates, versioned texts | — | No gold rule uses them |

Assessment: the point-in-time design is **sound where it is used**. The fundamental inputs relevant to gold (real yields, dollar, breakevens,
VIX/GVZ) exist and are timestamped, but only the real yield enters a gold rule. Macroeconomic surprise research is impossible without
paid consensus history (correctly refused, not faked).

## 3. Fundamental strategy reconstruction (gold)

- The **only** gold fundamental logic in code is in `backtest-runner`: sign of the rolling z-score of the US 10Y real yield (windows
  63/126/252) or of its change (5/20/60 days), with a fixed prior that higher real yield → short gold (`signalSign = -1`). Walk-forward
  chooses among these six plus three price-momentum configs by trailing Sharpe. (VERIFIED)
- It is an **independent directional signal**, not a filter, feature, override or sizing input. No other component combines fundamentals
  and technicals. There is no fundamental bias feeding the SMC rule or the session rule. (VERIFIED)
- `compute_macro_regime` (growth × inflation × Fed phase) is a dashboard classification, not used by any rule. (VERIFIED)

## 4. Technical strategy reconstruction and lookahead review

| Rule | Logic (VERIFIED code) | Lookahead check | Issues |
|---|---|---|---|
| SMC + Fib v1 (`smc_fib_backtest`) | 1h BOS bias from closed hourly bars; 15m 3-bar confirmed swings; leg H-after-L (long) breaking prior H; limit at 61.8%, stop 76.4%, target nearest swing beyond entry; 8-bar expiry; fills 07–16 UTC; flat 20:45 | **Pass**: swing at i-k registered at i; hourly bias assigned at the closing 15m bar of the hour; order evaluated from the next bar | Gap through stop filled at stop − slip (optimistic); fixed spread; owner's "38.2/23.6" mapped to 61.8/76.4 retracement (interpretation, INFERRED correct) |
| SMC v2 | same, target at leg extreme | not re-read line by line | — |
| Release continuation | side = sign of the release 15m bar, entry its close, exit T+2h close | **Pass** (BLS schedule published in advance) | fixed cost |
| Asia+London session drift | long 23:00 (prev day) open → 12:45 bar close, no stop, 0.40 USD/oz | **Pass** (calendar rule) | Long-only, no stop; DST fixed UTC; P&L in USD/oz (see register H1) |
| Daily 12-month momentum | sign(close − close 252 rows earlier), hold next day; only bars retrieved after the day ended | **Pass** | Base case excludes financing (only the stress case charges 5%/yr) |
| Real-yield / momentum walk-forward | see §3 | **Pass** (as-of alignment, unit-tested) | Uses `price_closes` series with 2013 construction break if start < 2013 |
| Live chart (`src/smc.js`) | single-timeframe bias and legs on displayed candles, **including the forming candle** | **Repaints** | Not the backtested rule (register H3) |

Redundant/contradictory indicators: none of note — the rule set is small. Indicators computed on incomplete candles: only the live chart.

## 5. Problems found (summary; ranked in ROOT_CAUSE_REGISTER)

1. No bid/ask, spread or swap history; broker specs empty (H2).
2. USD/oz P&L units across large price-level changes (H1).
3. Fixed-UTC sessions without DST (M).
4. Missing boundary bars silently drop session days; no gap report (M).
5. Two unreconciled gold daily series, one with a construction break (M).
6. Regime engine uses revised macro data (flagged; LOW while display-only).
7. Weekend vendor quotes stored, removed per query rather than at source (LOW; a future query that forgets the filter would leak them).
