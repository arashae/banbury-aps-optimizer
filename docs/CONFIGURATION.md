# Configuration Reference — v2.4.2-dev

This is the current public configuration contract for Banbury APS. `plant.yaml` contains slower-changing process/plant policy; scenario YAML contains run-specific demand, state and solver policy.

## 1. Plant master data

### Core blocks

- `machines` — logical mixer identifiers.
- `compounds` — type, `mix_sec` by mixer, aging and optional inter-batch settings.
- `routes` — ordered compound stages for each demanded product.
- `route_stage_coefficients` — compound batches required per one final-equivalent product batch.
- `line_rework_to_main` — line-rework parent mapping.

### Rule blocks

Common fields include:

- `rules.between_priority_sec`
- `rules.default_inter_batch_gap_sec`
- `rules.max_batches_per_priority`
- `rules.final_default_max_batches_per_priority`
- `rules.line_rework_max_batches_per_priority`
- `rules.special_final_120min_compounds`
- `rules.special_final_min_separation_sec`
- `rules.b_extra_masters`, `rules.b_permissive_master_mode`
- `rules.c_normal_compounds`, `rules.c_line_rework_compounds`
- `rules.eligibility_overrides`
- `rules.duration_fallback_sec`
- `rules.weighing_heavy_masters`, `rules.weighing_semi_heavy_masters`
- `rules.c_contamination_penalty_compounds`
- `rules.line_rework_daily_fraction`

`objective_weights` are retained for `legacy_weighted` and constructive diagnostics. They do **not** define the ordering of `hierarchical_v3`.

### Heavy/Master-2 scope

`rules.weighing_policy_machines` is not yet a supported restricted-scope override. A restricted value fails fast because plant evidence has not yet resolved whether the rule is A-only or mixer-wide, and exact/audit/heuristic scoped parity is not implemented. Omit the field to preserve the current implementation until issue #7 is resolved.

## 2. Scenario basics

```yaml
horizon_sec: 86400
default_due_sec: 86400
allow_unmet: true
engine: auto
objective_mode: hierarchical_v3
```

All clock values are seconds from scenario start. Public preflight rejects malformed/non-finite values and broken references before model construction.

### Supported engines

- `auto` — complexity-aware routing plus hard-contract overrides.
- `milp` — explicit exact backend selected by objective mode.
- `heuristic` — direct multi-start gap insertion.
- `hybrid`, `matheuristic`, `local` — large-instance improvement portfolio.

### Objective modes

Operational:

```yaml
objective_mode: hierarchical_v3
```

Frozen historical benchmark:

```yaml
objective_mode: legacy_weighted
```

## 3. Exact/auto routing

```yaml
exact_job_threshold: 40
exact_arc_threshold: 1800
solver_time_limit_sec: 120
```

Ordinary `auto` routing uses exact v5 when both size thresholds pass. Larger ordinary soft-due cases use the hierarchical hybrid.

`hard_due_dates: true` is a stronger feasibility contract and currently forces exact MILP regardless of those thresholds.

## 4. Exact v5 proof controls

```yaml
lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

- `lexicographic_mip_rel_gap` — relative gap requested from HiGHS per stage.
- `lexicographic_proof_gap` — gap accepted by the APS layer as closed under the configured proof contract.
- `lexicographic_fix_tolerance` — **absolute** objective-value tolerance used when fixing a closed higher stage.
- `allow_approximate_lexicographic_proof` — permission to close stages approximately.

Strict mode rejects a nonzero requested lexicographic gap rather than silently calling it exact.

Public exact status:

- `OPTIMAL_LEXICOGRAPHIC` — all stages satisfy the exact criterion.
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` — all stages closed only under an explicitly allowed approximate criterion.
- `LEXICOGRAPHIC_LIMIT_REACHED` — valid incumbent/partial proof; lower stages after the unclosed stage are not optimized.

`TRIVIAL_ZERO` may be recorded for a structurally zero stage without another MILP solve.

## 5. Hard due dates

```yaml
hard_due_dates: false
```

When true, `end + age <= due` is a feasibility rule.

Current contract:

- exact v5 enforces it natively;
- explicit heuristic/hybrid/local hard-due requests fail fast;
- `auto` forces exact.

## 6. Heuristic/hybrid controls

Typical controls:

```yaml
heuristic_seed: 1405
heuristic_restarts: 80
heuristic_lookahead_sec: 3600
hierarchical_candidate_runs: 10
hierarchical_restarts_per_candidate: 8
local_search_enabled: true
local_search_passes: 1
local_search_radius: 8
local_search_cross_machine: true
pair_swap_enabled: true
pair_swap_passes: 1
pair_swap_max_distance: 8
lns_enabled: false
lns_iterations: 12
lns_destroy_fraction: 0.20
lns_seed: 1405
```

