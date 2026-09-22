# Banbury APS Optimizer

A parameter-driven Advanced Planning & Scheduling (APS) engine for Banbury compound mixing on three mixers (A/B/C), built from supplied plant constraints, process routes, timing tables, objective discussions, and Banbury scheduling literature.

> **Status:** v2.4.1-dev research/industrial prototype. Operational `auto` mode uses strict `hierarchical_v3`. Small/medium supported hierarchical instances can use staged exact HiGHS MILP v5; larger ordinary soft-due instances use a validated hierarchical hybrid/LNS portfolio. MILP v4 remains frozen for `legacy_weighted` reproducibility. Current audit/open work is documented in `docs/AUDIT_PROGRESS_2026_09_22_FA.md`.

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
- Daily/end-of-day demand, due dates and tardiness accounting.
- Baseline schedules, fixed jobs, freeze windows and rolling-horizon replanning.
- Strict `hierarchical_v3` objective: Final-equivalent service shortage → shortage balance → route-safe production utility → time/soft-policy/stability/setup terms.
- Optional 420/440/460/480-minute shift-extension policy with downtime-safe nominal-shift tier accounting.
- **Exact staged MILP v5** for the operational hierarchy, with per-stage proof status.
- Frozen **MILP v4** for historical `legacy_weighted` benchmarks.
- Gap-insertion construction for large operational cases.
- Hierarchical multi-start selection in which every completed successful restart is ranked by the operational lexicographic key.
- **Policy-native relocation, cross-machine relocation and pair-swap search**.
- Policy-safe large-neighborhood search (LNS).
- Complexity-aware engine routing with hard-contract overrides.
- Defensive scenario/preflight validation, including non-finite/reference/range checks.
- Independent post-solve validator with output mutation/identity/timing checks.
- Canonical independent service-accounting helpers.
- CSV/JSON operational outputs.
- Deterministic synthetic generation and 42-day stress/backtest framework.
- Reproducible solver benchmark runner with exact-proof reporting.

## Important current safety guards

The 2026-09-22 audit intentionally fails fast instead of silently weakening semantics in several domains:

- `hard_due_dates: true` currently requires the exact feasibility path; `engine:auto` forces exact and explicit heuristic/hybrid/local hard-due entry points reject the scenario.
- The independent policy audit correctly handles shared positive Final inventory and non-unit Final-stage coefficients in final-equivalent units, but native exact-v5 and heuristic service logic do not yet have parity for those two edge domains. Public solver entry points currently reject them until native agreement tests are implemented.
- Route-safe optional production requires `allow_unmet:true` so surplus lots remain optional rather than becoming hard demand.
- A solver-success schedule that fails independent validation becomes `VALIDATION_FAILED`; a solver that itself fails/infeasible keeps its original solver status so root cause is not masked.

Do not bypass these guards for production use. See `docs/AUDIT_PROGRESS_2026_09_22_FA.md`.

## Operational objective semantics

The historical weighted scalar remains available for frozen regression benchmarks, but it is not the default operational policy.

For a successful supported schedule, `objective_mode: hierarchical_v3` compares this tuple lexicographically, smaller better:

1. total demand-facing shortage;
2. maximum normalized product shortage ratio;
3. negative route-safe production utility;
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

A lower-priority term cannot compensate a worse earlier component. Routed customer service is measured at the Final stage only, in product-equivalent units; missed upstream Masters are not double-counted as customer shortage.

### Heavy/Master-2 scope caveat

Supplied source traceability describes the historical consecutive heavy/semi-heavy preference as **mixer-A-specific**. Parts of the newer v3 exact/audit implementation use a broader Heavy-since-last-Master-2 state. Exact machine scope and semi-heavy semantics are therefore still open plant-data issues and must not be presented as confirmed factory-wide rules. See `docs/DATA_ISSUES.md`.

## Solver architecture

Every path starts from common operational state preparation: route-safe production target, deterministic shared-stock order, extension-tier calendar, downtime subtraction, freeze/fixed semantics and preflight validation.

### 1. Exact operational path — HiGHS MILP v5

