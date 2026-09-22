# Banbury APS Optimizer

A parameter-driven Advanced Planning & Scheduling engine for Banbury compound mixing on mixers A/B/C. The repository turns plant routes, timing, eligibility, aging, setup, inventory, downtime, rework and replanning rules into an auditable optimization model.

> **Current status — v2.4.2-dev:** operational planning uses `hierarchical_v3`. Small/medium hierarchical cases can use staged exact HiGHS MILP v5; larger ordinary soft-due cases use the hierarchical hybrid/LNS portfolio. MILP v4 remains frozen for `legacy_weighted` reproducibility. Shared Final inventory and non-unit Final-stage coefficients are now modeled natively in exact v5, heuristic service-priority logic and the independent policy audit using one final-equivalent accounting definition.

## Implemented model

- Three Banbury mixers: `A`, `B`, `C`.
- Product routes and route-stage coefficients.
- Per-compound/per-machine processing times.
- Eligibility rules and explicit overrides.
- Shift calendars, downtime subtraction and optional 420/440/460/480-minute extension tiers.
- Multi-stage precedence, aging and special Final spacing.
- Priority/lot-size limits and lot splitting.
- Sequence-dependent setup/cleaning.
- Process/line rework restrictions and emergency routing.
- Usable-inventory netting and deterministic shared-inventory allocation.
- Final-equivalent customer-service accounting, including shared positive Final stock and non-unit Final-stage coefficients.
- Material/release times and blocked compounds.
- Daily/end-of-day demand, due dates and tardiness.
- Baseline/freeze/fixed-job replanning.
- Route-safe optional surplus production with piecewise-linear production utility.
- Exact staged lexicographic MILP v5.
- Policy-native hierarchical relocation, cross-machine relocation, pair swap and LNS acceptance.
- Defensive input/preflight checks and independent post-solve validation.
- Reproducible benchmark/runtime-capacity tooling.

## Operational objective — `hierarchical_v3`

Successful schedules are compared lexicographically, smaller better:

1. total customer-facing service shortage;
2. maximum normalized product shortage;
3. negative production utility;
4. total tardiness;
5. shift-extension cost;
6. emergency-assignment batches;
7. C-contamination batches;
8. weighing-relief violations;
9. heavy-heavy adjacency;
10. baseline machine changes;
11. baseline start deviation;
12. sequence setup/cleaning;
13. makespan.

A lower-priority term can never compensate a worse earlier term.

### Customer service is final-equivalent

For product `p`, service is measured in product-equivalent units:

```text
available_p = allocated_usable_final_equivalent_p
            + scheduled_final_equivalent_p
shortage_p  = max(0, demand_p - available_p)
surplus_p   = max(0, available_p - demand_p)
```

The allocation is reconstructed from the canonical generated job universe, so one physical Final stock pool cannot be credited to several products. A Final-stage coefficient different from `1.0` is converted consistently in generation, exact-v5 service constraints, heuristic service-critical selection and the independent policy audit.

## Solver portfolio

### Exact operational path — MILP v5

`engine: milp` + hierarchical objective uses `banbury_aps/milp_v5.py`. `engine: auto` selects it below the configured job/arc thresholds and also forces exact for hard due dates.

v5 solves the 13 objective levels in sequence. A lower stage is exposed only after the previous stage closes under the configured proof contract. Proven stage values are fixed with an absolute tolerance before continuing.

Status semantics:

