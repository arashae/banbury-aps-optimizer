# Banbury APS Optimizer

A parameter-driven Advanced Planning & Scheduling (APS) engine for Banbury compound mixing on three mixers (A/B/C), built from the supplied plant constraints, process routes, timing tables, objective discussions, and Banbury scheduling literature.

> **Status:** v2 research/industrial prototype on `research/optimizer-v2`. Operational `auto` mode now uses a strict hierarchical demand-service policy; the current HiGHS MILP v4 remains an exact benchmark for the legacy scalar objective. Large-instance results are validated operational heuristics and do **not** claim global optimality.

## Why this repository exists

The Banbury planning problem is not a plain job-shop problem. It combines machine eligibility, multi-stage routes, aging delays, priority-size limits, sequence-dependent cleaning, rework caps, emergency routing, shift/downtime calendars, material release, inventory netting, shared intermediate inventory, due dates, rolling-horizon replanning, and schedule-freeze constraints. This repository turns those rules into a reproducible Python model where plant assumptions are explicit and editable instead of hidden in code.

## What is implemented

- Three Banbury mixers: `A`, `B`, `C`.
- Product routes and stage coefficients.
- Per-compound, per-machine processing times.
- Machine eligibility and explicit overrides.
- Shift calendars with downtime subtraction.
- Multi-stage precedence and aging delays.
- Maximum batches per priority and automatic lot splitting.
- Special 120-minute separation rule for selected Final compounds.
- Sequence-dependent cleaning/setup logic.
- Line/process rework restrictions and emergency routing switches.
- Usable-inventory netting.
- Priority/due-aware allocation of shared intermediate inventory.
- Material/weighing release times and blocked compounds.
- Daily demand, due dates and tardiness accounting.
- Baseline schedules, fixed jobs, freeze windows and rolling-horizon replanning.
- Strict operational objective hierarchy: final-service shortage → shortage balance → tardiness → capacity/soft-policy/stability/setup terms.
- Optional 420/440/460/480-minute shift-extension policy with explicit tier accounting.
- Exact MILP mode with SciPy/HiGHS v4 for the legacy scalar objective.
- Gap-insertion multi-start scheduling for large/operational cases.
- Constraint-guided insertion/relocation local search.
- Pair-swap post-optimization for escaping one-move local optima.
- Complexity-aware engine routing.
- Fail-fast input preflight checks and a fail-fast guard against physically unsafe coverage/surplus modeling.
- Independent post-solve validator.
- CSV/JSON operational outputs.
- Deterministic synthetic data generation and 42-day stress/backtest framework.
- Automated regression tests and GitHub Actions CI configuration.

## Operational objective semantics

The previous weighted scalar objective remains available for frozen exact benchmarks, but it is no longer the default operational policy.

`objective_mode: hierarchical_v2` compares candidate schedules lexicographically in this order:

1. hard feasibility;
2. total demand-facing shortage (routed Final only, so upstream stages are not double-counted);
3. maximum normalized shortage ratio across demanded products;
4. tardiness;
5. shift-extension tier cost;
6. emergency/soft-policy usage;
7. replanning stability;
8. setup/cleaning;
9. makespan.

A lower-priority term can never compensate a worse shortage/fairness term. See [`docs/OBJECTIVE_POLICY_V22.md`](docs/OBJECTIVE_POLICY_V22.md) for the full source-to-model audit.

## Solver architecture

`engine: auto` first prepares a common operational scenario: shared-stock allocation order, optional capacity extension, downtime subtraction, baseline/freeze semantics and preflight validation.

1. **Operational hierarchical path** — with `objective_mode: hierarchical_v2` (the template default), `auto` uses diverse gap-insertion candidates and selects them with the strict objective key, then accepts local-search/pair-swap changes only when that key does not worsen.
2. **Exact HiGHS MILP v4** — available directly with `engine: milp` and used automatically for frozen legacy-compatible benchmarks. v4 propagates safe earliest/latest bounds through the technology DAG before building shift and sequence alternatives.
3. **Legacy hybrid path** — retained for reproducibility of the earlier stress benchmark when `objective_mode: legacy_weighted` is set.

