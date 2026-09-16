# Optimizer v2 — industrial replanning and fast post-optimization

## Why v2 exists

The v1 prototype proved that the plant rules can be represented and that both an exact HiGHS MILP and a fast heuristic can return validated schedules. v2 focuses on the operational problem that matters in production: **replanning a running Banbury schedule after reality changes without destroying the part of the plan that operators are already executing**, while improving sequence quality within a few seconds on large cases.

## Main changes

### 1. Effective machine calendar

`machine_downtime` is subtracted from the nominal shift calendar before job generation and placement. Downtime can represent maintenance, breakdowns, QC holds, operator unavailability or any other hard machine block. This is applied before lot generation because downtime can split a nominal shift into smaller usable windows and therefore change the maximum priority size that can physically fit.

### 2. Baseline schedule + freeze window

A previous schedule can be passed as `baseline_schedule`. When `freeze_until_sec` is set, baseline jobs starting before that time are converted to hard fixed jobs. Already-started/imminent work stays fixed while later work can move; precedence, aging, setup and eligibility are rechecked after the change.

### 3. Gap-insertion heuristic

The large-instance heuristic can place work before, between and after existing/frozen jobs across every effective shift on every feasible machine. Setup before the inserted job and setup required after it are both checked.

### 4. Constraint-guided insertion + pair-swap search

Large auto cases receive two post-optimization neighborhoods after the multi-start incumbent is built:

1. insertion / relocation moves within a configurable radius, with optional cross-machine relocation;
2. pair-swap moves that exchange two non-frozen priorities on the same machine and can escape a one-insertion local optimum.

Every candidate is reconstructed and checked against technology precedence, aging/special spacing, release times, shift/downtime calendars, sequence-dependent setup, eligibility and frozen jobs.

`HEURISTIC_LOCAL_IMPROVED` means a validated incumbent was improved. It does **not** mean global optimality was proved.

### 5. Schedule-stability metrics

When a baseline exists, v2 reports `baseline_start_deviation_sec`, `baseline_machine_changes` and the number of frozen jobs. Non-zero stability weights should be calibrated with planners rather than guessed.

### 6. Priority-aware allocation of shared usable inventory

Several routes can compete for the same intermediate stock. The clearest current example is `BHLVX`, which is shared by HTU, ILU and IRU. In v1 the lot generator consumed `usable_inventory` while iterating the Python/YAML product order, so scarce shared stock could be assigned to whichever product happened to appear first in the file.

v2 makes that allocation policy deterministic and operationally meaningful **before lot generation**:

1. larger `product_priority` value is allocated first;
2. equal priorities are ordered by earlier `due_by_product_sec`;
3. remaining ties preserve the original `demand_by_product` order.

Example:

```yaml
demand_by_product:
  HTU: 12
  ILU: 10

usable_inventory:
  BHLVX: 5
due_by_product_sec:
  HTU: 20000
  ILU: 10000
product_priority: {}
```

ILU receives the five usable BHLVX batches first because it is due earlier, even though HTU appears first in YAML. If `product_priority: {HTU: 100, ILU: 0}` is added, HTU receives inventory first because explicit business priority overrides the due-date tie-break policy.

This is an **inventory-allocation policy**, not an optimal inventory-allocation proof. Historical backtesting should determine whether business priority, due date, downstream shortage cost or another rule should drive this layer in production.

### 7. Fail-fast input validation

The public solve/job-generation paths perform preflight checks before optimization. Invalid products, malformed or overlapping calendars and other master-data inconsistencies fail before the solver is allowed to produce a misleading schedule.

### 8. Complexity-aware auto solver selection

Before building the full exact model, v2 estimates generated jobs, feasible machine assignments, candidate jobs per machine, directed sequencing arcs and jobs without feasible machines. `engine: auto` runs exact only below both the job and arc thresholds; otherwise it uses gap insertion plus post-optimization.

### 9. Exact MILP v4 — precedence-propagated time windows