For hierarchical/lexicographic objectives, `engine: milp` uses `banbury_aps/milp_v5.py`. `engine:auto` normally selects v5 when estimated job/sequence-arc size is below configured thresholds, and currently also forces v5 for `hard_due_dates:true`.

v5 builds one hard-feasibility model and solves policy components sequentially. After a stage closes under the configured criterion, its value is fixed before the next lower stage. The shared wall-clock budget applies to the whole sequence.

Public status semantics:

- `OPTIMAL_LEXICOGRAPHIC`: every stage actually satisfies the exact proof criterion.
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: every stage closed only under an explicitly permitted approximate criterion; exact optimality is not claimed.
- `LEXICOGRAPHIC_LIMIT_REACHED`: a valid incumbent/partial proof exists, but the current stage did not close; lower stages are not optimized afterward.
- `lexicographic_stages` records stage value/status/gap/time/closure evidence.

By default v5 requests zero relative gap. Approximate closure requires explicit opt-in. That opt-in is only permission: if all stages still reach the exact criterion, the result remains `OPTIMAL_LEXICOGRAPHIC`.

### 2. Large-instance operational path — hierarchical hybrid

For ordinary supported soft-due scenarios above exact thresholds, `auto` uses the hierarchical hybrid:

1. place fixed/frozen work;
2. construct feasible schedules with precedence-aware gap insertion;
3. sample controlled seeds and rank every completed successful candidate by the full v3 key;
4. improve the winner by hierarchical relocation/cross-machine search;
5. optionally improve by pair swaps;
6. optionally run LNS;
7. accept only policy-non-worsening completed candidates;
8. independently validate the final plan.

A failed candidate attempt is not assigned a fake policy key.

#### Shared hybrid wall budget

`solver_time_limit_sec` is one shared **phase-admission budget** for the hierarchical portfolio:

- candidate zero is always attempted;
- after budget exhaustion, no new candidate/improvement phase starts;
- a phase already admitted is allowed to finish atomically;
- any overrun is recorded;
- `SolveResult.solve_seconds` reports total portfolio wall time.

This is not yet a preemptive hard deadline inside a running Local/LNS phase.

### 3. Frozen legacy path — MILP v4 / legacy hybrid

`objective_mode: legacy_weighted` preserves historical scalar formulation and benchmark behavior. Exact legacy cases use SciPy/HiGHS MILP v4. Its `OPTIMAL` status proves only the legacy scalar objective.

## Exact-v5 controls

```yaml
objective_mode: hierarchical_v3
engine: auto
hard_due_dates: false
exact_job_threshold: 40
exact_arc_threshold: 1800
solver_time_limit_sec: 120

lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

The old `allow_legacy_exact_for_hierarchical` key remains only for backward-compatible parsing.

## Demand, service accounting, surplus and shift length

Current demand scope is **daily/end-of-day**, not per-shift checkpoints.

Shared intermediate inventory is consumed deterministically by product priority, due time, then original order.

For service KPIs, Final inventory/output must be customer-equivalent, not blindly raw compound batches. `banbury_aps/service_accounting.py` reconstructs allocated Final inventory and Final-equivalent scheduled output for the independent audit. The two currently guarded native-solver edge domains are described above.

The 440/460/480-minute options increase available capacity and carry policy cost; they do not create shift-level demand checkpoints. When downtime splits a nominal shift, exact v5 and policy audit map usage back to the nominal shift before tier evaluation.

Optional route-safe surplus is available through `production_utility_policy`. It expands a finite production target before standard route generation, so surplus includes required upstream work, aging and precedence. Customer service remains separately protected at earlier objective stages.

## Replanning

Replanning is not a separate model. Update the state snapshot and call the same preparation/solve/validation pipeline:

- remaining demand and usable inventory;
- material/weighing release times;
- machine downtime;
- baseline schedule;
- freeze boundary and explicit fixed jobs.

The objective protects service first and considers schedule churn at later stability stages.

## Independent validation boundary

A solver status alone never releases a plan. `validate_result(...)` reconstructs the canonical job universe and independently checks output structure, duplicate/coverage accounting, identity, finite timing fields, eligibility, duration, lot limits, calendars/downtime, sequence setup, release, route precedence/aging/special spacing and frozen preservation.

Public behavior:

- solver success + validator valid → release-eligible candidate;
- solver success + validator invalid → `VALIDATION_FAILED`;
- solver failure/infeasibility → original solver status preserved; validator is diagnostic.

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

The frozen fixture intentionally remains `legacy_weighted`.

### Current portfolio benchmark

```bash
python scripts/run_solver_benchmark.py \
  --scenario examples/scenario_small.yaml \
  --profiles legacy_exact,hierarchical_exact,hierarchical_auto \
  --repetitions 1 \
  --output-dir artifacts/bench-small
