# Continuous capacity windows and adaptive job sizing

This document defines the scheduling semantics introduced after hierarchical-v3 exact MILP v5.

## 1. Continuous capacity windows

Start times were already continuous decision variables in both exact and heuristic scheduling. The earlier restriction was different: every generated job had to fit entirely inside one solver-facing shift/window, even when two availability windows touched with no physical gap between them.

With:

```yaml
continuous_capacity_windows: true
```

touching or overlapping available intervals are normalized into one maximal continuous capacity block **after downtime is subtracted**.

Example:

```text
input availability: [0,1000] [1000,2000]
normalized block:    [0,2000]
```

Several jobs may occupy the same block sequentially, and a single job may cross the former 1000-second bookkeeping boundary.

A real positive gap is never bridged:

```text
input availability: [0,1000] [1200,2000]
normalized blocks:  [0,1000] [1200,2000]
```

Likewise, downtime remains hard unavailable capacity. If downtime `[900,1100]` is subtracted from `[0,2000]`, the effective calendar remains `[0,900]` and `[1100,2000]`; no job is allowed to run through the outage.

### Shift-extension compatibility

The 420/440/460/480 extension policy prices capacity by nominal shift. While `shift_extension_policy.enabled=true`, nominal shift boundaries are therefore preserved so exact-v5 extension-tier accounting remains unambiguous. Continuous merging is applied when tier pricing is disabled. Extending priced-tier accounting to jobs that intentionally span multiple nominal shifts is a separate model change and must not be approximated silently.

## 2. Bounded adaptive lot sizing

The old generator used only a maximum batches-per-priority limit and greedily emitted maximum-sized jobs. This could leave an operationally undesirable tiny final job, for example:

```text
total = 22, max = 10  ->  10, 10, 2
```

The new lot-sizing policy supports a minimum and maximum batches per generated job. The lot sizes are chosen by an exact bounded integer partition before the scheduling model is built.

Configuration:

```yaml
lot_sizing_policy:
  enabled: true
  default_min_batches_per_job: 3
  default_max_batches_per_job: 15
  by_compound:
    GHSUW: {min_batches_per_job: 4, max_batches_per_job: 10}
    GHTUW: {min_batches_per_job: 3, max_batches_per_job: 15}
```

The existing plant maximum (`max_batches_per_priority`, Final default, rework default, and calendar-fit maximum) remains a hard upper bound. A configured max can tighten it but cannot relax it.

### Exact subproblem

For total required quantity `Q`, minimum `L`, maximum `U`, the lot-sizing layer chooses integer job quantities `q_j` satisfying:

```text
sum_j q_j = Q
L <= q_j <= U
q_j integer
```

Primary objective: minimize the number of generated jobs.

Secondary deterministic tie-break: make earlier jobs as large as possible while reserving at least `L` batches for every remaining job.

Thus:

```text
Q=22, L=5, U=10  ->  10, 7, 5
Q=27, L=4, U=10  ->  10, 10, 7
Q=23, L=3, U=15  ->  15, 8
```

If no exact partition exists, model construction fails explicitly rather than creating an undersized job. Example: `Q=5, L=3, U=3` has no valid partition.

Setting:

```yaml
lot_sizing_policy:
  enabled: false
```

restores the legacy max-only splitting behavior.

## 3. What is decided where

The new batch counts are model-driven, but deliberately separated into two layers:

1. **bounded lot-sizing layer** chooses how many jobs to create and how many batches each job contains;
2. **APS scheduling layer** chooses whether optional jobs are produced, machine assignment, start/end times, sequence, setup, overtime tier, and all hierarchical-v3 objectives.

This separation preserves the current route-overlap/aging/precedence proof structure, which is constructed from fixed lot quantities. Making every `q_j` a variable inside MILP v5 itself would require a larger variable-flow reformulation of route-stage overlap and precedence; that should be implemented only with matching exact-flow and validator semantics, not by weakening the existing correctness contract.

## 4. Replanning / frozen jobs

Generated job IDs remain deterministic for a fixed input state and lot-sizing policy. Changing min/max lot-size rules can change the number or identity of generated lots. Therefore a replan with frozen baseline jobs must use the same active lot-sizing policy unless operations intentionally accepts a new plan identity outside the freeze horizon.

## 5. Implementation map

The behavior is intentionally centralized:

- `banbury_aps/preprocess.py`
  - `merge_contiguous_windows(...)` merges only touching/overlapping availability;
  - `effective_shifts(...)` subtracts downtime first, then applies continuous merging when compatible with extension-tier accounting.
- `banbury_aps/lot_sizing.py`
  - `lot_size_bounds(...)` resolves global/per-compound minimum and maximum quantities while preserving plant/calendar hard maxima;
  - `adaptive_split_qty(...)` computes the minimum-job exact bounded integer partition.
- `banbury_aps/core.py`
  - route jobs, direct requirements and line-rework jobs all call the same adaptive lot-sizing layer.
- `scenario_template.yaml`
  - documents the supported configuration contract.

No change is made to the 13-level `hierarchical_v3` ordering. The generated job universe is changed before the existing scheduling model is built.

## 6. Regression coverage and evidence

Focused regressions live in:

```text
tests/test_continuous_windows_and_lot_sizing.py
```

They cover:

1. a job crossing a touching bookkeeping boundary;
2. a real downtime interval remaining a hard gap;
3. remainder rebalancing (`22 -> 10,7,5` under bounds `5..10`);
4. compound-specific bounds;
5. explicit failure for an impossible bounded partition;
6. legacy max-only splitting when the policy is disabled.

The tests are part of the repository, but test presence is not equivalent to executed CI evidence. The feature merge did not produce a usable hosted Actions run/status, so no hosted full-suite pass is claimed for that commit. Production/release evidence still requires an actually executed trusted regression run.

## 7. Persian reference

The Persian companion specification is:

```text
docs/CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md
```
