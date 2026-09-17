# Synthetic benchmark assets

This folder contains reproducible development data for the Banbury APS optimizer.

- `reference_manifest_42d.json` — metadata for the frozen 42-day suite, seed 1405.
- `reference_scenarios/` — one committed scenario for each stress regime.
- `reference_results_legacy_compat.json` — aggregate results from the archived-v1 compatibility run.
- `reference_daily_results_legacy_compat.csv` — per-day baseline vs optimized metrics.
- `reference_replan_results_legacy_compat.csv` — disruption/freeze replay results on the archived compatibility runner.

The `legacy_compat` result files are **not current-v2 production benchmarks**. They are frozen regression evidence and are deliberately named to prevent that confusion.

Regenerate the complete 42-day YAML suite with:

```bash
python scripts/generate_synthetic_suite.py --out synthetic/generated --days 42 --seed 1405
```

Run the current solver against it with:

```bash
python scripts/run_synthetic_backtest.py --suite synthetic/generated --out synthetic/results --replan-every 7
```

Documentation:

- English methodology: [`../docs/SYNTHETIC_BACKTESTING.md`](../docs/SYNTHETIC_BACKTESTING.md)
- مستند کامل فارسی: [`../docs/SYNTHETIC_BACKTESTING_FA.md`](../docs/SYNTHETIC_BACKTESTING_FA.md)
