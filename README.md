# Banbury APS Optimizer

A parameter-driven Advanced Planning & Scheduling (APS) engine for Banbury compound mixing on three mixers (A/B/C), built from the supplied plant constraints, process routes, timing tables, and Banbury scheduling literature.

> **Status:** v1.0 research/industrial prototype. Small instances can be solved to MILP optimality with HiGHS; large instances use a fast multi-start hybrid scheduler and are independently validated. The large-instance mode does **not** claim global optimality.

## Why this repository exists

The Banbury planning problem is not a plain job-shop problem. It combines machine eligibility, multi-stage routes, aging delays, priority-size limits, sequence-dependent cleaning, rework caps, emergency routing, shift calendars, material release, inventory netting, due dates, and replanning constraints. This repository turns those rules into a reproducible Python model where plant assumptions are explicit and editable instead of hidden in code.

## What is implemented

- Three Banbury mixers: `A`, `B`, `C`.
- Product routes and stage coefficients.
- Per-compound, per-machine processing times.
- Machine eligibility and explicit overrides.
- Shift / downtime calendars.
- Multi-stage precedence and aging delays.
- Maximum batches per priority and automatic lot splitting.
- Special 120-minute separation rule for selected Final compounds.
- Sequence-dependent cleaning/setup logic.
- Line/process rework restrictions and emergency routing switches.
- Usable-inventory netting.
- Material/weighing release times and blocked compounds.
- Due dates and tardiness accounting.
- Fixed jobs for replanning.
- Exact MILP mode with SciPy/HiGHS.
- Fast hybrid multi-start scheduling for large cases.
- Independent post-solve validator.
- CSV/JSON operational outputs.
- Automated tests and GitHub Actions CI.

## Solver architecture

`engine: auto` selects between two modes:

1. **Exact MILP / HiGHS** — used for smaller instances. It models assignment, shift placement, start/end times, immediate-predecessor sequencing arcs, setup effects, precedence, aging, tardiness, and makespan.
2. **Hybrid multi-start scheduler** — used for larger instances. It constructs feasible schedules using precedence-aware list scheduling, machine scoring, look-ahead gap filling, restarts, and sequence penalties. It is fast, but it does not claim optimality.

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

## Reproducible benchmark results

The included tests currently reproduce:

| Case | Jobs | Batches | Engine | Result | Unscheduled | Tardiness |
|---|---:|---:|---|---|---:|---:|
| `scenario_small.yaml` | 14 | 238 | HiGHS MILP | Optimal | 0 | 0 |
| `scenario_stress.yaml` | 52 | 1739 | Hybrid | Feasible, validated | 0 | 0 |

Typical development-machine runtimes were about 0.2 s for each included case. Runtime is hardware- and configuration-dependent; these numbers are not a guaranteed SLA.

## Parameterization

The model is intentionally split into two layers:

- `plant.yaml` = relatively stable plant/process policy: compounds, machine times, routes, setup rules, eligibility, limits, objective weights.
- `scenario_*.yaml` = day/shift state: demand, inventory, due dates, releases, shifts, downtime, emergency switches, fixed jobs, solver limits.

See [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md).

## Important unresolved plant-data questions

Several supplied sources conflict or leave values unspecified. They are **not silently guessed**. The current defaults and every known ambiguity are documented in [`docs/DATA_ISSUES.md`](docs/DATA_ISSUES.md), including:

- 20 vs 30 batch cap for CIKUX/DIKUX.
- Whether mixer B may routinely produce all Master families or only the explicitly named ones.
- Missing C-line timing for some line-rework compounds.
- Exact interpretation of the BHLVX ratios.
- The stated 30% line-rework rule versus a conflicting numerical example.
- Two-hour change-freeze logic that requires a real baseline plan.

## Repository map

```text
.
├── optimizer.py                 # CLI + public compatibility facade
├── banbury_aps/
│   ├── core.py                  # jobs, routes, inventory netting, plant policy
│   ├── milp.py                  # exact SciPy/HiGHS MILP
│   ├── heuristic.py             # large-instance hybrid multi-start scheduler
│   └── validation.py            # independent schedule validator
├── plant.yaml                   # plant/process parameters
├── scenario_template.yaml       # editable operational scenario template
├── requirements.txt
├── requirements-dev.txt
├── pyproject.toml
├── run_windows.ps1
├── examples/
│   ├── scenario_small.yaml
│   └── scenario_stress.yaml
├── tests/
│   └── test_optimizer.py
├── docs/
│   ├── ARCHITECTURE.md
│   ├── CONFIGURATION.md
│   ├── DATA_REQUIREMENTS_FA.md
│   ├── DEPLOYMENT_CHECKLIST.md
│   ├── DATA_ISSUES.md
│   ├── MODEL.md
│   ├── OPERATIONS.md
│   ├── VALIDATION.md
│   ├── SOURCE_TRACEABILITY.md
│   └── LITERATURE.md
└── .github/workflows/ci.yml
```

## Data required from the plant

The repository now includes a field-level acquisition plan for production deployment. See [`docs/DATA_REQUIREMENTS_FA.md`](docs/DATA_REQUIREMENTS_FA.md). It separates P0/P1/P2 inputs and specifies units, update frequency, source owner, model mapping, historical backtest requirements, and the unresolved values that require plant confirmation. The most important missing operational feeds are real demand/due times, usable inventory with aging/QC status, material/weighing readiness, mixer calendars/downtime, and the live baseline/WIP schedule.

See also [`docs/DEPLOYMENT_CHECKLIST.md`](docs/DEPLOYMENT_CHECKLIST.md) for the release gate that must be passed before a generated schedule is used operationally.

## Validation before operational use

Before production deployment, replace all fallback values with confirmed plant values, connect real inventory/material readiness/baseline plan data, run historical backtests, compare against actual planner decisions, and define accepted KPI tolerances with operations. A mathematically feasible schedule is not automatically a safe production schedule if source data are incomplete.

## Documentation

- [Model and formulation](docs/MODEL.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Configuration reference](docs/CONFIGURATION.md)
- [Operations / runbook](docs/OPERATIONS.md)
- [Validation strategy](docs/VALIDATION.md)
- [Benchmarks](docs/BENCHMARKS.md)
- [Plant data requirements (FA)](docs/DATA_REQUIREMENTS_FA.md)
- [Deployment & pilot checklist](docs/DEPLOYMENT_CHECKLIST.md)
- [Known data issues](docs/DATA_ISSUES.md)
- [Source traceability](docs/SOURCE_TRACEABILITY.md)
- [Literature basis](docs/LITERATURE.md)

## License

See [`LICENSE.md`](LICENSE.md). The current repository is treated as proprietary/internal unless the owner changes the license.
