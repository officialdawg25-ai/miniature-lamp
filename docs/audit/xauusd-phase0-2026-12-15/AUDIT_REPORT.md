# XAUUSD Phase 0 forensic audit — summary report

Date: 2026-12-15. Repository commit audited: `a19d560f49b6f641231173007ce90b52c03b805a` (branch `main` = `claude/upbeat-cannon-i6julr` at audit start).
Scope: Phase 0 of the "XAUUSD Intelligent Trading System" directive. **Read-only.** No source, configuration, schema, model or trading state was changed.

Companion documents in this folder:
[ARCHITECTURE_MAP](ARCHITECTURE_MAP.md) · [DATA_INTEGRITY_REPORT](DATA_INTEGRITY_REPORT.md) · [ML_DIAGNOSTIC_REPORT](ML_DIAGNOSTIC_REPORT.md) ·
[BACKTEST_REPRODUCTION_REPORT](BACKTEST_REPRODUCTION_REPORT.md) · [ROOT_CAUSE_REGISTER](ROOT_CAUSE_REGISTER.md) · [RECOMMENDED_REMEDIATION_PLAN](RECOMMENDED_REMEDIATION_PLAN.md)

## Evidence labels

VERIFIED = confirmed in source code or by running code in this session. PARTIAL = some evidence, incomplete. INFERRED = reasoned from evidence.
PROPOSED = recommended change. BLOCKED = cannot be verified with the access available. Figures quoted from the repository's own earlier
audit documents (`docs/*.md`, written 2026-10-12/13) could not be re-run here and are marked **UNVERIFIED (prior doc)**.

## Access limitations (BLOCKED)

- **The production database is not reachable from this session.** The app is configured for Supabase project `ieocpcapgwusbojzrrxr`
  (`public/supabase-config.json`, `src/main.jsx:7`). The Supabase account connected to this session lists only one unrelated project
  ("Vybe", which has no `market`, `ml`, `intelligence` or `trading` schemas; one schema-count query confirmed this and nothing else was read).
  The sandbox network also does not allow `*.supabase.co` or the market-data vendor (`api.twelvedata.com`).
- Consequence: no row counts, no stored backtest runs, no price data and no SQL test suite (`supabase/tests/*.sql`) could be checked.
  Every database-state claim below is either derived from migration source or quoted from prior documents as UNVERIFIED.
- The repository does not contain the whole backend. A prior audit reported 125 applied migrations against 11 in the repository at that time
  (81 now) and 24 deployed Edge Functions against 6 (21 now) — UNVERIFIED (prior doc). At least two deployed producers referenced by the app
  are absent from the repository: whatever writes `intelligence.pair_scores`, and `market-data-ingestion` (VERIFIED: referenced, no source).

## Headline finding

**There is no machine-learning model in this system.** (VERIFIED in source; database state UNVERIFIED (prior doc).)

- No ML library, training script, feature pipeline, model artefact, inference call or prediction writer exists anywhere in the repository
  (search for sklearn, xgboost, lightgbm, torch, tensorflow, onnx, joblib, `.fit(`, `predict_proba`, `train_test_split`: zero hits).
- The only ML artefacts are four table names in a row-level-security migration
  (`supabase/migrations/20261012071430_restrict_open_read_policies_to_institutional_users.sql:7-10`: `ml.feature_definitions`,
  `ml.feature_values`, `ml.model_versions`, `ml.predictions`). Prior audit: 9 feature definitions, 0 feature values, 0 model versions,
  0 predictions — UNVERIFIED (prior doc, `docs/platform-audit-2026-10.md:21`).
- The app itself says so: the overview card reads "No model output yet" and describes `pair_scores` as a
  "price-only technical baseline score" (`src/main.jsx`, Intelligence brief panel).
- The language-model component (`news-intelligence`) classifies central-bank text; it has no access to strategy, risk or orders and waits
  on an API key (VERIFIED, `supabase/functions/news-intelligence/index.ts`). It is not a trading model.

The directive's premise — "the existing machine-learning component is failing to produce a reliable edge" — therefore does not match this
repository. The ML layer is not failing; it was never built, and earlier sessions deliberately did not build it because no validated
baseline strategy exists to filter (`docs/platform-audit-2026-10.md:143`: "ML models (no validated baseline exists to compare against)").

**Please confirm whether you expected an ML model to exist.** If one exists elsewhere (another repository, a notebook, a local machine,
an untracked Edge Function), Phase 0 needs access to it before any ML diagnosis is possible.

## Answers to the directive's five questions (as far as the evidence allows)

