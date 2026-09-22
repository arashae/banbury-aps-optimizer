# Configuration Reference — v2.4.1-dev

This document describes the public configuration contract. `plant.yaml` contains slow-changing plant/process truth; scenario YAML contains run-specific state and operational/solver policy.

Current audit/remediation status is tracked in `AUDIT_PROGRESS_2026_09_22_FA.md`.

---

# 1. `plant.yaml`

## Plant/master-data blocks

- `machines` — logical mixer identifiers.
- `compounds` — type, per-machine processing times, aging and optional inter-batch settings.
- `routes` — ordered compound stages for each product.
- `route_stage_coefficients` — stage consumption coefficients expressed as compound batches per one final-equivalent product batch.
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
- `avoid_consecutive_on_A` — backward-compatible historical A-specific alias used by legacy behavior.
- `c_contamination_penalty_compounds` — C contamination metric set.
- `line_rework_daily_fraction` — line-rework cap fraction.

### Heavy/Master-2 scope warning

Do not infer from the current configuration alone that the newer Heavy/Master-2 state is a confirmed all-mixer plant rule. Supplied traceability describes the original consecutive heavy/semi-heavy preference as mixer-A-specific, while parts of v3 implementation currently apply a broader state. Exact machine scope and semi-heavy participation are unresolved in `DATA_ISSUES.md`.

## Legacy objective weights

`objective_weights` remain relevant to `legacy_weighted`, fast constructive placement signals and historical benchmark diagnostics.

They are **not** the ordering mechanism for operational `hierarchical_v3`. Exact v5 and policy-native improvement use the explicit lexicographic stages.

---

# 2. Scenario YAML

## Planning horizon

- `horizon_sec`
- `default_due_sec`

All times are seconds from scenario start. Public parsing rejects non-finite values such as `NaN`/`Inf` and invalid ranges.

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

Use only when reproducing historical scalar-objective behavior.

## Solver engine

```yaml
engine: auto
```

Supported values:

- `auto` — complexity-aware routing plus contract overrides;
- `milp` — explicit exact backend selected by objective mode;
- `heuristic` — direct gap-insertion constructor;
- `hybrid` / `matheuristic` / `local` — large-instance improvement portfolio.

Exact dispatch semantics:

- hierarchical/lexicographic mode + `milp` → staged MILP v5;
- `legacy_weighted` + `milp` → frozen MILP v4;
- `auto` normally applies exact-size thresholds but may be overridden by a stronger feasibility contract such as hard due dates.

## Auto exact-size controls

- `exact_job_threshold` — maximum generated jobs for ordinary auto exact routing.
- `exact_arc_threshold` — maximum estimated directed sequence arcs for ordinary auto exact routing.

Both thresholds normally must pass before `auto` uses an exact backend. **Exception:** `hard_due_dates: true` currently forces exact MILP even when the thresholds would otherwise select the hybrid, because the heuristic does not yet natively enforce hard due bounds in every move.

## Shared solve budget

- `solver_time_limit_sec` — wall-clock budget for one solve request.

Its semantics depend on backend:

### Exact v5

One shared wall-clock budget across all lexicographic stages. It is not reset per stage.

### Hierarchical hybrid

One shared **phase-admission** wall budget across multi-start candidates and optional local/pair/LNS phases:

- candidate zero is always attempted;
- before later candidates/phases, elapsed wall time is checked;
- after exhaustion, no new phase starts;
- a phase already admitted finishes atomically;
- final-phase overrun is reported explicitly;
- `SolveResult.solve_seconds` reports the whole portfolio wall time.

This is not yet a preemptive deadline inside one running neighborhood. Do not treat `solver_time_limit_sec` as a strict hard-stop SLA for the hybrid until deadline-aware inner loops are implemented.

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
- `lexicographic_proof_gap` — maximum reported gap accepted by the APS layer as closed under the configured proof contract;
- `lexicographic_fix_tolerance` — absolute numerical tolerance used when fixing an achieved stage before solving the next stage;
- `allow_approximate_lexicographic_proof` — explicit permission to close stages approximately.

The default contract is strict. With `allow_approximate_lexicographic_proof: false`, a nonzero requested lexicographic MIP gap or a loose proof threshold is rejected rather than silently called exact.

If approximate closure is enabled and `lexicographic_proof_gap` is omitted, the requested `lexicographic_mip_rel_gap` becomes the closure threshold.

Approximate permission does **not** force approximate labeling: if every stage actually reaches the exact numerical criterion, the public result remains exact.

