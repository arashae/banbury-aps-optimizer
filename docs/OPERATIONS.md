# Operations Runbook

## Daily workflow

1. Copy `scenario_template.yaml` to a dated scenario file.
2. Enter the real planning horizon and machine availability windows.
3. Enter final-product demand and due times.
4. Enter usable inventory only after quality/aging/release checks.
5. Enter material/weighing release times and blocked compounds.
6. Enter rework requests and any emergency-routing permissions.
7. Lock already-started or non-movable jobs with `fixed_jobs` for replanning.
8. Run `engine: auto` first.
9. Inspect `validation.json`; do not operationalize a schedule with `valid: false`.
10. Review `unscheduled.csv`, emergency assignments, utilization, and tardiness.
11. If proof of optimality matters and the case is small enough, rerun with `engine: milp` and an appropriate time limit/gap.

## Recommended production pattern

- Use the hybrid engine as the fast dispatch/replanning layer.
- Periodically run MILP on smaller windows/decomposed cases to benchmark quality.
- Store every scenario input and output together for auditability.
- Version the configuration that generated an approved plan.

## Failure modes

### Infeasible / unmet demand
Check insufficient shift capacity, overly strict eligibility, blocked/late materials, aging beyond horizon, priority caps, emergency switches, and omitted usable inventory. Do not weaken a hard rule merely to manufacture feasibility.

### Exact solver is slow
Use `auto` or `heuristic` for the operational answer. Exact MILP is mainly for smaller instances and quality benchmarking.

### Validator fails
Treat the plan as invalid and resolve the reported rule before release.

## Replanning
Represent completed/frozen work with fixed jobs and update only remaining capacity. A production version should ingest the live baseline and enforce the documented freeze rule automatically.
