# Banbury APS Optimizer

A parameter-driven Advanced Planning & Scheduling (APS) engine for Banbury compound mixing on three mixers (A/B/C), built from the supplied plant constraints, process routes, timing tables, and Banbury scheduling literature.

> **Status:** v2 research/industrial prototype on `research/optimizer-v2`. Small instances use a tighter SciPy/HiGHS MILP; large instances use a fast feasible scheduler followed by constraint-guided local search. Every returned schedule is independently validated. Large-instance results are operational heuristics and do **not** claim global optimality.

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
- Due dates and tardiness accounting.
- Baseline schedules, fixed jobs, freeze windows and rolling-horizon replanning.
- Exact MILP mode with SciPy/HiGHS.
- Gap-insertion multi-start scheduling for large cases.
- Constraint-guided insertion/relocation local search.
- Pair-swap post-optimization for escaping one-move local optima.
- Complexity-aware `auto` engine routing.
- Fail-fast input preflight checks.
- Independent post-solve validator.
- CSV/JSON operational outputs.
- Deterministic synthetic data generation and 42-day stress/backtest framework.
- Automated regression tests and GitHub Actions CI configuration.

## Solver architecture

`engine: auto` chooses the solve path using generated job count and estimated sequencing-arc complexity.

1. **Exact HiGHS MILP (v4)** — for smaller instances. The formulation models assignment, shift placement, start/end times, immediate-predecessor sequencing arcs, setup effects, precedence, aging, tardiness, makespan, fixed jobs and machine calendars. v4 propagates safe earliest/latest bounds through the technology DAG before building shift and sequence alternatives, reducing impossible choices without turning soft due dates into hard constraints.
2. **Fast feasible construction** — larger cases use a precedence-aware, downtime-aware gap-insertion scheduler with multiple restarts.
3. **Constraint-guided local improvement** — the incumbent can be improved with insertion/relocation moves and pair swaps. Every accepted move is reconstructed against precedence, aging, setup, downtime, release times, machine eligibility and frozen jobs.

Result semantics are explicit:

- `OPTIMAL` — exact HiGHS proof for the modeled instance.
- `HEURISTIC_FEASIBLE` — independently validated feasible schedule; no global-optimality claim.
- `HEURISTIC_LOCAL_IMPROVED` — validated heuristic incumbent improved by local search; still no global-optimality claim.

Every returned schedule is checked again by `validate_result(...)` independently of the construction/optimization path.

## Quick start

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python optimizer.py --plant plant.yaml --scenario examples/scenario_small.yaml --out outputs/small
```

### Linux / macOS

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python optimizer.py --plant plant.yaml --scenario examples/scenario_small.yaml --out outputs/small
```

### Exact solve with limits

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
- `summary.json` — status, objective, gap, solve time, utilization, service level, makespan, tardiness, warnings, validation summary.
- `validation.json` — independent constraint checks.

## Included benchmark cases

The repository contains hand-written small/stress cases plus a deterministic synthetic suite.

| Case | Jobs | Batches | Path | Result |
|---|---:|---:|---|---|
| `examples/scenario_small.yaml` | 14 | 238 | exact HiGHS | validated exact benchmark |
| `examples/scenario_stress.yaml` | 52 | 1739 | hybrid/local-search | validated large-instance benchmark |
| synthetic suite | 42 planning days | variable | generated stress regimes | reproducible regression/backtest workload |

Previous development work on the large stress case improved the operational objective from about `316,486` to `215,981` through gap insertion + local search + pair swap while retaining zero unscheduled batches, zero tardiness and zero validator errors. These are development benchmark figures, not a production SLA.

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

See [`docs/SYNTHETIC_BACKTESTING.md`](docs/SYNTHETIC_BACKTESTING.md) for methodology, assumptions, results and acceptance gates.

## Parameterization

The model is intentionally split into two layers:

- `plant.yaml` = relatively stable plant/process policy: compounds, machine times, routes, setup rules, eligibility, limits, objective weights.
- `scenario_*.yaml` = day/shift state: demand, inventory, product priority, due dates, releases, shifts, downtime, emergency switches, baseline/freeze state, fixed jobs, solver limits.

See [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md).

## Important unresolved plant-data questions

Several supplied sources conflict or leave values unspecified. They are **not silently guessed**. The current defaults and every known ambiguity are documented in [`docs/DATA_ISSUES.md`](docs/DATA_ISSUES.md), including:

- 20 vs 30 batch cap for CIKUX/DIKUX.
- Whether mixer B may routinely produce all Master families or only the explicitly named ones.
- Missing C-line timing for some line-rework compounds.
- Exact interpretation of the BHLVX ratios.
- The stated 30% line-rework rule versus a conflicting numerical example.
- Freeze/replanning semantics that require a real baseline plan and WIP feed.

## Repository map

```text
.
├── optimizer.py                 # CLI + public compatibility facade
├── banbury_aps/
│   ├── core.py                  # jobs, routes, inventory netting, plant policy
│   ├── exact.py                 # exact-engine wrapper
│   ├── milp_v4.py               # current HiGHS formulation
│   ├── heuristic.py             # gap-insertion multi-start scheduler
│   ├── local_search.py          # insertion/relocation local search
│   ├── swap_search.py           # pair-swap neighborhood
│   ├── preprocess.py            # downtime/freeze/shared-inventory preprocessing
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
│   ├── README.md
│   ├── reference_manifest_42d.json
│   ├── reference_scenarios/
│   └── reference_*_legacy_compat.*
├── tests/
│   ├── test_optimizer.py
│   ├── test_synthetic.py
│   └── ...
├── docs/
│   ├── OPTIMIZER_V2.md
│   ├── SYNTHETIC_BACKTESTING.md
│   ├── DATA_REQUIREMENTS_FA.md
│   ├── DATA_ISSUES.md
│   └── ...
└── .github/workflows/ci.yml
```

## Data required from the plant

The repository includes a field-level acquisition plan in [`docs/DATA_REQUIREMENTS_FA.md`](docs/DATA_REQUIREMENTS_FA.md). It separates P0/P1/P2 inputs and specifies units, update frequency, source owner, model mapping, historical backtest requirements, and unresolved values requiring plant confirmation. The most important missing operational feeds remain real demand/due times, usable inventory with aging/QC status, material/weighing readiness, mixer calendars/downtime, and the live baseline/WIP schedule.

See [`docs/DEPLOYMENT_CHECKLIST.md`](docs/DEPLOYMENT_CHECKLIST.md) for the release gate before generated schedules are used operationally.

## Validation before operational use

Synthetic tests are a development gate only. Before production deployment, replace fallback values with confirmed plant values, connect real inventory/material readiness/baseline-plan data, replay at least 4–8 weeks of historical operation, compare against actual planner decisions, and define accepted KPI tolerances with operations. A mathematically feasible schedule is not automatically a safe production schedule if source data are incomplete.

## Documentation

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