All numerical proof controls must be finite and nonnegative.

## Exact status semantics

- `OPTIMAL_LEXICOGRAPHIC` — all policy stages actually satisfy the exact proof criterion.
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` — all stages closed under an explicitly permitted approximate criterion, but exact global lexicographic optimality is not claimed.
- `LEXICOGRAPHIC_LIMIT_REACHED` — feasible incumbent/partial proof; lower-priority stages after the unclosed stage are not optimized.
- `lexicographic_stages` records the stage ledger.
- a structurally zero objective component may be recorded as `TRIVIAL_ZERO` without another MILP solve.

## Hard due dates

```yaml
hard_due_dates: false
```

When `true`, due dates become hard feasibility constraints rather than soft tardiness preferences.

Current public contract:

- exact MILP supports hard due feasibility;
- explicit `heuristic`, `hybrid`, `matheuristic` and `local` hard-due use fails fast;
- `engine: auto` forces exact MILP regardless of ordinary exact-size thresholds.

Do not configure hard due with a forced heuristic engine unless/until native heuristic due-bound support is implemented.

## Heuristic construction controls

- `heuristic_restarts`
- `heuristic_lookahead_sec`
- `heuristic_seed`
- `hierarchical_candidate_runs`
- `hierarchical_restarts_per_candidate`

The product

```text
hierarchical_candidate_runs * hierarchical_restarts_per_candidate
```

is the **requested maximum candidate count**, not a guaranteed evaluated count. The shared phase-admission wall budget may stop candidate admission early. Runtime KPIs report requested and actually evaluated candidates.

Every completed successful candidate is evaluated by the operational v3 key. Failed candidate attempts do not receive a fabricated policy key.

## Policy-native local-search controls

- `local_search_enabled`
- `local_search_radius`
- `local_search_passes`
- `local_search_cross_machine`
- `pair_swap_enabled`
- `pair_swap_passes`
- `pair_swap_max_distance`

In hierarchical mode, relocation/cross-machine and pair-swap candidates are selected directly by `hierarchical_v3`. In `legacy_weighted` mode, the frozen legacy scalar search is retained for reproducibility.

A local/pair phase starts only if it is enabled, the incumbent is successful and the shared hierarchical admission budget still permits another phase.

## LNS controls

- `lns_enabled`
- `lns_iterations`
- `lns_destroy_fraction`
- `lns_seed`

LNS is off by default for immediate replanning. Every completed repair candidate must preserve or improve the full hierarchical key before acceptance. Its repair path uses the same normalized effective windows and frozen-job state as the incumbent.

Like local/pair search, LNS admission obeys the shared hierarchical wall budget; a started LNS phase is not yet preemptively interrupted.

---

# 3. Demand, inventory and production target

## Customer demand

- `demand_by_product` — current daily/end-of-day customer demand or, after preparation, finite production target.
- `_service_demand_by_product` — internal prepared copy of promised customer demand before optional production expansion; callers should not mutate it independently.
- `due_by_product_sec` — optional product-specific ready-by time.
- `product_priority` — business priority used when several routes compete for shared usable inventory; larger value first.

Current scope is daily/end-of-day demand, not explicit demand-per-shift checkpoints.

Batch quantities are integer counts. Fractional quantities are rejected rather than silently truncated.

## Inventory

- `usable_inventory` — only accepted, aged and available inventory in compound-batch units.

Shared inventory is allocated deterministically by:

1. higher `product_priority`;
2. earlier product due time;
3. original input order.

This is explicit preprocessing, not a claim of globally optimized shared-stock allocation.

### Current solver-domain guard for Final inventory

The independent service audit reconstructs the Final stock actually allocated per product and converts it to customer-equivalent units. Native exact-v5/heuristic service construction is not yet parity-safe when **positive usable Final inventory is shared by more than one demanded product**. Public solve paths currently fail fast for that edge domain.

Shared **intermediate** inventory with the existing deterministic allocation policy remains part of the modeled domain, subject to the documented surplus/shared-stock guard in preflight.

## Route-stage coefficients

`plant.yaml: route_stage_coefficients` expresses compound-batch requirement per one final-equivalent product batch.

The independent service audit correctly converts Final-stage output using this coefficient. Native exact/heuristic service logic is currently guarded when a **Final-stage coefficient differs from `1.0`**. Intermediate non-unit coefficients such as the existing BHLVX ratios remain supported by route generation.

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

The production-target contract is strict:

- `max_production_multiplier >= 1` defines the default finite cap `ceil(demand × multiplier)`;
- `max_production_by_product[p]`, when supplied, replaces that default cap for product `p`;
- an explicit maximum may not be below promised demand;
- `target_surplus_by_product[p] <= max_production - demand` and never expands the hard cap;
- unknown product keys fail fast;
- `surplus_to_target_value >= surplus_beyond_target_value >= 0`;
- values must be finite;
- `allow_unmet: true` is required while this policy is enabled so optional capacity-fill work remains optional;
- positive zero-demand stock building is currently rejected because v3 utility is demand-relative.

Prepared scenarios are idempotently revalidated. Mutating expanded `demand_by_product` independently of service demand/policy is rejected.

Exact v5 maximizes piecewise-linear surplus utility only after shortage/fairness are fixed, for supported service-accounting domains.

---

# 4. Materials and special requirements

## Materials/readiness

- `release_by_compound_sec`
- `blocked_compounds`

These are current abstractions for weighing/material readiness.

## Direct/rework requirements

- `direct_requirements`
- `direct_due_sec`
- `line_rework_requested`
- `main_compound_planned_batches`

Missed direct/rework work contributes to total service shortage but not to the routed-product fairness denominator.

Soft due dates may lie beyond the planning horizon; tardiness is based on actual ready-after-aging time rather than clipped to `horizon_sec`.

---

# 5. Machine availability

## Nominal shifts

```yaml
shifts:
  A:
    - {start_sec: 0, end_sec: 25200}
