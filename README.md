# Banbury APS Optimizer

A parameter-driven Advanced Planning & Scheduling (APS) engine for Banbury compound mixing on three mixers (A/B/C), built from supplied plant constraints, process routes, timing tables, objective discussions, and Banbury scheduling literature.

> **Status:** v2.4 research/industrial prototype. Operational `auto` mode uses the strict `hierarchical_v3` policy. Small/medium hierarchical instances can now be solved by staged exact HiGHS MILP v5; larger instances use a validated hierarchical hybrid/LNS portfolio. The frozen MILP v4 remains available for legacy-weighted reproducibility.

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
- Usable-inventory netting and priority/due-aware shared-intermediate allocation.
- Material/weighing release times and blocked compounds.
- Daily demand, due dates and tardiness accounting.
- Baseline schedules, fixed jobs, freeze windows and rolling-horizon replanning.
- Strict `hierarchical_v3` objective: Final service shortage → shortage balance → route-safe production utility → time/soft-policy/stability/setup terms.
- Optional 420/440/460/480-minute shift-extension policy with downtime-safe nominal-shift tier accounting.
- **Exact staged MILP v5** for the operational hierarchy, with per-stage proof status.
- Frozen **MILP v4** for the historical `legacy_weighted` benchmark.
- Gap-insertion construction for large/operational cases.
- Hierarchical multi-start selection in which every completed restart is ranked directly by the operational lexicographic key.
- **Policy-native relocation, cross-machine relocation and pair-swap search**: neighborhood selection itself uses the v3 key rather than the old weighted scalar.
- Policy-safe large-neighborhood search (LNS).
- Complexity-aware engine routing.
- Fail-fast input/preflight checks.
- Independent post-solve validator.
- CSV/JSON operational outputs.
- Deterministic synthetic generation and 42-day stress/backtest framework.
- Reproducible solver benchmark runner with exact-proof reporting.

## Operational objective semantics

The historical weighted scalar objective remains available for frozen regression benchmarks, but it is not the default operational policy.

For a valid schedule, `objective_mode: hierarchical_v3` compares the following tuple lexicographically, with smaller better:

1. total demand-facing shortage;
2. maximum normalized product shortage ratio;
3. negative route-safe production utility (therefore maximize useful surplus);
4. total tardiness;
5. shift-extension tier cost;
6. emergency-assignment batches;
7. C-contamination batches;
8. weighing-relief violations;
9. heavy-heavy adjacencies;
10. baseline machine changes;
11. baseline start-time deviation;
12. sequence-dependent setup/cleaning time;
13. makespan.

A lower-priority term can never compensate a worse earlier component. Routed customer service is measured at the Final stage only; missed upstream Master stages are not double-counted as additional customer shortage. Optional surplus is generated route-safely, including required upstream work, aging and precedence.

## Solver architecture

Every path starts from one common operational state preparation: route-safe production target, deterministic shared-stock order, extension-tier calendar, downtime subtraction, freeze/fixed-job semantics and preflight validation.

### 1. Exact operational path — HiGHS MILP v5

For hierarchical/lexicographic objectives, `engine: milp` uses `banbury_aps/milp_v5.py`. `engine: auto` also selects v5 when the estimated job/sequence-arc size is below the configured thresholds.

v5 builds one hard-feasibility model and solves the objective in 13 stages. After a stage is **proved** optimal, its value is fixed before the next lower-priority stage is exposed. The shared wall-clock budget applies to the whole sequence.

Status semantics are intentionally strict:

- `OPTIMAL_LEXICOGRAPHIC`: all 13 stages were reached and proved optimal under the configured proof tolerance.
- `LEXICOGRAPHIC_LIMIT_REACHED`: a valid incumbent exists, but the current stage was not proved optimal before the budget/gap condition stopped the exact path. It is **not** a global-optimality certificate.
- `lexicographic_stages` in `summary.json` records every stage, objective value, MIP gap, solve time and proof flag.

By default, v5 requests zero relative gap for proof stages (`lexicographic_mip_rel_gap: 0.0`). Approximate stage closure requires an explicit opt-in.

### 2. Large-instance operational path — hierarchical hybrid

When the exact-size thresholds are exceeded, `auto` uses the hierarchical hybrid:

1. place fixed/frozen work;
2. repeatedly construct feasible schedules using precedence-aware gap insertion;
3. sample controlled seeds and rank every completed candidate by the full v3 key;
4. improve the winner by hierarchical relocation/cross-machine search;
5. improve again by hierarchical pair swaps;
6. optionally run LNS for a larger improvement budget;
7. accept only policy-non-worsening candidates;
8. independently validate the final plan.

The constructor uses fast placement signals to generate candidates, but completed candidates and improvement moves are selected by the operational hierarchy. Large-instance hybrid results do not claim global optimality.

### 3. Frozen legacy path — MILP v4 / legacy hybrid

`objective_mode: legacy_weighted` preserves the historical scalar formulation and benchmark behavior. Exact legacy cases use sparse SciPy/HiGHS MILP v4. This path exists for reproducibility and comparison; its `OPTIMAL` status proves only the legacy scalar objective.

## Exact-v5 controls

The main scenario controls are:

