# Banbury APS Optimizer

A parameter-driven Advanced Planning & Scheduling (APS) engine for Banbury compound mixing on three mixers (A/B/C), built from supplied plant constraints, process routes, timing tables, objective discussions, and Banbury scheduling literature.

> **Status:** v2.3 research/industrial prototype. Operational `auto` mode uses a strict hierarchical demand-service policy. The current HiGHS MILP v4 is an exact benchmark for the legacy scalar objective. Large-instance results are validated operational heuristics and do **not** claim global optimality.

## Why this repository exists

Banbury planning is not a plain job-shop problem. It combines machine eligibility, multi-stage routes, aging delays, priority-size limits, sequence-dependent cleaning, rework caps, emergency routing, shift/downtime calendars, material release, inventory netting, shared intermediate inventory, due dates, rolling-horizon replanning, schedule-freeze constraints and operational policy trade-offs.

The repository turns those rules into a reproducible Python model where assumptions are explicit, parameterized and auditable instead of hidden in code.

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
- Line/process rework restrictions and emergency-routing switches.
- Usable-inventory netting.
- Priority/due-aware allocation of shared intermediate inventory.
- Material/weighing release times and blocked compounds.
- Daily demand, due dates and tardiness accounting.
- Baseline schedules, fixed jobs, freeze windows and rolling-horizon replanning.
- Strict operational objective hierarchy: Final service shortage → shortage balance → route-safe production utility → time/soft-policy/stability/setup terms.
- Optional 420/440/460/480-minute shift-extension policy with downtime-safe nominal-shift tier accounting.
- Exact MILP mode with SciPy/HiGHS v4 for the legacy scalar objective.
- Gap-insertion scheduling for large/operational cases.
- Hierarchical multi-start selection in which every constructive restart is ranked directly by the operational lexicographic key.
- Constraint-guided insertion/relocation local search.
- Pair-swap post-optimization.
- Complexity-aware engine routing.
- Fail-fast input/preflight checks.
- Fail-fast guard against physically unsafe coverage/surplus modeling.
- Independent post-solve validator.
- CSV/JSON operational outputs.
- Deterministic synthetic generation and 42-day stress/backtest framework.
- 29 regression tests in the v2.2 merge candidate.

## Operational objective semantics

The historical weighted scalar objective remains available for frozen exact benchmarks, but it is not the default operational policy.

`objective_mode: hierarchical_v3` compares candidate schedules lexicographically:

1. hard feasibility;
2. total demand-facing shortage (routed Final only, so upstream stages are not double-counted);
3. maximum normalized shortage ratio across demanded products;
4. tardiness;
5. shift-extension tier cost;
6. emergency/soft-policy usage;
7. replanning stability;
8. setup/cleaning;
9. makespan.

A lower-priority term cannot compensate a worse shortage/fairness term.

See [`docs/OBJECTIVE_POLICY_V22.md`](docs/OBJECTIVE_POLICY_V22.md) and [`docs/MODEL_FA.md`](docs/MODEL_FA.md).

## Solver architecture

`engine: auto` first prepares one common operational scenario: shared-stock allocation order, optional capacity extension, downtime subtraction, baseline/freeze semantics and preflight validation.

1. **Operational hierarchical path** — `hierarchical_v2` samples constructive restarts independently, ranks every candidate with the strict service/fairness key, and accepts post-optimization changes only when that key does not worsen.
2. **Exact HiGHS MILP v4** — exact benchmark for the legacy weighted formulation, with precedence-propagated time windows and pruning.
3. **Legacy hybrid path** — retained for reproducibility of older scalar stress benchmarks.

Important: `OPTIMAL` from MILP v4 means exact optimality for the legacy scalar formulation. It does **not** prove optimality for `hierarchical_v2`. The intended exact follow-up is staged lexicographic MILP v5.

Every returned schedule is independently checked by `validate_result(...)`.

## Demand, coverage and shift length

Current scope is **daily/end-of-day demand**, not per-shift demand.

The 440/460/480-minute options increase available capacity and carry policy cost; they do not create shift-level demand checkpoints. When downtime splits one nominal shift into multiple effective solver windows, overtime accounting maps scheduled work back to the nominal shift by clock time before charging a tier.

Optional route-safe surplus production is available through `production_utility_policy`. It expands a finite production target before normal route generation, so any surplus includes its upstream route, aging and precedence requirements. Customer demand stays separate from this optional capacity-filling target.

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

### Reproducible solver comparison

```bash
python scripts/run_solver_benchmark.py \
  --scenario examples/scenario_small.yaml \
  --profiles legacy_exact,legacy_hybrid,hierarchical_auto \
  --repetitions 3 \
  --output-dir artifacts/bench-small
```

The runner writes raw `benchmark.json` and a human-readable report. Compare engine-native objective values only within the same objective mode; use the hierarchical policy key for operational comparisons.

