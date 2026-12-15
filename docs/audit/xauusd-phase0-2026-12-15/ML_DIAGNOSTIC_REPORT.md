# ML diagnostic report

Commit `a19d560`. Section F of the directive asks for the current model's architecture, target, labels, horizon, features, class balance,
sample size, hyperparameters, regularisation, scaling, feature selection, calibration, thresholds, persistence and retraining schedule.

## Finding: there is no model to diagnose (VERIFIED in source)

| Directive item | Finding |
|---|---|
| Model architecture | None |
| Training process / script | None in repo. No ML library in `package.json` or `execution-host/requirements.txt` |
| Prediction target / labels / horizon | None |
| Features | `ml.feature_definitions` table exists (9 rows per prior doc, UNVERIFIED); `ml.feature_values` empty (prior doc); no code writes either |
| Class distribution, sample size | N/A |
| Hyperparameters, regularisation, scaling, feature selection, calibration, thresholds | N/A |
| Persistence | `ml.model_versions` table exists, 0 rows (prior doc, UNVERIFIED); no writer in repo |
| Predictions | `ml.predictions` 0 rows (prior doc, UNVERIFIED); no writer in repo; app shows "No model output yet" |
| Retraining schedule | None (no cron job references `ml.*`) |
| Leakage from transforms fitted before splitting | N/A — nothing is fitted |

Search performed: `sklearn|scikit|xgboost|lightgbm|catboost|tensorflow|torch|keras|onnx|logistic|random.?forest|gradient.?boost|predict_proba|.fit(|model.pkl|joblib|train_test_split|neural`
across `*.ts, *.py, *.js, *.jsx, *.sql, *.md, *.txt`: **0 hits**. The only `ml.` references are four RLS policy lines in
`supabase/migrations/20261012071430_restrict_open_read_policies_to_institutional_users.sql:7-10`.

Things that could be mistaken for ML:

- `intelligence.pair_scores` — described in the UI as a "price-only technical baseline score"; its producer is not in the repository,
  so its method cannot be audited (BLOCKED). Prior doc: 11 rows from 2026-10-08, "no ML probability".
- `intelligence.regime_states` — rules_v1 thresholds, `probability` and `confidence` deliberately null.
- `news-intelligence` — an LLM text classifier for central-bank news with excerpt verification; isolated from decisions; inactive until
  `ANTHROPIC_API_KEY` is set.
- `backtest-runner` walk-forward "selection" — chooses among 9 fixed rules by trailing Sharpe. This is model selection over a tiny rule
  family, correctly done out of sample, but it is not machine learning.

## Would ML be appropriate now? (INFERRED)

Not yet. Reasons, each tied to evidence:

1. **No primary signal with positive net expectancy.** Every XAUUSD rule tested failed its pre-registered criteria (UNVERIFIED (prior doc)).
   Meta-labelling needs a primary rule whose trades are worth filtering; ML on top of a negative-expectancy rule (SMC: −0.83R mean over
   36 trades) can at best reduce trade count.
2. **Too few independent observations.** SMC gold produced 36 trades; release continuation 71; daily rules have thousands of days but few
   independent regimes. A 15m directional classifier over 2020-2026 would have ~170k bars but heavily autocorrelated labels; effective
   sample size would be far smaller.
3. **Cost model not established.** Without broker spreads and swaps, any label defined as "profitable after costs" is mis-specified.
4. **Data window short.** 15m gold history starts 2020-01-24 and spans largely one gold regime (strong uptrend), so a learned model would
   largely learn "be long".

## What an eventual ML design should look like (PROPOSED, needs approval later)

- Primary rule first (rules-only baseline with broker-grade costs), then a meta-label TAKE/SKIP classifier with triple-barrier labels,
  uniqueness weights, purged/embargoed walk-forward, fold-local scaling and calibration, and a regularised logistic baseline before any
  boosted trees — exactly the directive's Phases 2–5, but gated on Phase 1 producing a candidate.
- Re-use what exists: `backtest.ts` walk-forward harness and its leakage tests, `trade_stats` / `judge_and_store` for criteria, the
  pre-registration ledger for multiplicity accounting, the `ml.*` tables for persistence.