1. **Is the existing fundamental and technical strategy logically sound?**
   There is no single "existing strategy". There is a pre-registered research programme of about 31 hypotheses across FX, gold and
   equities (UNVERIFIED (prior doc)). For XAUUSD, six rule families were coded and tested (VERIFIED code): SMC + Fibonacci (2 variants),
   US-release continuation, Asia+London session drift, daily 12-month momentum, and a walk-forward real-yield/momentum selector. The
   rules are mechanically coherent and lookahead-safe as coded (see DATA_INTEGRITY_REPORT §4). The fundamental layer for gold is thin:
   one signal (US 10Y real yield level/change) plus display-only macro pages; no gold-specific macro bias feeds any rule.
2. **Is the ML model learning meaningful information?** Not applicable — no model exists.
3. **Does the combined system have a measurable edge?** On the recorded evidence, **no XAUUSD rule has passed its own pre-registered
   criteria** (UNVERIFIED (prior doc); the criteria and runners are VERIFIED in code). Best gold result: Asia+London session drift, 5 of
   9 checks, now in a forward test that decides at about 250 trading days (~2027-10).
4. **Can an advantage survive costs, regimes and independent testing?** No candidate exists to test. Two structural obstacles apply to
   any future gold candidate: (a) cost/sizing — 0.01 lot = 1 oz, so 1 USD per 1 USD move, against a 6 USD per-trade limit on a 120 USD
   demo account (VERIFIED migrations); (b) data — no broker bid/ask, no spread history, no swap history, 15-minute history only from
   2020-01-24 (VERIFIED code / UNVERIFIED (prior doc) for the date).
5. **Safest way forward?** Do **not** start ML work. Phase 1 should establish a broker-grade XAUUSD dataset (MT5 host → real spreads,
   contract specs, swaps) and fix the measurement issues listed in the root-cause register. ML is only meaningful once a primary rule
   with a positive, cost-adjusted out-of-sample expectancy exists; then meta-labelling (TAKE/SKIP) is the right first ML design.

## What is working (VERIFIED in code unless marked)

- Point-in-time discipline in the research code: as-of alignment by availability time (`backtest.ts:14-34`), confirmed-swing logic that
  waits `k` bars (`smc_fib_backtest`), closed-bar-only ingestion (`intraday-twelvedata/index.ts`), consensus rows observed at/after release
  rejected on import (`20261013470000_paid_data_contracts.sql`).
- Conservative intrabar rules in the SMC backtest: stop wins when stop and target are in one bar; no target on the fill bar.
- Pre-registration, single-confirmation-run guard, stored null results, multiplicity awareness (deflated Sharpe, Bonferroni noted).
- Walk-forward selection that provably never sees its test block (unit tests `tests/backtest.test.mjs:66-129`).
- Demo-only execution host that refuses live accounts, re-validates every order, dry-run by default (`execution-host/mt5_host.py:52-55`).
- Tests: `npm test` 121/121 pass; `execution-host` unit tests 14/14 pass (run in this session).

## What is broken or materially weak (details in ROOT_CAUSE_REGISTER)

- **C1 — No ML component exists** (directive premise mismatch).
- **H1 — Gold results are measured in USD/oz on a price whose level changed a lot over each sample** (roughly 2.5-fold over 2020-2026,
  INFERRED from the prior doc's "6 USD ≈ 0.15% of price"; about ten-fold since 1989), and the session-drift test is benchmarked against zero
  and against the US session, not against same-period buy-and-hold exposure. Long-only gold rules in 2020-2026 are confounded with the
  gold bull market.
- **H2 — No broker-grade price data**: vendor mid quotes, fixed assumed spread (0.40 USD/oz), no swap; broker specs table empty.
- **H3 — Live chart SMC annotation differs from the backtested rule** (single-timeframe bias vs 1-hour bias; forming candle included).
- **H4 — Risk policy of 5% per trade** on a 120 USD account; gold stops must be about 6 USD, inside normal 15-minute noise.
- **M-level**: paper fills instant at the entered price; fixed-UTC session windows ignore DST; stop gaps filled at the stop; incomplete
  backend in source control; macro regime uses revised data (correctly flagged not point-in-time).

## Uncertain (needs access or your input)

- Actual database contents, stored run results, and whether the forward tests are collecting data (BLOCKED).
- Whether an MT5 host has connected since 2026-10-13 (BLOCKED).
- Whether there is an ML model outside this repository (owner question).
- Whether XAUUSD-only is the intended scope: the platform is multi-instrument by design (owner question; Rule 2 says not to expand, and
  this audit has not).

## Recommended next step

STOP. Phase 0 is complete to the extent access allows. Decisions needed from you are listed at the end of
[RECOMMENDED_REMEDIATION_PLAN](RECOMMENDED_REMEDIATION_PLAN.md#decisions-needed-before-phase-1).