## Output files

- `schedule.csv` — executable machine schedule.
- `unscheduled.csv` — work not placed inside the horizon.
- `summary.json` — engine result, policy-objective components, utilization, service/fairness, shift extension, stability and timing.
- `validation.json` — independent constraint checks.

## Included benchmark cases

| Case | Jobs | Batches | Objective/path | Purpose |
|---|---:|---:|---|---|
| `examples/scenario_small.yaml` | 14 | 238 | legacy scalar / exact HiGHS | exact regression |
| `examples/scenario_stress.yaml` | 52 | 1739 | legacy scalar / hybrid-local | large-instance search regression |
| `scenario_template.yaml` | variable | variable | hierarchical_v2 | operational policy |
| synthetic suite | 42 days | variable | generated regimes | reproducible regression/backtest |

The frozen large stress development reference improved the legacy scalar score from roughly `316,486` to `215,981` while retaining zero unscheduled batches, zero tardiness and zero validator errors. This is development evidence, not a production SLA or factory saving.

## Synthetic backtesting

The deterministic seed-`1405` suite cycles through normal load, peak demand, machine downtime, tight due dates, shared BHLVX inventory competition, and material-release delays.

Archived `legacy_compat` results are regression evidence only and must not be presented as current-v2.2/factory performance.

```bash
python scripts/generate_synthetic_suite.py --out synthetic/generated --days 42 --seed 1405
python scripts/run_synthetic_backtest.py --suite synthetic/generated --out synthetic/results --replan-every 7
```

## CI status note

The private hosted GitHub Actions runner currently fails before allocating any visible workflow step (`steps=null`). This is an infrastructure/run-allocation failure rather than an observed pytest assertion failure, but a trusted full `29/29` execution is still required before production release.

## Parameterization

- `plant.yaml` — slow-changing plant/process policy.
- `scenario_*.yaml` — run-specific state and operational/solver policy.

See [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md).

## Repository map

```text
.
├── optimizer.py
├── banbury_aps/
│   ├── core.py
│   ├── api.py
│   ├── scenario_policy.py
│   ├── capacity_policy.py
│   ├── objective_policy.py
│   ├── exact.py
│   ├── milp_v4.py
│   ├── heuristic.py
│   ├── local_search.py
│   ├── swap_search.py
│   ├── preprocess.py
│   ├── preflight.py
│   ├── time_bounds.py
│   └── validation.py
├── plant.yaml
├── scenario_template.yaml
├── examples/
├── scripts/
├── synthetic/
├── tests/
└── docs/
```

## Data required from the plant

The field-level acquisition plan is in [`docs/DATA_REQUIREMENTS_FA.md`](docs/DATA_REQUIREMENTS_FA.md). Major remaining operational feeds include authoritative demand/due times, usable inventory with aging/QC status, material/weighing readiness, live mixer calendars/downtime, baseline/WIP and calibrated operational costs/preferences.

## Validation before operational use

Synthetic tests are a development gate only. Before production deployment, resolve P0 ambiguities, run the full suite on a trusted runner, connect authoritative plant data, replay at least 4–8 weeks of real operation, compare with actual planner decisions, and complete the deployment checklist.

## Documentation

- **[Documentation index](docs/DOCS_INDEX.md)**
- [Complete model specification](docs/MODEL.md)
- [مشخصات کامل فارسی مدل](docs/MODEL_FA.md)
- [Objective policy v2.2](docs/OBJECTIVE_POLICY_V22.md)
- [Optimizer v2/v2.2 design](docs/OPTIMIZER_V2.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Configuration reference](docs/CONFIGURATION.md)
- [Operations runbook](docs/OPERATIONS.md)
- [Validation strategy](docs/VALIDATION.md)
- [Benchmarks](docs/BENCHMARKS.md)
- [Real-day validation & solver protocol — فارسی](docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md)
- [Solver portfolio & benchmark protocol](docs/SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md)
- [LNS benchmark — 2026-09-20](docs/LNS_BENCHMARK_2026_09_20.md)
- [Synthetic backtesting](docs/SYNTHETIC_BACKTESTING.md)
- [Synthetic backtesting — فارسی](docs/SYNTHETIC_BACKTESTING_FA.md)
- [Plant data requirements — فارسی](docs/DATA_REQUIREMENTS_FA.md)
- [Known data issues](docs/DATA_ISSUES.md)
- [Deployment & pilot checklist](docs/DEPLOYMENT_CHECKLIST.md)
- [Source traceability](docs/SOURCE_TRACEABILITY.md)
- [Literature basis](docs/LITERATURE.md)
- [نقشه توسعه Simulator / Agent / RL](docs/SIMULATOR_AGENT_ROADMAP_FA.md)

## License

See [`LICENSE.md`](LICENSE.md). The repository is treated as proprietary/internal unless the owner changes the license.
