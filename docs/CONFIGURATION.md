# Configuration Reference

## `plant.yaml`

### Plant/master-data blocks
- `machines`: logical mixer identifiers.
- `compounds`: type, per-machine processing times, aging, optional batch-gap settings.
- `routes`: ordered compound stages for each product.
- `route_stage_coefficients`: non-1:1 conversion/consumption coefficients.
- `line_rework_to_main`: rework-to-main mapping.

### Plant policy blocks
- `rules.between_priority_sec`: general minimum gap between priorities.
- `rules.default_inter_batch_gap_sec`: default within-priority batch gap.
- `final_default_max_batches_per_priority`, `line_rework_max_batches_per_priority`, `max_batches_per_priority`: lot-size caps.
- `special_final_120min_compounds`, `special_final_min_separation_sec`: special Final spacing.
- `b_permissive_master_mode`, `b_extra_masters`: B-line policy.
- `c_normal_compounds`, `c_line_rework_compounds`: C-line policy.
- `duration_fallback_sec`: explicitly provisional processing-time fallbacks.
- `eligibility_overrides`: highest-priority manual assignment policy.
- `avoid_consecutive_on_A`: soft sequence preference.
- `line_rework_daily_fraction`: rework fraction cap.
- `objective_weights`: **legacy scalar / exact-MILP weights**. These remain for frozen benchmarks and MILP v4; they are not the operational `hierarchical_v2` priority order.

Example explicit override:

```yaml
eligibility_overrides:
  CIKUX: [A, B]
```

## Scenario YAML

All times are seconds from scenario start unless documented otherwise.

### Planning horizon and demand
- `horizon_sec`
- `default_due_sec`
- `demand_by_product`: current model scope is end-of-day/daily demand.
- `due_by_product_sec`: optional product-specific final ready-time.
- `product_priority`: business/dispatch priority. Larger value is higher priority. It is also used before due time when shared usable intermediates are allocated.

A longer shift (440/460/480 min) changes **capacity**, not demand granularity. Per-shift demand is future scope and would require explicit shift checkpoint quantities/due times.

### Objective policy

`objective_mode` supports two important modes:

- `hierarchical_v2` — current operational default. Candidate schedules are compared lexicographically: hard feasibility, service shortage, maximum normalized product shortage, tardiness, shift-extension cost, emergency/soft-policy use, replanning stability, setup, makespan.
- `legacy_weighted` — historical scalar objective retained for reproducibility and the current exact MILP benchmark.

Important: MILP v4 proves optimality only for `legacy_weighted`. With `hierarchical_v2`, `engine: auto` intentionally uses the hierarchical hybrid path unless `allow_legacy_exact_for_hierarchical: true` is explicitly set.

Controls:

```yaml
objective_mode: hierarchical_v2
hierarchical_candidate_runs: 10
hierarchical_restarts_per_candidate: 8
allow_legacy_exact_for_hierarchical: false
```

`hierarchical_candidate_runs` controls how many deterministic construction seeds are compared by the strict operational key. `hierarchical_restarts_per_candidate` controls construction effort inside each candidate.

### Solver controls
- `engine`: `auto`, `milp`, `heuristic`, `hybrid`/`local`.
- `exact_job_threshold`: auto exact-size gate for compatible objectives.
- `exact_arc_threshold`: estimated sequencing-complexity gate.
- `solver_time_limit_sec`
- `mip_rel_gap`
- `heuristic_restarts`
- `heuristic_lookahead_sec`
- `heuristic_seed`
- `local_search_enabled`, `local_search_radius`, `local_search_passes`, `local_search_cross_machine`
- `pair_swap_enabled`, `pair_swap_passes`, `pair_swap_max_distance`

`engine: heuristic` is the low-level constructive engine. Operational `auto`/`hybrid` with `hierarchical_v2` performs multi-candidate hierarchical selection and then guarded local improvement.

### Shift/calendar state

`shifts` stores the regular machine availability windows. Downtime is specified separately and subtracted before solve:

```yaml
machine_downtime:
  A: []
  B:
    - {start_sec: 12000, end_sec: 15000}
  C: []
```

#### Optional 420/440/460/480-minute extension

The supplied plant note allows four availability tiers. The scenario can expose them as:

```yaml
shift_extension_policy:
  enabled: false
  tiers:
    - {extra_sec: 0,    cost: 0.0, label: regular_420}
    - {extra_sec: 1200, cost: 1.0, label: overlap_440}
    - {extra_sec: 2400, cost: 2.0, label: cooperation_460}
    - {extra_sec: 3600, cost: 3.0, label: overlap_plus_cooperation_480}
```

When enabled, a regular window may extend only up to the configured maximum, never past the next nominal shift start or planning horizon. Policy reporting charges the smallest tier actually reached by production.

The numeric costs above are placeholders; the source material does not provide calibrated costs. Keep this feature disabled for operational use until the plant confirms the trade-off.

### Inventory/material state
- `usable_inventory`: only approved, aged, usable stock.
- `release_by_compound_sec`: material/weighing readiness abstraction.
- `blocked_compounds`
- `direct_requirements`
- `direct_due_sec`
- `line_rework_requested`
- `main_compound_planned_batches`

Shared usable intermediates are allocated before lot generation by `product_priority`, then earlier due time, then original input order.

### Coverage / surplus policy

The schema reserves:

```yaml
coverage_policy:
  enabled: false
  target_days: 2.0
```

This is intentionally **not implemented as production logic yet**. Enabling it currently fails fast. A safe implementation must create the complete upstream route needed by optional surplus batches and account for aging, materials, inventory, expiry and storage; simply creating extra Final batches would be physically invalid.

### Replanning / frozen work
- `fixed_jobs`: explicit hard machine/start fixes.
- `baseline_schedule`: previous plan, either mapping or list of schedule rows.
- `freeze_until_sec`: baseline jobs starting before this time become hard fixed jobs.

This provides a common replanning contract for breakdowns, material delays and future simulation/event-driven control.

### Emergency switches
- `allow_emergency_binvx_on_c`
- `allow_emergency_line_rework_on_b`

Emergency-machine use is lower priority than demand service under `hierarchical_v2` and is reported separately.

## Output objective fields

`result.objective` remains the engine-native scalar for backward compatibility. For operational interpretation use:

```text
kpis.policy_objective.lexicographic_key
kpis.policy_objective.total_service_shortage_batches
kpis.policy_objective.max_shortage_ratio
kpis.policy_objective.total_tardiness_sec
kpis.policy_objective.shift_extension
```

This prevents a scalar value from hiding which operational KPI actually changed.

For the source/model rationale see `OBJECTIVE_POLICY_V22.md`. For the authoritative field-level collection plan see `DATA_REQUIREMENTS_FA.md`.