Important: `OPTIMAL` from MILP v4 means exact optimality for the legacy scalar formulation. It does **not** yet prove optimality for `hierarchical_v2`. The planned exact follow-up is staged lexicographic MILP v5.

Result semantics:

- `OPTIMAL` — exact HiGHS proof for the objective implemented by the exact model.
- `HEURISTIC_FEASIBLE` — independently validated feasible schedule; no global-optimality claim.
- `HEURISTIC_LOCAL_IMPROVED` — validated heuristic incumbent improved by local search; still no global-optimality claim.

Every returned schedule is checked again by `validate_result(...)` independently of the construction/optimization path.

## Demand, coverage and shift length

Current scope is **daily demand**, not per-shift demand. Selecting 440/460/480 minutes changes available capacity; it does not create an intermediate shift-demand checkpoint.

The supplied discussion also considers rewarding production above demand up to a coverage target. That is not enabled yet. `coverage_policy.enabled: true` deliberately fails fast because surplus production must generate the whole upstream route, aging and inventory flow consistently; simply scheduling extra Final batches would be physically wrong.

## Quick start

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python optimizer.py --plant plant.yaml --scenario scenario_template.yaml --out outputs/current
```

### Linux / macOS

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python optimizer.py --plant plant.yaml --scenario scenario_template.yaml --out outputs/current
```

### Frozen exact benchmark

```bash
python optimizer.py \
  --plant plant.yaml \
  --scenario examples/scenario_small.yaml \
  --out outputs/small \
  --time-limit 120 \
  --mip-gap 0.02
```

## Output files

Each run writes:

- `schedule.csv` — machine schedule, compound, product, stage, batches, start/end, aging-ready time, due time, tardiness.
- `unscheduled.csv` — unmet jobs/batches if capacity or policy makes full service impossible.
- `summary.json` — engine-native objective plus `policy_objective` KPIs, solve time, utilization, service/fairness metrics, shift-extension usage, makespan, tardiness and warnings.
- `validation.json` — independent constraint checks.

## Included benchmark cases

The repository contains frozen hand-written benchmarks plus a deterministic synthetic suite.

| Case | Jobs | Batches | Objective/path | Purpose |
|---|---:|---:|---|---|
| `examples/scenario_small.yaml` | 14 | 238 | legacy scalar / exact HiGHS | preserve exact MILP regression |
| `examples/scenario_stress.yaml` | 52 | 1739 | legacy scalar / hybrid-local | preserve earlier large-instance benchmark |
| `scenario_template.yaml` | variable | variable | hierarchical_v2 | current operational policy |
| synthetic suite | 42 planning days | variable | generated stress regimes | reproducible regression/backtest workload |

Previous development work on the frozen large stress case improved the legacy operational score from about `316,486` to `215,981` through gap insertion + local search + pair swap while retaining zero unscheduled batches, zero tardiness and zero validator errors. These are development benchmark figures, not a production SLA and not a benchmark of the new hierarchy.

## Synthetic backtesting

A deterministic 42-day suite is generated with seed `1405`. It cycles through six regimes:

- normal load;
- peak demand;
- machine downtime;
- tight due dates;
- shared BHLVX inventory competition;
- material-release delays.

The archived compatibility reference run produced 42/42 valid baseline schedules and 42/42 valid optimized schedules; the deeper-search policy had a lower composite score on 41/42 days, with mean score improvement of about 30.5%. Because that frozen reference was executed on the archived v1 runner, it is explicitly labeled `legacy_compat` and must **not** be presented as current-v2 or factory performance.

Generate and run the current suite with:

```bash
python scripts/generate_synthetic_suite.py --out synthetic/generated --days 42 --seed 1405
python scripts/run_synthetic_backtest.py --suite synthetic/generated --out synthetic/results --replan-every 7
```

See [`docs/SYNTHETIC_BACKTESTING.md`](docs/SYNTHETIC_BACKTESTING.md).

## Parameterization

The model is intentionally split into two layers:

- `plant.yaml` = relatively stable plant/process policy: compounds, machine times, routes, setup rules, eligibility, limits and legacy exact-objective weights.
- `scenario_*.yaml` = day/shift state and operational policy: demand, inventory, product priority, due dates, releases, shifts, extension tiers, downtime, objective mode, emergency switches, baseline/freeze state, fixed jobs and solver limits.

