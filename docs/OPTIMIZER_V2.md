# Optimizer v2 — industrial replanning layer

## Why v2 exists

The v1 prototype proved that the plant rules can be represented and that both an exact HiGHS MILP and a fast heuristic can return validated schedules. v2 focuses on the operational problem that matters in production: **replanning a running Banbury schedule after reality changes without destroying the part of the plan that operators are already executing**.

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

v2 uses **gap insertion**. For every candidate placement it searches:

1. before the first job in a shift;
2. between already scheduled/frozen jobs;
3. after the last job;
4. across every effective shift on every feasible machine.

Both the setup before the inserted job and the setup needed after it are checked.

### 4. Schedule-stability metrics

When a baseline exists, v2 reports:

- `baseline_start_deviation_sec`;
- `baseline_machine_changes`;
- number of `frozen_jobs`.

The metrics are reported now; non-zero stability weights should be calibrated with planners rather than guessed.

### 5. Stronger feasibility semantics

A heuristic result is marked unsuccessful when a mandatory lot is left unscheduled. The validator explicitly reports `mandatory_unscheduled` errors.

The validator also checks:

- downtime-aware calendars;
- release times;
- frozen machine and start time;
- machine sequence/setup;
- aging and special spacing;
- batch accounting and priority limits.

### 6. Complexity-aware auto solver selection

The dominant growth term in the current exact formulation is the sequencing arc set. v2 estimates, before building the full MILP:

- number of generated jobs;
- feasible machine assignments;
- candidate jobs per machine;
- estimated directed sequencing arcs;
- jobs with no feasible machine.

`engine: auto` runs the exact solver only when both `exact_job_threshold` and `exact_arc_threshold` are satisfied. Otherwise it goes directly to the fast gap-insertion engine.

This avoids spending the time limit merely proving a difficult model while a validated feasible plan can be constructed much faster.

### 7. First exact-MILP pruning pass

The v2 exact formulation performs structural pruning before calling HiGHS:

- machine assignments that cannot fit an effective shift are removed;
- shift-choice variables that cannot contain a lot are not created;
- a fixed machine can remove all other assignment variables for that job;
- sequencing arcs that contradict transitive technology precedence are removed;
- contradictory arcs between two fully fixed jobs are removed;
- Big-M values are reduced relative to the v1 formulation.

On the included small benchmark, this reduced the model from approximately **380 variables / 810 constraints** in v1 to **369 variables / 777 constraints** in the first v2 pruning pass while retaining the same optimal validated schedule. On the stress construction the first pruning pass reduced the model from approximately **2,428 variables / 6,069 constraints** to **2,235 variables / 5,535 constraints**. The stress MILP is still intentionally routed to the hybrid engine because exact search can consume the time limit without finding an incumbent.

## Current default dispatch policy

```yaml
engine: auto
exact_job_threshold: 40
exact_arc_threshold: 1800
solver_time_limit_sec: 120
mip_rel_gap: 0.02
heuristic_restarts: 100
```

The thresholds are operational parameters, not scientific constants. They should be calibrated on the actual planning PC using historical daily scenarios.

## Regression gate

The current v2 development suite has **nine regression tests**. It covers:

1. the small auto case selects exact HiGHS and remains optimal;
2. the stress auto case selects the hybrid engine and remains fully served/on-time;
3. special final priority-size and 120-minute spacing rules;
4. plant machine-eligibility rules;
5. insertion into a gap before a later frozen job;
6. downtime avoidance by the heuristic engine;
7. exact preservation of baseline jobs inside the heuristic freeze window;
8. downtime avoidance by the exact engine;
9. exact preservation of a valid freeze window by the exact engine.

A reconstructed branch-level test run on the development environment passed **9/9** tests.

## Benchmark observed during development

With the current default restart count, a reconstructed v2 run produced:

| Case | Engine | Jobs | Batches | Result | Unscheduled | Tardiness | Wall time* |
|---|---|---:|---:|---|---:|---:|---:|
| small | exact HiGHS v2 | 14 | 238 | OPTIMAL | 0 | 0 | ~0.30 s |
| stress | gap-insertion v2 | 52 | 1,739 | HEURISTIC_FEASIBLE | 0 | 0 | ~1.06 s |

`*` Development-environment measurement only; not a production SLA. Runtime depends on hardware, Python/SciPy versions and restart count.

The stress case is a useful illustration of the dispatch policy: the hybrid engine provides a fully served validated schedule quickly, while a short exact run on the same construction may spend the entire limit without producing an incumbent.

## Next optimization work

The highest-value next steps are:

1. derive tighter job-specific earliest/latest bounds from the complete precedence graph and due dates;
2. prune sequencing arcs using those time windows, not only technology/fixed-order logic;
3. evaluate a direct `highspy` integration so the hybrid schedule can seed HiGHS as a MIP start; the SciPy `milp` wrapper does not currently expose that workflow;
4. calibrate schedule-stability penalties from planner feedback instead of inventing weights;
5. add historical rolling-horizon backtests with real WIP, downtime and planner overrides;
6. benchmark the same frozen test suite against a CP-SAT interval formulation and, if available, a commercial solver.

## Production-readiness gate

v2 should not be called production-ready until the team has:

- confirmed every unresolved item in `DATA_ISSUES.md`;
- supplied the P0 data in `DATA_REQUIREMENTS_FA.md`;
- replayed at least 4–8 weeks of historical schedules;
- compared service, tardiness, setup/cleaning, utilization and planner overrides against the historical plan;
- tested breakdown/replanning scenarios with real WIP and freeze windows;
- established acceptable solve-time and schedule-stability thresholds on the target hardware.
