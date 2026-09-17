# Configuration Reference — v2.2

This document describes the public configuration contract. `plant.yaml` contains slow-changing plant/process truth; scenario YAML contains run-specific state and operational/solver policy.

---

# 1. `plant.yaml`

## Plant/master-data blocks

- `machines` — logical mixer identifiers.
- `compounds` — type, per-machine processing times, aging and optional inter-batch settings.
- `routes` — ordered compound stages for each product.
- `route_stage_coefficients` — non-1:1 stage consumption coefficients.
- `line_rework_to_main` — rework-to-main mapping.

## Rule blocks

- `rules.between_priority_sec` — general minimum gap between priorities.
- `rules.default_inter_batch_gap_sec` — default within-priority batch gap.
- `final_default_max_batches_per_priority` — normal Final lot cap.
- `line_rework_max_batches_per_priority` — line-rework lot cap.
- `max_batches_per_priority` — compound-specific lot caps.
- `special_final_120min_compounds` — compounds with special inter-priority separation.
- `special_final_min_separation_sec` — configured separation.
- `b_permissive_master_mode`, `b_extra_masters` — B-line policy.
- `c_normal_compounds`, `c_line_rework_compounds` — C-line policy.
- `duration_fallback_sec` — explicitly provisional processing-time fallbacks.
- `eligibility_overrides` — highest-priority manual machine eligibility override.
- `avoid_consecutive_on_A` — soft sequence preference.
- `line_rework_daily_fraction` — line-rework cap fraction.

## Legacy objective weights

`objective_weights` are still used by the legacy weighted exact/heuristic internals and historical benchmarks.

They are **not** the ordering mechanism for the operational `hierarchical_v2` policy.

---

# 2. Scenario YAML

## Planning horizon

- `horizon_sec`
- `default_due_sec`

All times are seconds from scenario start.

## Objective mode

### Recommended operational mode

```yaml
objective_mode: hierarchical_v2
```

Strict lexicographic service-first comparison.

### Historical/exact benchmark mode

```yaml
objective_mode: legacy_weighted
```

Required when reproducing old scalar objective numbers.

## Solver controls

- `engine`: `auto`, `milp`, `heuristic`, `hybrid`/aliases.
- `exact_job_threshold`
- `exact_arc_threshold`
- `solver_time_limit_sec`
- `mip_rel_gap`
- `heuristic_restarts`
- `heuristic_lookahead_sec`
- `heuristic_seed`
- `hierarchical_candidate_runs`
- `hierarchical_restarts_per_candidate`
- `local_search_enabled`
- `local_search_radius`
- `local_search_passes`
- `local_search_cross_machine`
- `pair_swap_enabled`
- `pair_swap_passes`
- `pair_swap_max_distance`

### Hierarchical candidate semantics

For `hierarchical_v2`, the two hierarchical sampling parameters define the total number of independently ranked constructive candidates:

`evaluated_candidates = hierarchical_candidate_runs * hierarchical_restarts_per_candidate`

Each restart is evaluated directly by the operational lexicographic objective; it is not pre-filtered by the legacy scalar score.

## Demand

- `demand_by_product` — current daily/end-of-day demand.
- `due_by_product_sec` — optional product-specific ready-by time.
- `product_priority` — business priority for shared-inventory allocation; larger value first.

Current model scope is daily demand, not explicit demand-per-shift checkpoints.

## Inventory

- `usable_inventory` — only accepted/aged/available inventory.

Shared inventory is consumed according to:

1. higher product priority;
2. earlier due time;
3. original demand order.

## Materials/readiness

- `release_by_compound_sec`
- `blocked_compounds`

These are the current abstractions for weighing/material readiness.

## Direct/rework requirements

- `direct_requirements`
- `direct_due_sec`
- `line_rework_requested`
- `main_compound_planned_batches`

## Machine availability

### Nominal shifts

```yaml
shifts:
  A:
    - {start_sec: 0, end_sec: 25200}
```

### Downtime

```yaml
machine_downtime:
  A: []
  B: []
  C: []
```

Downtime is subtracted from the capacity calendar before solving and may split one nominal shift into several effective windows.

## Shift-extension policy

Optional 420/440/460/480-minute capacity tiers:

```yaml
shift_extension_policy:
  enabled: false
  tiers:
    - {extra_sec: 0, cost: 0, label: regular_420}
    - {extra_sec: 1200, cost: 1, label: overlap_440}
    - {extra_sec: 2400, cost: 2, label: cooperation_460}
    - {extra_sec: 3600, cost: 3, label: overlap_plus_cooperation_480}
```

The example costs are relative placeholders unless the plant provides calibrated values.

Important implementation detail: when downtime splits a nominal shift, overtime usage is mapped back to the nominal shift **by clock time**, not by the effective solver-facing shift index.

## Emergency switches

- `allow_emergency_binvx_on_c`
- `allow_emergency_line_rework_on_b`

Keep false unless emergency routing is operationally authorized.

## Replanning / schedule stability

- `baseline_schedule`
- `freeze_until_sec`
- `fixed_jobs`

`baseline_schedule` can be either a mapping keyed by job ID or a list of schedule rows.

Jobs beginning before `freeze_until_sec` are materialized as fixed jobs.

## Coverage policy

```yaml
coverage_policy:
  enabled: false
```

This must remain false in v2.2. Enabling it intentionally fails fast until route-safe optional surplus generation exists.

## Exact compatibility override

```yaml
allow_legacy_exact_for_hierarchical: false
```

Keep false operationally. If true, `auto` may use MILP v4 under a hierarchical scenario even though MILP v4 optimizes the legacy scalar objective. This option is for controlled research/diagnostic use, not an exact hierarchical-optimality claim.

---

# 3. Example operational skeleton

```yaml
horizon_sec: 86400
default_due_sec: 86400
allow_unmet: true
engine: auto
objective_mode: hierarchical_v2

heuristic_seed: 1405
hierarchical_candidate_runs: 12
hierarchical_restarts_per_candidate: 8
local_search_enabled: true
pair_swap_enabled: true

shift_extension_policy:
  enabled: false
  tiers:
    - {extra_sec: 0, cost: 0, label: regular_420}
    - {extra_sec: 1200, cost: 1, label: overlap_440}
    - {extra_sec: 2400, cost: 2, label: cooperation_460}
    - {extra_sec: 3600, cost: 3, label: overlap_plus_cooperation_480}

coverage_policy:
  enabled: false

machine_downtime:
  A: []
  B: []
  C: []

product_priority: {}
usable_inventory: {}
release_by_compound_sec: {}
baseline_schedule: {}
freeze_until_sec: null
fixed_jobs: {}
```

---

# 4. Benchmark configuration rule

The included small/stress benchmark scenarios explicitly use `legacy_weighted` so historical scalar results remain comparable.

Do not remove that setting merely because `hierarchical_v2` is now the operational default.

---

# 5. Data-quality rule

Configuration can only encode values that are known or deliberately provisional. Every unresolved plant value must remain documented in `DATA_ISSUES.md` and should have an owner/source before production deployment.

For the authoritative field-level acquisition plan, see `DATA_REQUIREMENTS_FA.md`.