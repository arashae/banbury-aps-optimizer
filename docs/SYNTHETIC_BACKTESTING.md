# Synthetic Backtesting and Stress-Testing

## Purpose

This repository includes a deterministic synthetic-data suite for testing the Banbury APS model before plant historical data are available. The suite is **not a substitute for factory backtesting**. Its purpose is to:

1. exercise the model under varied demand/capacity conditions;
2. detect feasibility and replanning regressions;
3. compare search quality under a reproducible workload;
4. create stable benchmark inputs for future solver revisions;
5. make failures inspectable instead of relying on a single hand-written scenario.

All synthetic data are generated from the existing plant routes and scenario schema. No synthetic result should be interpreted as evidence of real factory savings.

---

## Reference suite

The frozen reference suite uses:

- generator seed: `1405`;
- 42 planning days;
- 72-hour rolling horizon per scenario (`259200 s`);
- three mixers: A/B/C;
- 9 nominal production windows per mixer over the horizon;
- 13 route-based product families from the supplied plant model;
- 6 stress regimes, each appearing exactly 7 times.

The generator is deterministic. The same seed and day index must reproduce the same scenario.

### Regimes

| Regime | What changes | Main failure mode being tested |
|---|---|---|
| `normal` | 55–82% of the stress reference demand, moderate random variation | ordinary routing/aging/sequencing |
| `peak` | 95–118% load and reduced inventory relief | capacity, unmet demand, bottleneck allocation |
| `downtime` | 1.5–4 h outage on one mixer inside a production shift | effective calendars, rerouting, bottleneck recovery |
| `tight_due` | due times typically 34–48 h | tardiness and critical-route prioritization |
| `shared_inventory` | HTU/ILU/IRU active together with scarce BHLVX | priority/due-aware allocation of shared intermediate stock |
| `material_delay` | two key compounds released 2–10 h late | material readiness, precedence, schedule recovery |

The demand generator starts from the project stress vector and applies regime-specific load plus deterministic random variation. It does not attempt to imitate an empirically estimated demand distribution; real distributions must be fitted after historical data are obtained.

---

## Synthetic scenario fields

Every generated scenario contains the same operational fields expected by the v2 solver:

- `demand_by_product`
- `due_by_product_sec`
- `product_priority`
- `usable_inventory`
- `release_by_compound_sec`
- `machine_downtime`
- `shifts`
- `fixed_jobs`
- `baseline_schedule`
- `freeze_until_sec`
- solver controls for exact/hybrid selection and local search

A `synthetic_meta` block records the seed, day index and stress regime. The optimizer is expected to ignore this metadata operationally.

---

## Search-quality benchmark design

The backtest runner evaluates two planning policies on the **same scenario**.

### Baseline policy

A deliberately lightweight computational baseline:

- heuristic engine;
- one restart;
- no local-search stage;
- no pair-swap stage.

This baseline is **not a representation of a human Banbury planner**.

### Optimized policy

The standard repository path:

- `engine: auto`;
- at least 40 heuristic restarts on large cases;
- current v2 environments may add gap insertion, constraint-guided local search and pair-swap post-optimization;
- exact HiGHS remains available for smaller cases selected by the complexity gate.

The comparison therefore measures the value of additional search/optimization effort. It must not be presented as a measured improvement over the plant's current planning process.

---

## Development reference run

A 42-day reference run was executed locally using the archived v1 solver plus a compatibility layer that materializes the v2 downtime calendar and priority/due product ordering before invoking the older engine. This run is preserved only as a **reproducible development reference** while hosted CI for the private repository is unavailable.

Because the archived runner does not contain the new v2 local-search/pair-swap implementation, these figures are conservative with respect to the current large-instance search pipeline and must not be relabeled as v2 production benchmarks.

### Overall results

| Metric | Single-start baseline | Multi-start optimized | Change |
|---|---:|---:|---:|
| Valid schedules | 42 / 42 | 42 / 42 | both fully valid |
| Days with lower objective | — | 41 / 42 | 97.62% |
| Mean objective | 10,910,210 | 2,686,811 | -8,223,399 |
| Mean objective improvement | — | **30.50%** | median 22.61% |
| Total unscheduled batches | 32 | 2 | **-30 batches** |
| Mean service level | 99.9577% | 99.9976% | +0.0399 pp |
| Mean tardiness | 148,557 s | 95,807 s | **-52,751 s/day** |
| Mean makespan | 197,102 s | 189,427 s | **-7,675 s/day** |
| Mean sequence setup | 5,890 s | 5,934 s | +44 s/day |
| Mean wall time | 0.0026 s | 0.0764 s | ~29.6x, still sub-second in the archived runner |

