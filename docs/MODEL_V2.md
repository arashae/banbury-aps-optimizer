# Banbury APS Model v2

## Purpose

Version 2 upgrades the prototype from a static production scheduler to a rolling-horizon APS/replanning engine. The mathematical plant rules in `docs/MODEL.md` still apply; this document describes the operational layer required when a running plant must be rescheduled without destroying the executable part of the current plan.

## What changed from v1

1. **Planned downtime and breakdown windows** are represented explicitly through `machine_downtime` and subtracted from nominal shifts for scheduling capacity.
2. **Stable priority identity**: downtime no longer changes lot sizing or generated job IDs. Lots are generated from the nominal calendar; actual Solver capacity comes from effective windows.
3. **Freeze horizon**: jobs from a baseline schedule that start before `freeze_until_sec` become hard fixed jobs.
4. **Baseline schedule**: the previous plan can be supplied to measure schedule nervousness and support stability costs.
5. **Gap insertion heuristic**: the large-instance engine can insert jobs before and between existing/frozen jobs instead of only appending at the machine tail.
6. **Mandatory-demand semantics**: a heuristic solution is no longer labelled successful when a mandatory job was dropped.
7. **Calendar-fit preprocessing** removes machine alternatives on which a job cannot physically fit in any effective working window.
8. **Exact-MILP sparsification** removes shift binaries that cannot fit a job and sequence arcs that contradict transitive process precedence.
9. **Aging-safe exact time bound** prevents artificial infeasibility when ready-time tardiness exceeds the production horizon because of an aging lag.
10. **Independent validation** checks effective calendars, release times, frozen jobs, mandatory coverage, precedence/aging, sequence-dependent setup, and batch accounting.
11. **Preflight diagnostics** explain malformed input, individual infeasibility, machine-load pressure, and an optimistic critical-path tardiness lower bound before optimization starts.

## Nominal calendar versus effective calendar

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

The scheduling layer computes:

`effective working windows = nominal shift windows - downtime windows`.

A job must fit completely inside one effective window.

The distinction is deliberate:

- **nominal shifts** determine canonical lot/priority sizing;
- **effective shifts** determine where a priority can actually be scheduled.

This avoids changing priority IDs merely because a maintenance event appears in a replan. That is critical for baseline matching, fixed jobs, auditability, and planner handoff.

## Baseline and freeze

```yaml
freeze_until_sec: 7200
baseline_schedule:
  JKU__S1__CJKUX__L1:
    machine: A
    start_sec: 3600
```

Every baseline job with `start_sec < freeze_until_sec` becomes a hard anchor. For the heuristic engine the anchor must contain both machine and start time. The exact MILP receives the same anchors through its `fixed_jobs` mechanism.

## Preflight diagnostics

Before either engine is called, `preflight_diagnostics()` computes inexpensive deterministic checks. The output is stored under `result.kpis.preflight`.

It reports, among other fields:

- malformed/unknown scenario entities;
- jobs with no feasible machine/window;
- effective available seconds per Mixer;
- compulsory load for jobs that have only one machine alternative;
- compulsory utilization by Mixer;
- a global optimistic workload/capacity lower bound;
- an optimistic critical-path completion calculation ignoring machine contention;
- an unavoidable tardiness lower bound when even that optimistic critical path is already late.

These are diagnostics, not a global feasibility proof. A warning such as a high workload lower bound tells the planner where pressure is coming from; the optimizer is still responsible for the detailed schedule.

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

This lets the solver use capacity holes that v1 could not use, including holes around frozen jobs.

## Exact MILP interaction

The exact engine uses the same canonical jobs as the heuristic but creates assignment/shift binaries only for calendar-feasible alternatives. Its working shift set is the downtime-subtracted effective calendar.

Before sequencing variables are created, transitive process precedence is computed. If process precedence already requires `j` before `i`, the impossible machine arc `i -> j` is never created. This preserves the feasible set while reducing binary variables and branch-and-bound work.

The public exact-solver wrapper also enlarges the **internal mathematical time bound** by the largest configured aging lag. It does **not** extend machine shifts. Therefore production remains inside the real planning calendar, while tardiness variables can correctly represent a final ready time after the nominal horizon.

The exact engine remains preferred for small/medium instances where proving optimality or obtaining a MIP gap is useful. The gap-insertion engine remains preferred for large rolling-horizon instances where a validated executable answer within seconds/minutes is more important than a global proof.

## Solution validity versus optimality

The statuses have distinct meanings:

- `OPTIMAL`: HiGHS proved optimality for the exact MILP.
- `LIMIT_REACHED`: HiGHS returned an incumbent before the configured time/gap target.
- `HEURISTIC_FEASIBLE`: the large-instance engine produced a schedule that satisfies its hard construction rules; no global optimality claim is made.
- `HEURISTIC_INFEASIBLE`: at least one mandatory job could not be placed or a hard fixed anchor was invalid.
- `INPUT_INVALID`: preflight found malformed scenario data or another blocking pre-solve condition.

Production use should require `validation.valid == true` regardless of engine.

## Replanning stability

The v2 heuristic computes:

- total start-time deviation from the baseline;
- number of baseline machine changes;
- number of frozen jobs.

The corresponding objective hooks are `reschedule_start_sec` and `reschedule_machine`. They default to zero unless configured in `objective_weights`. This keeps current behavior backward-compatible while allowing a later factory-calibrated stability policy.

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

## Benchmark evidence

The included 1,739-batch stress case is documented in `docs/BENCHMARKS.md`. With 100 restarts in the development environment, v2 preserved zero unscheduled batches and zero tardiness while reducing makespan by **3,814 seconds (63.6 minutes, 1.73%)** versus v1. Runtime increased from roughly 0.22 s to roughly 1.18 s, still far below the project's few-minute operational target.

## Next optimization steps

The highest-value changes after this v2 foundation are:

1. heuristic local search (relocate, swap, sequence moves) after construction;
2. true lexicographic optimization rather than manually separated weighted penalties;
3. WIP representation for batches already started or partially completed;
4. time-phased inventory/WIP releases rather than only ready-at-time-zero usable stock;
5. explicit crew/weighing/lab/QC secondary resources if plant data confirms they are capacity limiting;
6. historical replay benchmark over at least 4–8 weeks of actual production data;
7. calibrated stability and service weights from planner decisions and business costs;
8. stronger exact-MILP temporal dominance and objective cutoff constraints when a heuristic incumbent is available.