```

Large-search comparison:

```bash
python scripts/run_solver_benchmark.py \
  --scenario examples/scenario_stress.yaml \
  --profiles hierarchical_base,hierarchical_lns \
  --repetitions 3 \
  --output-dir artifacts/bench-stress
```

The benchmark runner reuses the independent validation already embedded by `solve_auto`; it does not run the full validator a second time and inflate wall time.

## Output files

- `schedule.csv` — executable machine schedule.
- `unscheduled.csv` — generated work not placed; do not equate raw unscheduled work with customer shortage.
- `summary.json` — engine result, policy components, service/fairness, utilization, extension/stability/search/proof/timing metadata.
- `validation.json` — independent release checks.

## Included benchmark cases

| Case | Objective/path in file | Purpose |
|---|---|---|
| `examples/scenario_small.yaml` | legacy scalar / exact v4 | frozen exact regression; benchmark profile can override to v5 |
| `examples/scenario_stress.yaml` | legacy scalar / hybrid | frozen large-instance regression |
| `scenario_template.yaml` | hierarchical_v3 / auto | operational policy template |
| synthetic suite | generated regimes | reproducible regression/backtest |

Historical figures are regression evidence, not production SLA or factory-saving claims.

## Synthetic backtesting

The deterministic seed-`1405` suite covers normal load, peak demand, downtime, tight due dates, shared BHLVX inventory and material-release delay. Archived `legacy_compat` results are historical regression evidence only.

```bash
python scripts/generate_synthetic_suite.py --out synthetic/generated --days 42 --seed 1405
python scripts/run_synthetic_backtest.py --suite synthetic/generated --out synthetic/results --replan-every 7
```

## Current CI evidence

At the 2026-09-22 audit snapshot, observed GitHub Actions jobs failed before allocating a runner/visible step (`steps=[]`, `runner_id=0`) and produced no pytest log.

Therefore the repository currently makes **no trusted full-suite pass claim** from hosted CI. This is not evidence that pytest failed, but a trusted executed regression run remains a P0 merge/release gate.

## Parameterization

- `plant.yaml` — slow-changing plant/process policy.
- scenario YAML — run-specific state and solver/operational policy.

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
│   ├── service_accounting.py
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

See [`docs/DATA_REQUIREMENTS_FA.md`](docs/DATA_REQUIREMENTS_FA.md). Major feeds still include authoritative demand/due times, usable inventory with aging/QC state, material/weighing readiness, live mixer calendars/downtime, baseline/WIP and planner-approved priority/surplus/tier policies.

## Validation before operational use

Synthetic and regression tests are development gates only. Before production deployment: close/accept P0 implementation guards, run the full suite on a trusted runner, connect authoritative plant data, resolve rule-scope conflicts, replay at least 4–8 real weeks, shadow-plan with planners, calibrate policy parameters and complete the deployment checklist.

## Documentation

- **[Documentation index](docs/DOCS_INDEX.md)**
- **[Current audit progress / remaining work — فارسی](docs/AUDIT_PROGRESS_2026_09_22_FA.md)**
- [Complete model specification](docs/MODEL.md)
- [مشخصات کامل فارسی مدل](docs/MODEL_FA.md)
- [Objective policy](docs/OBJECTIVE_POLICY_V22.md)
- [Solver portfolio & benchmark protocol](docs/SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Configuration reference](docs/CONFIGURATION.md)
- [Operations runbook](docs/OPERATIONS.md)
- [Validation strategy](docs/VALIDATION.md)
- [Benchmarks](docs/BENCHMARKS.md)
- [Real-day validation & solver protocol — فارسی](docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md)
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
