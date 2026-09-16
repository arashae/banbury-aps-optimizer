# Optimizer v2 — industrial replanning layer

## Why v2 exists

The v1 prototype proved that the plant rules can be represented and that both an exact HiGHS MILP and a fast heuristic can return validated schedules. v2 focuses on the operational problem that matters in production: **replanning a running Banbury schedule after reality changes without destroying the part of the plan that operators are already executing**.

## Main changes

### 1. Effective machine calendar

`machine_downtime` is subtracted from the nominal shift calendar before placement. Downtime can represent maintenance, breakdowns, QC holds, operator unavailability or any other hard machine block.

The independent validator checks the resulting effective calendar, not only the nominal shifts.

### 2. Baseline schedule + freeze window

A previous schedule can be passed as `baseline_schedule`. When `freeze_until_sec` is set, baseline jobs starting before that time are converted to hard fixed jobs.

This gives rolling-horizon replanning semantics:

- already-started / imminent work stays fixed;
- later work can move;
- precedence, aging, setup and machine eligibility are rechecked after the change.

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

These metrics allow a future calibrated objective to trade off theoretical efficiency against operational disruption.

### 5. Stronger feasibility semantics

A heuristic result is now marked unsuccessful when a mandatory lot is left unscheduled. The validator explicitly reports `mandatory_unscheduled` errors.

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

This avoids spending the time limit merely proving a difficult model while a high-quality feasible plan can be constructed in fractions of a second.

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

## Regression tests added in v2

In addition to the original tests, v2 verifies:

1. a job can be inserted before a later frozen job;
2. no production overlaps a machine downtime block;
3. freeze-window jobs keep exactly their baseline machine/start;
4. the original small exact case remains optimal;
5. the large stress case remains feasible, fully served and on time;
6. special priority limits/spacing remain enforced;
7. plant machine-eligibility rules remain enforced.

## Benchmark observed during development

On the included stress scenario (52 generated priorities / 1,739 batches), the v2 gap-insertion engine retained:

- 100% batch service;
- zero tardiness;
- independent validation with zero errors;
- sub-second runtime on the development environment (roughly 0.25 s with 20 restarts).

Runtime depends on hardware, Python/SciPy versions and restart count. These figures are regression evidence, not a production SLA.

## Next optimization work

The next exact-solver iteration should reduce MILP size before model construction, not only rely on HiGHS presolve. Priorities:

1. remove machine assignments that cannot fit any effective shift;
2. avoid sequencing arcs for provably impossible predecessor/successor pairs;
3. derive tighter job-specific time bounds from release, due date and precedence tails;
4. use heuristic schedules as incumbent/warm-start information when supported by the chosen solver interface;
5. add rolling-horizon stability penalties calibrated from planner feedback;
6. benchmark HiGHS against a CP-SAT interval formulation and, if available, a commercial solver on the same frozen test suite.

## Production-readiness gate

v2 should not be called production-ready until the team has:

- confirmed every unresolved item in `DATA_ISSUES.md`;
- supplied the P0 data in `DATA_REQUIREMENTS_FA.md`;
- replayed at least 4–8 weeks of historical schedules;
- compared service, tardiness, setup/cleaning, utilization and planner overrides against the historical plan;
- tested breakdown/replanning scenarios with real WIP and freeze windows;
- established acceptable solve-time and schedule-stability thresholds on the target hardware.