See [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md).

## Important unresolved plant-data questions

Several supplied sources conflict or leave values unspecified. They are **not silently guessed**. The current defaults and every known ambiguity are documented in [`docs/DATA_ISSUES.md`](docs/DATA_ISSUES.md), including:

- 20 vs 30 batch cap for CIKUX/DIKUX.
- Whether mixer B may routinely produce all Master families or only the explicitly named ones.
- Missing C-line timing for some line-rework compounds.
- Exact interpretation of the BHLVX ratios.
- The stated 30% line-rework rule versus a conflicting numerical example.
- Numerical cost calibration for 440/460/480-minute shift extensions.
- Freeze/replanning semantics that require a real baseline plan and WIP feed.
- Route-safe coverage/surplus policy and target calibration.

## Repository map

```text
.
├── optimizer.py                 # CLI + auto/hybrid policy orchestration
├── banbury_aps/
│   ├── core.py                  # jobs, routes, inventory netting, plant policy
│   ├── api.py                   # common public operational preprocessing
│   ├── scenario_policy.py       # shared-stock order + operational scenario policy
│   ├── capacity_policy.py       # 420/440/460/480 capacity tiers
│   ├── objective_policy.py      # strict service/fairness objective audit/key
│   ├── exact.py                 # exact-engine wrapper
│   ├── milp_v4.py              # current HiGHS formulation
│   ├── heuristic.py             # gap-insertion multi-start scheduler
│   ├── local_search.py          # insertion/relocation local search
│   ├── swap_search.py           # pair-swap neighborhood
│   ├── preprocess.py            # downtime/freeze normalization
│   ├── preflight.py             # input validation
│   ├── time_bounds.py           # precedence-bound propagation
│   └── validation.py            # independent schedule validator
├── plant.yaml
├── scenario_template.yaml
├── examples/
│   ├── scenario_small.yaml
│   └── scenario_stress.yaml
├── scripts/
│   ├── generate_synthetic_suite.py
│   └── run_synthetic_backtest.py
├── synthetic/
├── tests/
└── docs/
```

## Data required from the plant

The repository includes a field-level acquisition plan in [`docs/DATA_REQUIREMENTS_FA.md`](docs/DATA_REQUIREMENTS_FA.md). The most important missing operational feeds remain real demand/due times, usable inventory with aging/QC status, material/weighing readiness, mixer calendars/downtime, live baseline/WIP, and calibrated operational costs/preferences.

See [`docs/DEPLOYMENT_CHECKLIST.md`](docs/DEPLOYMENT_CHECKLIST.md) for the release gate before generated schedules are used operationally.

## Validation before operational use

Synthetic tests are a development gate only. Before production deployment, replace fallback values with confirmed plant values, connect real inventory/material readiness/baseline-plan data, replay at least 4–8 weeks of historical operation, compare against actual planner decisions, and define accepted KPI tolerances with operations. A mathematically feasible schedule is not automatically a safe production schedule if source data are incomplete.

## Documentation

- [Objective policy v2.2](docs/OBJECTIVE_POLICY_V22.md)
- [Optimizer v2 design](docs/OPTIMIZER_V2.md)
- [Model and formulation](docs/MODEL.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Configuration reference](docs/CONFIGURATION.md)
- [Operations / runbook](docs/OPERATIONS.md)
- [Validation strategy](docs/VALIDATION.md)
- [Synthetic backtesting](docs/SYNTHETIC_BACKTESTING.md)
- [Benchmarks](docs/BENCHMARKS.md)
- [Plant data requirements (FA)](docs/DATA_REQUIREMENTS_FA.md)
- [Deployment & pilot checklist](docs/DEPLOYMENT_CHECKLIST.md)
- [Known data issues](docs/DATA_ISSUES.md)
- [Source traceability](docs/SOURCE_TRACEABILITY.md)
- [Literature basis](docs/LITERATURE.md)

## License

See [`LICENSE.md`](LICENSE.md). The current repository is treated as proprietary/internal unless the owner changes the license.