The exact wrapper now uses `milp_v4` while preserving the public KPI label `highs_milp_v2` for compatibility and exposing `engine_revision: v4` separately.

v4 keeps the structural pruning introduced in v3 and additionally propagates safe earliest/latest start windows through the full technology-precedence DAG **before** shift-choice and sequence-arc construction:

- forward earliest-start bounds include minimum feasible upstream processing plus aging/special-spacing lag;
- backward latest-start bounds are propagated only through jobs guaranteed to be present, so optional downstream work cannot incorrectly cut a feasible upstream schedule;
- each machine/shift option is clipped against the propagated window and removed when the intersection is empty;
- machine alternatives with no remaining shift are removed;
- sequence-arc time-window pruning then uses the tighter machine-specific windows;
- fixed start times participate directly in forward/backward propagation.

Normal due dates remain **soft** because tardiness is a modeled penalty; v4 does not silently convert them into hard deadlines. The repository includes direct regression tests for mandatory-chain propagation and optional-downstream safety.

The previous v3 small-case benchmark was `OPTIMAL` with objective **108,603**, MIP gap **0.0**, about **369 variables / 235 binary variables / 777 constraints**. Exact-v4 model-size/runtime figures remain pending until a normal trusted full runner is available; the v4 pruning is intended to preserve the feasible set while eliminating impossible windows/arcs.

### 10. Deterministic synthetic backtesting

v2 now includes a reproducible synthetic-data and stress-testing layer:

- seed-controlled generator (`seed=1405` for the frozen reference suite);
- 42 generated planning days;
- six regimes: normal, peak, downtime, tight due, shared inventory and material delay;
- 72-hour rolling horizon per synthetic day;
- scenario fields for demand, due times, product priority, usable inventory, material release and downtime;
- daily baseline-vs-deeper-search comparison;
- every-seventh-day disruption/replanning replay;
- committed manifest, representative scenarios, daily reference results, replan results and aggregate summary.

The archived-v1 compatibility reference returned valid schedules for 42/42 baseline and 42/42 deeper-search runs, with the deeper search producing a lower composite score on 41/42 days and about **30.5% mean composite-score improvement**. Mean tardiness changed from about **148,557 s/day to 95,807 s/day**, and total unscheduled batches across the suite changed from **32 to 2**.

These figures are deliberately labeled `legacy_compat`: they are reproducible development evidence from the archived runner, **not current-v2 benchmark certification and not evidence of factory savings**. The archived replan test also exposed the old freeze defect: only 1/6 disruption cases preserved every frozen job. Current v2 acceptance requires exact frozen-job preservation, which is why this negative result is kept in the repository.

Full methodology, commands, regime definitions, limitations and production acceptance gates are in [`SYNTHETIC_BACKTESTING.md`](SYNTHETIC_BACKTESTING.md).

## Default dispatch policy

```yaml
engine: auto
exact_job_threshold: 40
exact_arc_threshold: 1800
solver_time_limit_sec: 120
mip_rel_gap: 0.02
heuristic_restarts: 100
local_search_enabled: true
local_search_radius: 10
local_search_passes: 12
local_search_cross_machine: true
pair_swap_enabled: true
pair_swap_passes: 3
pair_swap_max_distance: 0
product_priority: {}
```

These are operational tuning parameters, not scientific constants. They must be calibrated on the target planning PC using historical daily scenarios.

## Result-status semantics

- `OPTIMAL`: HiGHS proved optimality for the exact model.
- `LIMIT_REACHED`: HiGHS returned an incumbent but did not prove the requested gap before the limit.
- `HEURISTIC_FEASIBLE`: validated fast incumbent; no exact optimality claim.
- `HEURISTIC_LOCAL_IMPROVED`: validated incumbent improved by local search; no global optimality claim.
- `HEURISTIC_INFEASIBLE`: mandatory work or hard fixed requirements could not be scheduled by the heuristic path.

## Regression gate