For the hierarchical portfolio, `solver_time_limit_sec` is a shared **phase-admission** wall budget. Candidate zero is attempted; after budget exhaustion no new candidate/local/pair/LNS phase starts. A phase already admitted completes atomically, so this is not yet a preemptive deadline inside a running neighborhood.

The requested candidate product `hierarchical_candidate_runs * hierarchical_restarts_per_candidate` is a maximum; actual evaluated count may be lower because of the wall budget.

## 7. Demand and due times

```yaml
demand_by_product: {}
due_by_product_sec: {}
product_priority: {}
```

`demand_by_product` is promised daily/end-of-day demand in the raw scenario. During preparation, `_service_demand_by_product` stores promised demand while `demand_by_product` may become a larger finite production target if surplus utility is enabled.

Batch quantities are integer counts; fractional batch quantities are rejected.

## 8. Usable inventory and final-equivalent accounting

```yaml
usable_inventory: {}
```

Only inventory that is genuinely usable/available should be supplied.

Shared inventory is consumed deterministically during job generation by:

1. higher `product_priority`;
2. earlier due time;
3. original input order.

This is deterministic preprocessing, not joint global inventory optimization.

### Native service accounting

Customer-facing routed service is measured in **final-equivalent product units** across all current solver/audit paths.

The implementation now supports:

- positive usable Final inventory shared by multiple demanded products without double-crediting the stock;
- Final-stage route coefficients different from `1.0`;
- exact-v5 shortage/surplus constraints using allocated Final inventory equivalents and scheduled Final equivalents;
- heuristic service-critical lot selection using the same equivalents;
- independent policy audit using the same canonical job universe.

`route_stage_coefficients[p][c]` always means physical compound batches of stage `c` per one final-equivalent product batch.

## 9. Route-safe surplus / production utility

```yaml
production_utility_policy:
  enabled: false
  max_production_multiplier: 1.50
  max_production_by_product: {}
  target_surplus_by_product: {}
  surplus_to_target_value: 0.25
  surplus_beyond_target_value: 0.05
```

When enabled, route generation expands a finite production target while preserving original customer demand separately.

Contract:

- `max_production_multiplier >= 1`;
- explicit maximum production may not be below demand;
- `target_surplus_by_product[p] <= max_production[p] - demand[p]`;
- unknown product keys fail fast;
- `surplus_to_target_value >= surplus_beyond_target_value >= 0`;
- values must be finite;
- `allow_unmet: true` is required so surplus lots remain optional;
- positive zero-demand stock building is currently outside the demand-relative v3 utility contract and is rejected.

## 10. Materials/readiness

```yaml
release_by_compound_sec: {}
blocked_compounds: []
```

These are the current abstractions for material/weighing readiness.

## 11. Direct and rework requirements

```yaml
direct_requirements: {}
direct_due_sec: 86400
line_rework_requested: {}
main_compound_planned_batches: {}
```

Missed direct/rework work contributes to total service shortage but not to routed-product fairness denominator.

## 12. Calendars and downtime

```yaml
shifts:
  A: [{start_sec: 0, end_sec: 25200}]
  B: [{start_sec: 0, end_sec: 25200}]
  C: [{start_sec: 0, end_sec: 25200}]

machine_downtime:
  A: []
  B: []
  C: []
```

Downtime is subtracted before lot generation/solving and may split one nominal shift into several effective windows.

## 13. Shift-extension policy

```yaml
shift_extension_policy:
  enabled: false
  tiers:
    - {extra_sec: 0, cost: 0, label: regular_420}
    - {extra_sec: 1200, cost: 1, label: overlap_440}
    - {extra_sec: 2400, cost: 2, label: cooperation_460}
    - {extra_sec: 3600, cost: 3, label: overlap_plus_cooperation_480}
```

Tier values must be finite/nonnegative; the regular tier must be zero extension/zero cost; extension sizes must increase uniquely; costs must be nondecreasing. Example costs are relative placeholders until plant calibration.

## 14. Emergency routing

```yaml
allow_emergency_binvx_on_c: false
allow_emergency_line_rework_on_b: false
```

Enable only when operationally authorized.

## 15. Replanning/freeze

```yaml
baseline_schedule: {}
freeze_until_sec: null
fixed_jobs: {}
```

Baseline rows before `freeze_until_sec` become fixed commitments. Exact and hierarchical search use the same prepared fixed/frozen state.

## 16. Release semantics

`solve_auto(...)` embeds independent validation in `result.kpis.validation`.

- solver success + validation valid → release-eligible candidate;
- solver success + validation invalid → public `VALIDATION_FAILED`;
- solver failure/infeasibility → solver status preserved, validation diagnostic only.

A failed solver result is not assigned a fabricated policy key.

## 17. Production-use rule

Configuration values are only as trustworthy as the source data. Unresolved plant values remain in `DATA_ISSUES.md`. Before autonomous release, require a trusted regression execution, authoritative feeds, real historical replay/shadow planning and plant sign-off.