```yaml
objective_mode: hierarchical_v3
engine: auto
exact_job_threshold: 40
exact_arc_threshold: 1800
solver_time_limit_sec: 120

lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

The old `allow_legacy_exact_for_hierarchical` key is retained only so older scenario files still parse; v5 removes the need to accept an objective mismatch.

## Demand, coverage and shift length

Current scope is **daily/end-of-day demand**, not per-shift demand.

The 440/460/480-minute options increase available capacity and carry policy cost; they do not create shift-level demand checkpoints. When downtime splits one nominal shift into several effective solver windows, exact v5 and the policy audit both map usage back to the nominal shift before evaluating the smallest tier reached.

Optional route-safe surplus production is available through `production_utility_policy`. It expands a finite production target before normal route generation, so any surplus includes its upstream route, aging and precedence requirements. Customer demand remains separate from this capacity-filling target.

## Replanning

Replanning is not a separate model. Update the state snapshot and call the same preparation/solve/validation pipeline:

- remaining demand and usable inventory;
- material/weighing release times;
- machine downtime;
- baseline schedule;
- freeze boundary and explicit fixed jobs.

The objective then protects customer service first and considers machine/start changes only at their designated lower-priority stages.

## Independent validation boundary

A solver status alone never releases a plan. `validate_result(...)` independently checks generated-job accounting, eligibility, durations, lot limits, effective calendars, sequence setup, release times, route precedence/aging/special spacing and frozen identity/machine/start preservation. `solve_auto(...)` changes the public result to `VALIDATION_FAILED` if the validator reports a hard-rule error.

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

### Frozen legacy exact benchmark

```bash
python optimizer.py \
  --plant plant.yaml \
  --scenario examples/scenario_small.yaml \
  --out outputs/small-legacy \
  --time-limit 120
```

`examples/scenario_small.yaml` intentionally remains `legacy_weighted` so historical v4 regression numbers are not silently redefined.

### Exact operational v5 benchmark

Use the benchmark runner, which overrides the frozen fixture's objective mode without editing the fixture:

```bash
python scripts/run_solver_benchmark.py \
  --scenario examples/scenario_small.yaml \
  --profiles legacy_exact,hierarchical_exact,hierarchical_auto \
  --repetitions 1 \
  --output-dir artifacts/bench-small
```

For large-search comparison, force the heuristic path explicitly:

```bash
python scripts/run_solver_benchmark.py \
  --scenario examples/scenario_stress.yaml \
  --profiles hierarchical_base,hierarchical_lns \
  --repetitions 3 \
  --output-dir artifacts/bench-stress
```

The runner records `lexicographic_optimal` and all v5 stage proofs. It also keeps `hierarchical_base`/`hierarchical_lns` on the hybrid path so LNS is not accidentally bypassed by exact auto routing on small cases.

## Output files

- `schedule.csv` — executable machine schedule.
- `unscheduled.csv` — work not placed inside the horizon.
- `summary.json` — engine result, policy-objective components, utilization, service/fairness, shift extension, stability, exact-stage proofs and timing.
- `validation.json` — independent hard-constraint checks.

## Included benchmark cases

| Case | Objective/path in file | Purpose |
|---|---|---|
| `examples/scenario_small.yaml` | legacy scalar / exact v4 | frozen exact regression; can be overridden to v5 by benchmark profile |
| `examples/scenario_stress.yaml` | legacy scalar / hybrid | frozen large-instance regression |
| `scenario_template.yaml` | hierarchical_v3 / auto | operational policy template |
| synthetic suite | generated regimes | reproducible regression/backtest |

Historical development figures are regression evidence, not a production SLA or a factory-saving claim. Objective values from `legacy_weighted` must not be compared numerically with the hierarchical policy tuple.

## Synthetic backtesting

The deterministic seed-`1405` suite cycles through normal load, peak demand, machine downtime, tight due dates, shared BHLVX inventory competition and material-release delays.

Archived `legacy_compat` results are regression evidence only and must not be presented as current operational-v3 performance.

```bash
python scripts/generate_synthetic_suite.py --out synthetic/generated --days 42 --seed 1405
python scripts/run_synthetic_backtest.py --suite synthetic/generated --out synthetic/results --replan-every 7
```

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
│   ├── milp_v5.py
│   ├── heuristic.py
│   ├── local_search.py
│   ├── hierarchical_search.py
│   ├── swap_search.py
│   ├── lns.py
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

## Data required before plant deployment

The field-level acquisition plan is in [`docs/DATA_REQUIREMENTS_FA.md`](docs/DATA_REQUIREMENTS_FA.md). Major operational feeds still include authoritative demand/due times, usable inventory with aging/QC status, material/weighing readiness, live mixer calendars/downtime, baseline/WIP and planner-approved priority/surplus/tier policies.

## Validation before operational use

Synthetic and regression tests are development gates only. Before production deployment: run the full suite on a trusted runner, connect authoritative plant data, replay at least 4–8 weeks of real operation, shadow-plan against actual planner decisions, calibrate soft-policy parameters and complete the deployment checklist.

## Documentation

- **[Documentation index](docs/DOCS_INDEX.md)**
- [Complete model specification](docs/MODEL.md)
- [مشخصات کامل فارسی مدل](docs/MODEL_FA.md)
- [Objective policy](docs/OBJECTIVE_POLICY_V22.md)
- [Optimizer design](docs/OPTIMIZER_V2.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Configuration reference](docs/CONFIGURATION.md)
- [Operations runbook](docs/OPERATIONS.md)
- [Validation strategy](docs/VALIDATION.md)
- [Benchmarks](docs/BENCHMARKS.md)
- [Real-day validation & solver protocol — فارسی](docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md)
- [Solver portfolio & benchmark protocol](docs/SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md)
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
