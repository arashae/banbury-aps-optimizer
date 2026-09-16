# Banbury APS Model v2

## Purpose

Version 2 upgrades the prototype from a static production scheduler to a rolling-horizon APS/replanning engine. The mathematical plant rules in `docs/MODEL.md` still apply; this document describes the additional operational layer used when a running plant must be rescheduled without destroying the executable part of the current plan.

## What changed from v1

1. **Planned downtime and breakdown windows** are represented explicitly through `machine_downtime` and subtracted from nominal shifts before solving.
2. **Freeze horizon**: jobs from a baseline schedule that start before `freeze_until_sec` are converted to hard fixed jobs.
3. **Baseline schedule**: the previous plan can be supplied to measure schedule nervousness and later support soft stability costs.
4. **Gap insertion heuristic**: the large-instance engine can insert jobs before and between existing/frozen jobs instead of only appending at the machine tail.
5. **Mandatory-demand semantics**: a heuristic solution is no longer labelled successful when a mandatory job was dropped.
6. **Calendar-fit preprocessing** removes machine alternatives on which a job cannot physically fit in any effective working window.
7. **Independent validation** now checks effective calendars, release times, frozen jobs, mandatory coverage, precedence/aging, sequence-dependent setup, and batch accounting.

## Rolling-horizon input

### Nominal shifts

```yaml
shifts:
  A:
    - {start_sec: 0, end_sec: 25200}
```

### Downtime

```yaml
machine_downtime:
  A:
    - {start_sec: 10000, end_sec: 11800}
```

The preprocessing layer computes:

`effective working windows = nominal shift windows - downtime windows`.

A job must fit completely inside one effective window.

### Baseline and freeze

```yaml
freeze_until_sec: 7200
baseline_schedule:
  JKU__S1__CJKUX__L1:
    machine: A
    start_sec: 3600
```

Every baseline job with `start_sec < freeze_until_sec` becomes a hard anchor. For the heuristic engine the anchor must contain both machine and start time. The exact MILP receives the same anchors through its existing `fixed_jobs` mechanism.

## V2 large-instance algorithm

The large-instance engine is a multi-start precedence-aware **gap-insertion list scheduler**.

For each ready job it computes:

- release time from material readiness;
- release induced by all scheduled predecessors and aging lags;
- a latest finish when a frozen/scheduled successor already exists;
- all eligible machine alternatives;
- all feasible insertion positions inside every effective shift;
- sequence-dependent setup before and after the candidate insertion;
- critical-path/due-date slack;
- emergency-machine penalties;
- optional schedule-stability penalties.

A candidate insertion between jobs `i` and `k` is feasible when

`start_j >= end_i + setup(i,j)`

and

`end_j + setup(j,k) <= start_k`,

while the complete job interval remains inside one effective shift.

This lets the solver use capacity holes that v1 could not use.

## Exact MILP interaction

`optimizer.solve_auto()` normalizes the scenario before calling either engine. Therefore the existing HiGHS MILP now receives downtime-adjusted shift windows and freeze-derived `fixed_jobs` without duplicating calendar logic inside the formulation.

The exact engine remains preferred for small/medium instances where proving optimality or obtaining a MIP gap is useful. The gap-insertion engine remains preferred for large rolling-horizon instances where a validated executable answer within seconds/minutes is more important than a global proof.

## Solution validity versus optimality

The statuses have distinct meanings:

- `OPTIMAL`: HiGHS proved optimality for the exact MILP.
- `LIMIT_REACHED`: HiGHS returned an incumbent before the configured time/gap target.
- `HEURISTIC_FEASIBLE`: the large-instance engine produced a schedule that satisfies the validator; no global optimality claim is made.
- `HEURISTIC_INFEASIBLE`: at least one mandatory job could not be placed or a hard fixed anchor was invalid.

Production use should require `validation.valid == true` regardless of engine.

## Replanning stability

The v2 heuristic already computes:

- total start-time deviation from the baseline;
- number of baseline machine changes;
- number of frozen jobs.

The corresponding objective hooks are `reschedule_start_sec` and `reschedule_machine`. They default to zero unless configured in `objective_weights`. This keeps the current behavior backward-compatible while allowing a later factory-calibrated stability policy.

## Recommended objective hierarchy

Operationally the objective should be treated as a hierarchy, not as a single business KPI:

1. respect hard safety/process/calendar constraints;
2. satisfy mandatory demand;
3. minimize due-date lateness;
4. avoid emergency machine assignments;
5. reduce destructive replanning changes;
6. reduce sequence-dependent cleaning/setup;
7. compact the remaining schedule / reduce makespan.

The current implementation approximates this hierarchy with separated penalty weights. A future exact-engine upgrade can solve these levels lexicographically in successive MILPs when runtime permits.

## Next optimization steps

The highest-value next changes after v2 are:

1. sparse exact-MILP sequencing arcs using temporal/precedence dominance;
2. heuristic local search (relocate, swap, 2-opt-like sequence moves) after construction;
3. warm-start/cutoff coupling between heuristic and exact engine;
4. WIP representation for batches already started or partially completed;
5. explicit crew/lab/QC secondary resources if plant data confirms they are capacity limiting;
6. historical replay benchmark over at least 4–8 weeks of actual production data;
7. calibrated multiobjective weights from planner decisions and service-level economics.
