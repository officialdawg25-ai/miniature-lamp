# Phase 1 status — broker market-data recording (started 2026-12-15)

Approved by the owner: "start Phase 1 with the MT5 dry-run".

## Done

- **Read-only recorder** `execution-host/record_market_data.py` (+ pure logic `recorder_logic.py`, launcher `record_windows.ps1`).
  Separate from the execution bridge, which is unchanged. It calls no order functions, makes no network calls of its own, needs no
  platform registration, refuses non-demo accounts, and writes local files only. Enforced by a test that fails if order or network
  calls appear in the recorder source.
- **Tests**: `execution-host/test_recorder_logic.py`, 15 tests incl. an end-to-end run against a fake MT5 terminal (offset measurement,
  UTC conversion, day-boundary de-duplication, daily-break detection across server midnight, spread percentiles, checksum, privacy:
  no login number, name or local path in the manifest, non-demo refusal). CI now runs them with the host tests. All 29 Python and
  121 JS tests pass.

## Blocked on the owner

1. **Run the recorder** on the Windows PC with MT5 logged in to the Exness demo account, on a weekday while gold trades:
   `.\record_windows.ps1` in `execution-host`. Then send `manifest.json` (small; summaries only). No Windows machine is attached to this
   cloud session, so it cannot be run from here.
2. Database access (Phase 0 question 2) — still needed to reproduce stored runs and to compare vendor bars with broker bars.
3. Phase 0 questions 1, 4 and 5 remain open (existing ML model, research risk level, XAUUSD-only scope).

## What the recording answers (once run)

| Question | Where in manifest.json |
|---|---|
| Real XAUUSD contract size, tick value, minimum lot, step | `symbol_terms` |
| Overnight financing (swap) on long and short gold | `symbol_terms.swap_long / swap_short / swap_mode / swap_rollover3days` |
| Margin for 0.01 lot at current price | `margin_0_01_lot_at_ask` |
| Broker server clock vs UTC | `time_convention.server_offset` |
| Whether the server clock shifts with daylight saving | `ticks.daily_break.break_start_hour_counts_server` (one hour = fixed; two = shifts) |
| Spread by UTC hour (median, p90, p99, max) | `ticks.spread_by_hour` (ticks), `m1.bar_spread_by_hour` (longer, coarser) |
| Data defects | `ticks.quality`, `m1.quality` (invalid prices, negative spreads, ordering, duplicates, gaps) |

This directly replaces the 0.40 USD/oz fixed-cost assumption and the "specs assumed" flag (register H2).

## Data dictionary (recorder output, `mt5-recorder-v1`)

`ticks/XAUUSD<suffix>_<server-date>.csv.gz`, one row per tick:

| Column | Meaning |
|---|---|
| `server_time_msc` | Tick time in ms, broker server clock written as an epoch value (raw MT5 `time_msc`) |
| `utc_time_msc` | `server_time_msc − offset×1000`; empty when no offset could be measured; exact only in the season the offset was measured |
| `bid`, `ask` | Broker quotes |
| `spread_points` | `round((ask − bid) / point)`; empty for an invalid quote |
| `flags` | MT5 tick flags (which fields changed) |

`m1/XAUUSD<suffix>_<YYYY-MM>.csv.gz`, one row per minute bar:

| Column | Meaning |
|---|---|
| `server_time` | Bar open, epoch seconds on the server clock |
| `utc_time` | `server_time − offset` (same caveat) |
| `open`, `high`, `low`, `close` | Bar prices as MT5 reports them (bid-based on most MT5 brokers; to be confirmed against ticks) |
| `tick_volume`, `real_volume` | MT5 volumes (gold CFD real volume is normally 0) |
| `spread_points` | Broker-reported bar spread (definition broker dependent; ticks are authoritative) |

## Next Phase 1 steps after the manifest arrives (no further approval needed unless they change strategy)

1. DATA_QUALITY_REPORT from the manifest: real costs by session, financing per night, offset and DST behaviour.
2. Recompute the cost assumptions in the gold session and SMC tests from measured spreads — as a documented sensitivity, not by editing
   registered runs.
3. With database access: align broker M1 with the Twelve Data 15m bars (after the UTC fix) and report the mid-vs-broker difference.
