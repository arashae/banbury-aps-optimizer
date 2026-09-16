# Optimizer v2 — industrial replanning and fast post-optimization

## Why v2 exists

The v1 prototype proved that the plant rules can be represented and that both an exact HiGHS MILP and a fast heuristic can return validated schedules. v2 focuses on the operational problem that matters in production: **replanning a running Banbury schedule after reality changes without destroying the part of the plan that operators are already executing**, while improving sequence quality within a few seconds on large cases.

## Main changes

### 1. Effective machine calendar

`machine_downtime` is subtracted from the nominal shift calendar before job generation and placement. Downtime can represent maintenance, breakdowns, QC holds, operator unavailability or any other hard machine block.

This is intentionally applied before lot generation as well: downtime can split a nominal shift into smaller usable windows, changing the maximum priority size that can physically fit. The independent validator checks the same effective calendar.

### 2. Baseline schedule + freeze window

A previous schedule can be passed as `baseline_schedule`. When `freeze_until_sec` is set, baseline jobs starting before that time are converted to hard fixed jobs.

This gives rolling-horizon replanning semantics:

- already-started / imminent work stays fixed;
- later work can move;
- precedence, aging, setup and machine eligibility are rechecked after the change.

Both the exact and heuristic engines use the same public scenario-normalization layer.

### 3. Gap-insertion heuristic

The v1 large-instance heuristic appended every new job to the tail of a machine. That is fast, but poor for replanning because a frozen job in the future creates unused space before it.

v2 uses **gap insertion**. For every candidate placement it searches before, between and after existing/frozen work across every effective shift on every feasible machine. Both setup before the inserted job and setup after it are checked.

### 4. Constraint-guided local search

Large auto cases now receive a second optimization phase after the multi-start incumbent is built. The local search explores same-machine insertion moves and optional cross-machine relocations.

A move is **never accepted from objective value alone**. Every candidate sequence is reconstructed from scratch and checked against:

- technology precedence;
- aging and the special 120-minute spacing rule;
- release/material-readiness times;
- shift and downtime calendars;
- sequence-dependent setup/cleaning;
- machine eligibility;
- frozen jobs and fixed starts.

The search is deterministic for reproducibility. It reports the initial/final operational score, number of evaluated moves, accepted moves and objective decomposition.

`HEURISTIC_LOCAL_IMPROVED` means the validated heuristic incumbent was improved by this local search. It **does not** mean that global optimality was proved.

### 5. Schedule-stability metrics

When a baseline exists, v2 reports `baseline_start_deviation_sec`, `baseline_machine_changes` and the number of frozen jobs. Non-zero stability weights should be calibrated with planners rather than guessed.

### 6. Stronger feasibility semantics

A heuristic result is marked unsuccessful when a mandatory lot is left unscheduled. The validator explicitly checks downtime-aware calendars, release times, frozen machine/start, machine sequence/setup, aging/special spacing, batch accounting and priority limits.

### 7. Complexity-aware auto solver selection

The dominant growth term in the current exact formulation is the sequencing arc set. Before building the full MILP, v2 estimates generated jobs, feasible assignments, candidate jobs per machine, directed sequencing arcs and jobs with no feasible machine.

`engine: auto` runs the exact solver only when both `exact_job_threshold` and `exact_arc_threshold` are satisfied. Otherwise it runs gap-insertion followed by constraint-guided local search.

### 8. Exact-MILP pruning

The v2 exact formulation removes machine/shift alternatives that cannot physically fit, fixed-machine alternatives that are impossible, sequencing arcs that contradict transitive technology precedence, and contradictory arcs between fully fixed jobs. Big-M values are also reduced relative to v1.

On the included small benchmark, the first v2 pruning pass reduced the model from approximately **380 variables / 810 constraints** in v1 to **369 variables / 777 constraints** while retaining an optimal validated schedule. The stress MILP is intentionally routed to the hybrid path because a short full exact run can consume its time limit without producing an incumbent.

## Current default dispatch policy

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
```

These are operational tuning parameters, not scientific constants. They should be calibrated on the actual planning PC using historical daily scenarios.

## Result-status semantics

- `OPTIMAL`: HiGHS proved optimality for the exact model.
- `LIMIT_REACHED`: HiGHS returned an incumbent but did not prove the requested gap before the limit.
- `HEURISTIC_FEASIBLE`: validated fast incumbent; no exact optimality claim.
- `HEURISTIC_LOCAL_IMPROVED`: validated incumbent improved by constraint-guided local search; no global optimality claim.
- `HEURISTIC_INFEASIBLE`: mandatory work or hard fixed requirements could not be scheduled by the heuristic path.

## Regression gate

The current v2 suite has **11 regression tests** covering:

1. small auto case selects exact HiGHS and remains optimal;
2. stress auto case remains fully served and on time;
3. stress local search does not worsen the incumbent and produces a positive improvement on the frozen benchmark;
4. special final lot limits and 120-minute spacing;
5. plant machine eligibility;
6. insertion before a future frozen job;
7. heuristic downtime avoidance;
8. heuristic freeze-window preservation;
9. exact downtime avoidance;
10. exact freeze-window preservation;
11. downtime-fragmented calendar changes lot splitting consistently.

## Benchmark observed during development

Development-environment measurements on the frozen sample scenarios:

| Case | Engine | Jobs | Batches | Result | Unscheduled | Tardiness | Approx. wall time* |
|---|---|---:|---:|---|---:|---:|---:|
| small | exact HiGHS v2 | 14 | 238 | OPTIMAL | 0 | 0 | ~0.3 s |
| stress incumbent | gap-insertion v2 | 52 | 1,739 | HEURISTIC_FEASIBLE | 0 | 0 | ~1.2 s |
| stress post-optimized | gap insertion + local search | 52 | 1,739 | HEURISTIC_LOCAL_IMPROVED | 0 | 0 | ~4.5 s total |

`*` Development measurement only; not a production SLA.

On the stress case, the operational objective improved from **316,486 to 216,142** (about **31.7%**). The post-optimizer removed heavy A-machine adjacencies from **2 to 0**, reduced sequence setup from **6,420 s to 6,240 s**, and reduced makespan from **216,165 s to 215,830 s**, while preserving zero unscheduled batches, zero tardiness and independent validation with zero errors.

This is the current preferred large-instance path because it improves a feasible schedule in seconds without pretending to prove global optimality.

## Next optimization work

Highest-value next steps:

1. derive tighter job-specific earliest/latest bounds from the full precedence graph and fixed/frozen successors;
2. prune more exact sequencing arcs using those time windows;
3. add a true MIP-start path through direct HiGHS bindings when the deployment environment can install `highspy`;
4. add larger-neighborhood/block optimization on top of the current local search;
5. calibrate rescheduling/stability penalties with planners;
6. run 4–8 weeks of historical rolling-horizon backtests with real WIP, downtime and planner overrides;
7. benchmark the same frozen suite against CP-SAT and, if available, a commercial scheduling solver.

## Production-readiness gate

v2 should not be called production-ready until the team has confirmed every unresolved item in `DATA_ISSUES.md`, supplied the P0 data in `DATA_REQUIREMENTS_FA.md`, replayed historical schedules, compared service/tardiness/setup/utilization/planner overrides against actual operations, tested breakdown/replanning scenarios with real WIP, and established solve-time plus schedule-stability thresholds on the target hardware.
