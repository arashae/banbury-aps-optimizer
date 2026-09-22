# Configuration Reference — v2.4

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
- `weighing_heavy_masters` / `weighing_semi_heavy_masters` — soft weighing classifications.
- `c_contamination_penalty_compounds` — C contamination metric set.
- `line_rework_daily_fraction` — line-rework cap fraction.

## Legacy objective weights

`objective_weights` remain relevant to `legacy_weighted`, the fast constructive heuristic's internal placement signals, and historical benchmark diagnostics.

They are **not** the ordering mechanism for the operational `hierarchical_v3` policy. Exact v5 and policy-native improvement use the explicit lexicographic stages instead.

---

# 2. Scenario YAML

## Planning horizon

- `horizon_sec`
- `default_due_sec`

All times are seconds from scenario start.

## Objective mode

### Recommended operational mode

```yaml
objective_mode: hierarchical_v3
```

Strict lexicographic comparison in this order:

1. total service shortage;
2. maximum normalized shortage;
3. negative production utility;
4. tardiness;
5. extension cost;
6. emergency assignment;
7. C contamination;
8. weighing-relief violation;
9. heavy adjacency;
10. baseline machine changes;
11. baseline start deviation;
12. setup;
13. makespan.

### Historical benchmark mode

```yaml
objective_mode: legacy_weighted
```

Use only when reproducing historical scalar objective behavior.

## Solver engine

```yaml
engine: auto
```

Supported values:

- `auto` — complexity-aware routing;
- `milp` — explicit exact backend selected by objective mode;
- `heuristic` — direct gap-insertion constructor;
- `hybrid` / `matheuristic` / `local` — large-instance improvement portfolio.

Exact dispatch semantics:

- hierarchical/lexicographic mode + `milp` → staged MILP v5;
- `legacy_weighted` + `milp` → frozen MILP v4;
- `auto` uses the same distinction but applies size thresholds first.

## Auto exact-size controls

- `exact_job_threshold` — maximum generated jobs for auto exact routing.
- `exact_arc_threshold` — maximum estimated directed sequence arcs for auto exact routing.

Both thresholds must pass before `auto` uses an exact backend.

## Shared solve budget

- `solver_time_limit_sec` — wall-clock budget for one solve request.

For v5 the budget is shared across all lexicographic stages; it is not reset per stage.

## Legacy MILP control

- `mip_rel_gap` — v4 legacy MIP gap target.

## Exact v5 proof controls

