# Recommended remediation plan (PROPOSED — nothing here is approved or started)

Ordered by evidence value. Every step needs your explicit approval (Rule 7). ML work is deliberately last.

## Phase 1 — data integrity and reproducibility (proposed first)
1. **Access:** give a session read-only access to production (connect the Supabase account that owns `ieocpcapgwusbojzrrxr`, or provide a checksummed export). Then re-run every stored XAUUSD run and compare with its stored result.
2. **Source control:** pull the full schema and all deployed Edge Functions into the repo (closes M4).
3. **Broker data:** connect the MT5 demo host (dry-run, no orders) to sync XAUUSD contract specs, swap rates and record tick/spread history. This is the single step that turns cost assumptions into evidence (H2).
4. **Dataset build:** UTC-standardised XAUUSD 15m/daily with raw preserved; gap and outlier report; DST-aware session labels; reconcile the two daily series (M1, M5, M6).
5. **Tests:** the Phase 1 data tests listed in the directive, added beside the existing 121 tests.

## Phase 2–3 — re-measure the existing candidates correctly
6. Re-express gold results in percent/ATR units with exposure-matched benchmarks (H1). Do **not** change the forward test's registered rule; any new variant is a new pre-registered hypothesis counted in the multiplicity total.
7. Fix stop-gap fills (M3) and the chart/backtest SMC mismatch (H3) before any new SMC test.
8. Primary-signal baseline report (rules only, real costs) — the directive's PRIMARY_SIGNAL_BASELINE.md.

## Phase 4–5 — only if a primary rule survives
9. Triple-barrier labels and meta-labelling (TAKE/SKIP) on that rule, purged walk-forward, regularised logistic baseline, locked holdout. Re-use `backtest.ts` harness and the ledger.

## Not recommended
- Starting with ML, deep learning or feature expansion.
- Changing the gold session forward test or reading it early as a decision.
- Any funded-account connection.

## Decisions needed before Phase 1
1. **Did you expect an existing ML model?** If yes, where is it?
2. **Database access:** can you connect the Supabase account for project `ieocpcapgwusbojzrrxr` to this environment (or export the tables listed in BACKTEST_REPRODUCTION_REPORT)?
3. **MT5 host:** may it be run on the demo account in dry-run mode to record specs, swaps and spreads?
4. **Risk policy for research:** keep 5% per trade, or evaluate at 0.5–1% on a notional account?
5. **Scope:** confirm XAUUSD-only for this project, leaving the FX/equity research and forward tests untouched.