- `OPTIMAL_LEXICOGRAPHIC` — every stage satisfies the exact proof criterion.
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` — all stages closed under an explicitly permitted approximate criterion; exact optimality is not claimed.
- `LEXICOGRAPHIC_LIMIT_REACHED` — a valid incumbent/partial proof exists but the active stage did not close; lower stages are not optimized.

`kpis.lexicographic_stages` is the per-stage proof ledger.

### Large-instance hierarchical path

For ordinary soft-due cases above exact thresholds, the hybrid portfolio:

1. creates precedence-aware gap-insertion candidates;
2. ranks every completed successful candidate by the full v3 key;
3. applies policy-native relocation/cross-machine search;
4. optionally applies pair swap;
5. optionally applies LNS;
6. accepts only full-key non-worsening candidates;
7. independently validates the final plan.

`solver_time_limit_sec` is a shared **phase-admission** wall budget for this portfolio. A phase already admitted finishes atomically, so the hybrid budget is not yet a preemptive hard deadline inside a running neighborhood.

### Frozen legacy path

`objective_mode: legacy_weighted` preserves the old scalar formulation and historical benchmarks. `OPTIMAL` from MILP v4 proves only that legacy scalar objective.

## Hard due dates

`hard_due_dates: true` means feasibility, not a larger tardiness weight.

Current release-line contract:

- exact MILP enforces hard due bounds;
- explicit heuristic/hybrid/local hard-due entry points fail fast;
- `engine: auto` forces the exact path regardless of ordinary exact-size thresholds.

## Route-safe surplus

`production_utility_policy.enabled: true` preserves promised demand in `_service_demand_by_product` and expands only the production target. Surplus therefore receives the same route generation, upstream work, aging and precedence as ordinary demand.

Current contract requires `allow_unmet: true` while surplus utility is enabled so optional capacity-fill lots do not become mandatory demand.

## Replanning

Replanning uses the same model. Update:

- remaining demand and usable inventory;
- material/release state;
- downtime/calendar;
- baseline schedule;
- freeze boundary and explicit fixed jobs;

then call the normal prepare → solve → validate pipeline. Frozen commitments remain hard; machine/start churn is optimized only at lower stability stages.

## Independent validation

`validate_result(...)` independently reconstructs the canonical job universe and checks, among other things:

- scheduled/unscheduled coverage and duplicates;
- identity and finite numeric fields;
- machine eligibility and lot limits;
- duration, effective windows and downtime;
- overlap and sequence setup;
- release, route precedence, aging and special spacing;
- fixed/frozen identity, machine and start preservation.

Public release semantics:

- solver success + validator valid → release-eligible candidate;
- solver success + validator invalid → `VALIDATION_FAILED`;
- solver failure/infeasibility → original solver status is preserved; validation is diagnostic.

## Important unresolved plant fact

The Heavy/Master-2 weighing-relief scope is still not a confirmed plant fact. Historical source wording is mixer-A-specific, while parts of the newer v3 implementation use a broader mixer-path state. Restricted `weighing_policy_machines` configuration is rejected until exact/audit/heuristic scoped semantics are implemented after plant confirmation. See issue #7 and `docs/DATA_ISSUES.md`.

## CI status

GitHub Actions is currently failing before a runner executes any visible step (`steps=null`, no pytest log). This is tracked in issue #3. Do not interpret those runs as a test pass or test failure. A trusted executed regression run is still required before production release.

## Quick start

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python optimizer.py --plant plant.yaml --scenario scenario_template.yaml --out outputs/current
```

### Linux/macOS

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python optimizer.py --plant plant.yaml --scenario scenario_template.yaml --out outputs/current
```

## Benchmarking

Frozen fixtures remain legacy-weighted for reproducibility. Use the benchmark profiles to exercise current semantics:

```bash
python scripts/run_solver_benchmark.py \
  --scenario examples/scenario_small.yaml \
  --profiles legacy_exact,hierarchical_exact,hierarchical_auto \
  --repetitions 1 \
  --output-dir artifacts/bench-small
```

For runtime/capacity sizing see `docs/RUNTIME_CAPACITY_BENCHMARK_FA.md` and `benchmarks/runtime_matrix.yaml`.

## Outputs

- `schedule.csv` — executable scheduled priorities.
- `unscheduled.csv` — generated work not placed; raw unscheduled work is not the same thing as customer shortage.
- `summary.json` — engine, policy objective, service/fairness, proof/search/runtime and utilization metadata.
- `validation.json` — independent release checks.

## Documentation

Start at [`docs/DOCS_INDEX.md`](docs/DOCS_INDEX.md). Key references:

- [`docs/MODEL.md`](docs/MODEL.md) — mathematical/algorithmic model.
- [`docs/MODEL_FA.md`](docs/MODEL_FA.md) — Persian model specification.
- [`docs/OBJECTIVE_POLICY_V22.md`](docs/OBJECTIVE_POLICY_V22.md) — current v3 objective contract.
- [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md) — configuration reference.
- [`docs/SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`](docs/SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md) — exact/hybrid/proof protocol.
- [`docs/VALIDATION.md`](docs/VALIDATION.md) — validation/release gates.
- [`docs/AUDIT_PROGRESS_2026_09_22_FA.md`](docs/AUDIT_PROGRESS_2026_09_22_FA.md) — audit ledger and remaining external gates.

## Production-use boundary

The codebase is a research/industrial APS prototype. Production release still requires a trusted full regression execution, authoritative plant-data feeds, resolution of plant-rule ambiguities, 4–8 weeks of historical replay, shadow planning and planner/process sign-off. Synthetic or small exact results are development evidence, not factory-performance claims.

## License

See [`LICENSE.md`](LICENSE.md).