```yaml
lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

Meaning:

- `lexicographic_mip_rel_gap` — gap requested from HiGHS at each v5 stage;
- `lexicographic_proof_gap` — maximum reported gap accepted by the APS layer as a closed/proved stage under the selected proof contract;
- `lexicographic_fix_tolerance` — numerical tolerance used when fixing an achieved stage optimum before solving the next stage;
- `allow_approximate_lexicographic_proof` — explicit opt-in to approximate stage closure.

The default contract is strict. With `allow_approximate_lexicographic_proof: false`, a nonzero `lexicographic_mip_rel_gap` is rejected instead of being silently treated as exact, and a loose `lexicographic_proof_gap` is also rejected. In strict mode v5 requests a zero relative MIP gap and uses only the small numerical proof tolerance.

If approximate closure is deliberately enabled and `lexicographic_proof_gap` is omitted, the requested `lexicographic_mip_rel_gap` becomes the closure threshold. That configuration is recorded in `kpis.lexicographic_proof_contract` and must be reported with results; it is not the same claim as strict exact closure.

All three numerical proof controls must be nonnegative.

## Exact status semantics

- `OPTIMAL_LEXICOGRAPHIC` — all policy stages reached and closed under the configured proof contract.
- `LEXICOGRAPHIC_LIMIT_REACHED` — feasible incumbent/partial proof only; lower-priority stages after the unproved stage are not optimized.
- `lexicographic_stages` in result KPIs records per-stage value/status/gap/time/proof.
- A structurally zero objective component is recorded as `TRIVIAL_ZERO` without consuming another MILP solve.

## Heuristic construction controls

- `heuristic_restarts`
- `heuristic_lookahead_sec`
- `heuristic_seed`
- `hierarchical_candidate_runs`
- `hierarchical_restarts_per_candidate`

For hierarchical hybrid search:

```text
evaluated_candidates = hierarchical_candidate_runs * hierarchical_restarts_per_candidate
```

Every completed restart is evaluated by the operational v3 key.

## Policy-native local-search controls

- `local_search_enabled`
- `local_search_radius`
- `local_search_passes`
- `local_search_cross_machine`
- `pair_swap_enabled`
- `pair_swap_passes`
- `pair_swap_max_distance`

In hierarchical mode, relocation/cross-machine and pair-swap candidates are selected directly by `hierarchical_v3`. In `legacy_weighted` mode, the frozen legacy scalar search is retained for reproducibility.

## LNS controls

- `lns_enabled`
- `lns_iterations`
- `lns_destroy_fraction`
- `lns_seed`

LNS is off by default for immediate replanning. Every repair candidate must preserve or improve the full hierarchical key before acceptance. Its repair path uses the same downtime-normalized effective windows and frozen-job state as the incumbent; it does not regenerate a second, inconsistent calendar.

---

# 3. Demand, inventory and production target

## Customer demand

- `demand_by_product` — current daily/end-of-day customer demand.
- `due_by_product_sec` — optional product-specific ready-by time.
- `product_priority` — business priority used when several routes compete for shared usable inventory; larger value first.

Current scope is daily/end-of-day demand, not explicit demand-per-shift checkpoints.

## Inventory

- `usable_inventory` — only accepted, aged and available inventory.

Shared inventory is allocated deterministically by:

1. higher `product_priority`;
2. earlier product due time;
3. original input order.

This is an explicit preprocessing policy, not a claim of globally optimized shared-stock allocation.

## Route-safe surplus / production utility

```yaml
production_utility_policy:
  enabled: false
  max_production_multiplier: 1.50
  max_production_by_product: {}
  target_surplus_by_product: {}
  surplus_to_target_value: 0.25
  surplus_beyond_target_value: 0.05
```

When enabled, original customer demand is preserved separately and the production target is expanded before normal route generation. Optional surplus therefore carries the same upstream route, lot-splitting, aging and precedence structure as normal production.

The production-target contract is intentionally strict:

- `max_production_multiplier >= 1` defines the default finite cap `ceil(demand × multiplier)`;
- `max_production_by_product[p]`, when supplied, **replaces** that default cap for product `p`; it is a hard maximum, not a hint;
- an explicit maximum may not be below promised demand;
- `target_surplus_by_product[p]` is the high-value surplus band and must satisfy `target_surplus <= max_production - demand`; it never enlarges the maximum production cap;
- unknown product keys fail fast instead of being ignored;
- `surplus_to_target_value >= surplus_beyond_target_value >= 0`;
- the current route-generator representation requires `allow_unmet: true` when this policy is enabled, because optional capacity-filling lots must remain optional rather than being converted into hard customer demand;
- positive stock-building for a product whose customer demand is zero is currently rejected. v3's surplus utility is demand-relative; a separate zero-demand inventory-building utility has not yet been modeled.

Prepared scenarios retain `_service_demand_by_product` and are idempotently revalidated. Mutating the expanded `demand_by_product` independently of service demand/policy is rejected, rather than silently changing the optimization contract.

Exact v5 maximizes the configured piecewise-linear surplus utility only after total shortage and shortage fairness have been fixed. The independent policy audit uses the same service-demand/surplus semantics.

---

# 4. Materials and special requirements

## Materials/readiness

- `release_by_compound_sec`
- `blocked_compounds`

These are the current abstractions for weighing/material readiness.

## Direct/rework requirements

- `direct_requirements`
- `direct_due_sec`
- `line_rework_requested`
- `main_compound_planned_batches`

Missed direct/rework work contributes to total service shortage but not to the routed-product fairness denominator.

Soft due dates remain soft even when lateness is larger than the planning-horizon length; v5 sizes tardiness variables from the actual latest completion plus aging and due time, rather than clipping tardiness to `horizon_sec`.

---

# 5. Machine availability

## Nominal shifts

```yaml
shifts:
  A:
    - {start_sec: 0, end_sec: 25200}