The branch currently contains **22 regression tests** across five test modules:

- 12 optimizer/replanning/preflight tests;
- 2 shared-inventory allocation tests;
- 1 pair-swap quality test;
- 2 propagated-time-bound tests;
- 5 deterministic synthetic-generation/solve tests.

The synthetic tests cover deterministic generation, six-regime coverage, field/time-range sanity, activation of shared BHLVX competition, and solve+validator smoke tests on generated scenarios.

Because the private-repository GitHub runner has intermittently failed before allocating workflow steps, **22 tests present is not the same claim as 22/22 current-v2 CI passed**. The archived local snapshot passed its own 9/9 suite after the synthetic test module was added; a normal trusted current-v2 run remains a merge gate.

## Benchmark observed during development

| Case | Engine | Jobs | Batches | Result | Unscheduled | Tardiness | Approx. wall time* |
|---|---|---:|---:|---|---:|---:|---:|
| small | HiGHS MILP v3 baseline | 14 | 238 | OPTIMAL | 0 | 0 | ~0.2–0.3 s |
| stress incumbent | gap-insertion v2 | 52 | 1,739 | HEURISTIC_FEASIBLE | 0 | 0 | ~1.2 s |
| stress after insertion search | gap insertion + insertion/relocation search | 52 | 1,739 | HEURISTIC_LOCAL_IMPROVED | 0 | 0 | ~4.2–4.5 s |
| stress final | + pair-swap search | 52 | 1,739 | HEURISTIC_LOCAL_IMPROVED | 0 | 0 | ~5.2 s total |

`*` Development-environment measurement only; not a production SLA. Exact-v4 numbers are intentionally not substituted for v3 until a trusted full run executes.

On the stress case, the operational objective improved from **316,486 to 215,981** (about **31.76%**). Heavy A-machine adjacencies dropped from **2 to 0**, sequence setup from **6,420 s to 6,240 s**, and makespan from **216,165 s to 215,669 s**, while preserving zero unscheduled batches, zero tardiness and independent validation with zero errors.

## Synthetic reference files

The committed synthetic assets are intentionally auditable:

- `synthetic/reference_manifest_42d.json`
- `synthetic/reference_scenarios/*.yaml`
- `synthetic/reference_results_legacy_compat.json`
- `synthetic/reference_daily_results_legacy_compat.csv`
- `synthetic/reference_replan_results_legacy_compat.csv`

The complete 42-day scenario set can be regenerated rather than storing dozens of generated YAML files:

```bash
python scripts/generate_synthetic_suite.py --out synthetic/generated --days 42 --seed 1405
python scripts/run_synthetic_backtest.py --suite synthetic/generated --out synthetic/results --replan-every 7
```

## CI note

At the time of this development pass, GitHub Actions on the private repository has intermittently failed before workflow steps are allocated (`steps=[]`). This is tracked separately and is not evidence that the Python regression suite itself failed. Merge should still wait for a normal hosted run or an equivalent trusted current-v2 execution.

## Next optimization work

1. run the frozen current-v2 regression + exact-v4 benchmark suite on a trusted runner;
2. replay the synthetic 42-day suite directly on current v2 and freeze a second result set distinct from `legacy_compat`;
3. benchmark direct `highspy` MIP starts when deployment can install it;
4. calibrate rescheduling penalties and shared-inventory priority policy from planner feedback;
5. replace synthetic distributions with 4–8 weeks of real demand/WIP/downtime/inventory/planner history;
6. compare against CP-SAT and, if available, a commercial scheduling solver.

## Production-readiness gate

Do not call v2 production-ready until unresolved items in `DATA_ISSUES.md` are confirmed, P0 data in `DATA_REQUIREMENTS_FA.md` is supplied, historical schedules are replayed, service/tardiness/setup/utilization/planner overrides are compared against actual operations, breakdown/replanning scenarios are tested with real WIP, and acceptable solve-time plus schedule-stability thresholds are established on target hardware.