```

Intervals must be finite, nonnegative, ordered and inside the planning horizon. Overlapping nominal windows on one machine are rejected.

## Downtime

```yaml
machine_downtime:
  A: []
  B: []
  C: []
```

Downtime is subtracted before solving and may split one nominal shift into several effective windows. Unknown machine references or malformed intervals fail preflight.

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

Example costs are relative placeholders unless the plant supplies calibrated values.

Enabled tier definitions are validated centrally: the regular tier must be zero extension/zero cost; values must be finite/nonnegative; extension sizes must be unique/increasing; costs nondecreasing.

When downtime splits a nominal shift, policy audit and exact v5 map effective windows back to the nominal shift by clock time.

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

Jobs beginning before `freeze_until_sec` are materialized as fixed jobs. Exact v5 and hierarchical hybrid use the same prepared fixed/frozen state.

Baseline machine changes and start deviations are lower-priority lexicographic components; frozen commitments remain hard constraints.

The independent validator also rechecks frozen identity/machine/start and selected canonical timing fields after solve.

---

# 7. Output/release semantics

`solve_auto(...)` embeds validation under `result.kpis.validation`.

- solver success + valid validation → release-eligible candidate;
- solver success + validator rejection → `VALIDATION_FAILED`;
- solver failure/infeasibility preserves its original solver status; validation is diagnostic only.

A failed/empty solver result is not assigned a fabricated hierarchical policy key.

Do not treat `success: true` without valid independent validation as releasable.

---

# 8. Deprecated compatibility key

```yaml
allow_legacy_exact_for_hierarchical: false
```

Pre-v5 releases used this switch to allow a hierarchical scenario to route to the mismatched v4 scalar exact solver. Auto mode no longer needs that mismatch permission because hierarchical exact solving is implemented in v5.

The key remains only for backward-compatible scenario parsing.

---

# 9. Example operational skeleton

```yaml
horizon_sec: 86400
default_due_sec: 86400
allow_unmet: true
engine: auto
objective_mode: hierarchical_v3
hard_due_dates: false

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

# 10. Benchmark configuration rule

Included frozen benchmark fixtures may intentionally stay `legacy_weighted` so historical scalar regression results remain comparable.

Do not edit frozen fixtures merely to exercise v5. Use benchmark profiles such as `hierarchical_exact`, `hierarchical_auto`, `hierarchical_base` or `hierarchical_lns` on copied scenarios.

The benchmark runner reuses validation already embedded by `solve_auto`; it does not run the full validator a second time.

---

# 11. Data-quality and audit rule

Configuration can encode only values that are known or deliberately provisional. Every unresolved plant value/scope must remain documented in `DATA_ISSUES.md` and should have an owner/source before production deployment.

Current P0 implementation/validation limitations are recorded in `AUDIT_PROGRESS_2026_09_22_FA.md`.

For the authoritative field-level acquisition plan, see `DATA_REQUIREMENTS_FA.md`.