```

## Downtime

```yaml
machine_downtime:
  A: []
  B: []
  C: []
```

Downtime is subtracted before solving and may split one nominal shift into several effective windows.

## Shift-extension policy

```yaml
shift_extension_policy:
  enabled: false
  tiers:
    - {extra_sec: 0, cost: 0, label: regular_420}
    - {extra_sec: 1200, cost: 1, label: overlap_440}
    - {extra_sec: 2400, cost: 2, label: cooperation_460}
    - {extra_sec: 3600, cost: 3, label: overlap_plus_cooperation_480}
```

The example costs are relative placeholders unless the plant supplies calibrated values.

Enabled tier definitions are validated centrally: the regular tier must have `extra_sec=0` and zero cost; extension sizes must be unique/increasing; costs must be nonnegative and nondecreasing. This keeps exact tier selection and post-solve accounting semantically identical.

When downtime splits a nominal shift, both the policy audit and exact v5 map effective windows back to the nominal shift by clock time. Exact v5 internalizes tier choice/cost at the extension-cost stage.

## Emergency switches

- `allow_emergency_binvx_on_c`
- `allow_emergency_line_rework_on_b`

Keep false unless emergency routing is operationally authorized.

---

# 6. Replanning / schedule stability

- `baseline_schedule`
- `freeze_until_sec`
- `fixed_jobs`

`baseline_schedule` can be either a mapping keyed by job ID or a list of schedule rows.

Jobs beginning before `freeze_until_sec` are materialized as fixed jobs. Exact v5 and the hierarchical hybrid use the same prepared fixed/frozen state.

Baseline machine changes and start deviations are lower-priority lexicographic components; frozen commitments remain hard constraints.

---

# 7. Deprecated compatibility key

```yaml
allow_legacy_exact_for_hierarchical: false
```

Pre-v5 releases used this switch to allow a hierarchical scenario to be routed to the mismatched v4 scalar exact solver. Auto mode no longer needs or uses that mismatch permission because hierarchical exact solving is implemented in v5.

The key remains in the template only for backward-compatible scenario parsing.

---

# 8. Example operational skeleton

```yaml
horizon_sec: 86400
default_due_sec: 86400
allow_unmet: true
engine: auto
objective_mode: hierarchical_v3

exact_job_threshold: 40
exact_arc_threshold: 1800
solver_time_limit_sec: 120
lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false

heuristic_seed: 1405
hierarchical_candidate_runs: 10
hierarchical_restarts_per_candidate: 8
local_search_enabled: true
pair_swap_enabled: true
lns_enabled: false

shift_extension_policy:
  enabled: false
  tiers:
    - {extra_sec: 0, cost: 0, label: regular_420}
    - {extra_sec: 1200, cost: 1, label: overlap_440}
    - {extra_sec: 2400, cost: 2, label: cooperation_460}
    - {extra_sec: 3600, cost: 3, label: overlap_plus_cooperation_480}

production_utility_policy:
  enabled: false
  max_production_multiplier: 1.50
  max_production_by_product: {}
  target_surplus_by_product: {}
  surplus_to_target_value: 0.25
  surplus_beyond_target_value: 0.05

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

# 9. Benchmark configuration rule

The included `scenario_small.yaml` and `scenario_stress.yaml` remain explicitly `legacy_weighted` so historical scalar regression results stay comparable.

Do not edit those frozen fixtures merely to exercise v5. Use benchmark profile `hierarchical_exact` or override `objective_mode` in a copied scenario.

---

# 10. Data-quality rule

Configuration can encode only values that are known or deliberately provisional. Every unresolved plant value must remain documented in `DATA_ISSUES.md` and should have an owner/source before production deployment.

For the authoritative field-level acquisition plan, see `DATA_REQUIREMENTS_FA.md`.
