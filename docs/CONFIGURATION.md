# Configuration Reference

## `plant.yaml`

### Plant/master-data blocks
- `machines`: logical mixer identifiers.
- `compounds`: type, per-machine processing times, aging, optional batch-gap settings.
- `routes`: ordered compound stages for each product.
- `route_stage_coefficients`: non-1:1 conversion/consumption coefficients.
- `line_rework_to_main`: rework-to-main mapping.

### Policy blocks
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
- `objective_weights`: service/tardiness/makespan/setup/emergency preferences.

Example explicit override:

```yaml
eligibility_overrides:
  CIKUX: [A, B]
```

## Scenario YAML

### Planning horizon
- `horizon_sec`
- `default_due_sec`

All times are seconds from scenario start.

### Solver controls
- `engine`: `auto`, `milp`, `heuristic`
- `exact_job_threshold`
- `solver_time_limit_sec`
- `mip_rel_gap`
- `heuristic_restarts`
- `heuristic_lookahead_sec`
- `heuristic_seed`

### Operational state
- `shifts`: availability windows; downtime is represented by splitting/removing windows.
- `demand_by_product`
- `usable_inventory`
- `due_by_product_sec`
- `release_by_compound_sec`
- `blocked_compounds`
- `direct_requirements`
- `line_rework_requested`
- `main_compound_planned_batches`
- `fixed_jobs`

### Emergency switches
- `allow_emergency_binvx_on_c`
- `allow_emergency_line_rework_on_b`

For the authoritative field-level collection plan, see `DATA_REQUIREMENTS_FA.md`.