The objective is strongly dominated by the configured `unmet_batch` penalty (`10,000,000` per batch). Objective percentages should always be read together with service, tardiness, makespan and setup components.

One peak case tied the baseline (`day_038_peak.yaml`); none of the 42 optimized runs had a worse composite score in this reference run.

### Results by regime

| Regime | Mean objective improvement | Baseline mean tardiness | Optimized mean tardiness | Notes |
|---|---:|---:|---:|---|
| normal | 20.97% | 4,801 s | 0 s | all seven optimized days on time |
| peak | 40.12% | 301,362 s | 215,702 s | largest gains driven by service/unmet penalty on difficult days |
| downtime | 29.76% | 13,320 s | 4,880 s | effective-calendar stress |
| tight_due | 33.93% | 491,958 s | 307,269 s | intentionally hard due-date stress |
| shared_inventory | 32.61% | 37,046 s | 15,887 s | BHLVX competition active |
| material_delay | 25.63% | 42,857 s | 31,103 s | delayed material release |

Reference files:

- `synthetic/reference_results_legacy_compat.json`
- `synthetic/reference_daily_results_legacy_compat.csv`
- `synthetic/reference_replan_results_legacy_compat.csv`

---

## Replanning regression

The runner also creates a disruption replay every seventh day:

1. solve the original scenario;
2. convert early work into a baseline/freeze region;
3. inject an unexpected 3-hour outage after the freeze point on the most loaded mixer;
4. re-solve and validate;
5. count frozen jobs that remain on their original machine/start.

The archived v1 compatibility run produced 6/6 valid replans but preserved every frozen job in only 1/6 cases. This is **expected negative evidence**: the old append-only heuristic did not correctly support fixed/frozen work. That behavior motivated the v2 gap-insertion/freeze changes.

For the current v2 branch the acceptance condition is stricter:

- 100% validation success;
- every frozen job preserved exactly;
- no operation overlapping the injected outage;
- mandatory work either scheduled or explicitly reported as unscheduled/infeasible;
- no silent relaxation of freeze constraints.

The synthetic replan cases are therefore regression tests for the v2 fix, not a successful v1 benchmark.

---

## Commands

Generate the 42-day suite:

```bash
python scripts/generate_synthetic_suite.py \
  --out synthetic/generated \
  --days 42 \
  --seed 1405
```

Run the backtest on the current repository solver:

```bash
python scripts/run_synthetic_backtest.py \
  --plant plant.yaml \
  --suite synthetic/generated \
  --out synthetic/results \
  --replan-every 7
```

For development only, when replaying the suite against the archived monolithic v1 solver:

```bash
python scripts/run_synthetic_backtest.py \
  --plant plant.yaml \
  --suite synthetic/generated \
  --out synthetic/results_legacy \
  --replan-every 7 \
  --legacy-compat
```

`--legacy-compat` must never be used to claim current v2 performance. It exists only to reproduce the historical reference numbers above.

---

## Regression tests

`tests/test_synthetic.py` checks:

1. deterministic generation from seed/day;
2. complete coverage of all six regimes;
3. nonnegative demand and valid time ranges;
4. shared-inventory scenarios actually activate competing BHLVX routes;
5. several generated scenarios solve and pass the independent validator.

The synthetic suite complements the fixed-job, downtime, shared-inventory and time-bound tests; it does not replace them.

---

## Acceptance criteria before real pilot use

Synthetic performance is only a development gate. Production readiness still requires historical replay using real plant data.

Minimum historical backtest package:

- 4–8 weeks of actual daily demand and due times;
- actual usable inventory by aging/QC state;
- material/weighing readiness timestamps;
- actual mixer downtime/maintenance;
- actual WIP and baseline schedules;
- planner overrides and manual constraints;
- realized start/end times and production quantities.

Required comparisons should include service level, unmet batches, tardiness, setup/cleaning, utilization, makespan, replanning changes, solve time, planner overrides and validator failures.

Only historical/plant evidence can support claims about operational savings.

---

## Known limitations

- demand is perturbation-based, not statistically fitted from plant history;
- machine failures are simple interval outages, not reliability-process simulations;
- inventory values do not model lot-age distributions, QC holds or expiry at unit level;
- no stochastic yield/scrap process is generated;
- downstream consumption is represented through the existing route/due model rather than a full downstream plant simulator;
- no human planner behavior is simulated;
- objective weights are repository defaults and may not reflect business economics.

These limitations are intentional and documented so synthetic results are not overinterpreted.
