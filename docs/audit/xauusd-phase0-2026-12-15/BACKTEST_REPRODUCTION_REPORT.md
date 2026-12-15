# Backtest reproduction report

Commit `a19d560`. Section H of the directive asks to reproduce the latest training and backtest results without changing the project.

## Reproduction status: UNVERIFIED for every stored result

| What | Could it be re-run here? | Why |
|---|---|---|
| ML training / validation metrics (accuracy, precision, recall, F1, confusion matrix, log loss, Brier) | **N/A** | No model exists (ML_DIAGNOSTIC_REPORT) |
| SQL backtests (`smc_fib_backtest`, `run_batch4`, `run_batch6`, release continuation, gold forward) | **BLOCKED** | They run inside the production database, which this session cannot reach; the price bars live only there |
| `backtest-runner` walk-forward (real-yield / momentum) | **BLOCKED** | Pure engine is local, but its inputs (`market.price_closes`, `market.yield_observations`) are in the database; vendor APIs are not on the sandbox allowlist |
| Engine correctness | **VERIFIED** | `npm test`: 121/121 pass, incl. leakage, walk-forward isolation, holdout isolation, noise false-positive and planted-signal tests (`tests/backtest.test.mjs`) |
| MT5 host order logic | **VERIFIED** | `python3 -m unittest test_host_logic`: 14/14 pass |
| SQL test suites (`supabase/tests/*.sql`: risk gate, bridge, controls, paper ticket, auto risk) | **BLOCKED** | Need the database |

Note: running the Python tests rewrote two committed `.pyc` files; they were restored with `git checkout` so the tree is unchanged.

Even if the database were reachable, the stored runs were produced by deployed code; Rule 5 requires matching the deployed function
version to a commit. Most migrations and several functions are not in the repository, so a bit-exact link from stored run → source is
not possible for all runs (MEDIUM, ROOT_CAUSE_REGISTER M4).

## XAUUSD results as recorded by earlier sessions — UNVERIFIED (prior doc)

Source: `docs/platform-audit-2026-10.md`, `docs/research-audit-2026-10-13.md`. Copied, not recomputed. All are research runs (no ML);
there is no train/validation split in the ML sense — each is a single pre-registered evaluation with chronological halves and a holdout.

| Hypothesis | Sample | Trades / obs | Mean net | Other | Checks | Status |
|---|---|---|---|---|---|---|
| SMC + Fib v1, XAUUSD 15m | 2023-09 → 2026-10 | 36 | −0.83 R | — | — | Retired |
| US release continuation, XAUUSD | 2023-09 → 2026-10 | 71 | −0.97 USD/oz | t −0.43 | 3 of 8 | Retired |
| Asia+London session drift | 2020-01 → 2026-10 | 1,558 | +1.15 USD/oz | t 1.66, p 0.049 vs α 0.025; halves −0.37 / holdout +3.74; double cost +0.75; without best 5% −2.42; PF 1.16; Asia+London +1.55 vs US −0.68 gross, Welch p 0.009 | 5 of 9 | Retired; forward test from 2026-10-14, decision at 250 days |
| Session drift replication 2016-2020 | — | — | — | vendor history starts 2020-01-24 | — | Unrunnable |
| Daily 12-month momentum | 1989-12 → 2026-10 | 9,582 days | +0.27 USD/oz/day | t 1.49; buy-and-hold +0.39; short-signal days −0.15 | 5 of 9 | Retired |
| Real-yield walk-forward rules | — | — | — | "No out-of-sample evidence" | — | Retired (figures not in docs) |

Metrics the directive requests that were **never computed** for these runs: Sharpe/Sortino/Calmar per strategy (except the walk-forward
engine), maximum drawdown in account currency for gold rules, compounded vs non-compounded equity, monthly/yearly tables, exposure-matched
random-entry benchmark. Not fabricated here.

## Methodological observations on the recorded gold results (INFERRED from code + recorded numbers)

1. **Session drift is largely long-gold exposure until shown otherwise.** The rule is always long, 23:00→12:45, no stop, over a period of
   strong gold appreciation. Its own record shows net +1.15 = gross +1.55 − 0.40 cost USD/oz,
   and that the first half was negative. The comparison with the US session (Welch p 0.009) is the informative
   test; the comparison with zero is not. The missing benchmark is the same-days close-to-close drift per hour held, or equivalently the
   21:00–23:00 + US-session remainder.
2. **USD/oz units overweight the recent, higher-priced period.** The holdout (+3.74) being the strongest segment is partly a level effect.
   Returns in percent or in ATR units should be used.
3. **SMC gold had 36 trades** — far too few to conclude anything except that the mean was not positive.
4. **Daily momentum base case excludes financing**; with the 5%/yr stress it is worse. Gold longs on Exness carry a swap (not verified).

## What reproduction requires (PROPOSED for Phase 1)

Read-only database access for this session (or an export of `market.price_bars` XAUUSD 15m/daily, `market.price_closes`,
`market.yield_observations`, `intelligence.backtest_runs`, `intelligence.research_hypotheses`) with SHA-256 checksums. Then each stored run
can be re-executed against its stored `params` and compared to its stored result hash.
