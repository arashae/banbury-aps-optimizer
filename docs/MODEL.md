# Banbury APS — Mathematical and Algorithmic Model Specification

This is the authoritative technical specification of the **implemented runtime model** on the current `v2.5.0-dev` line. It describes the common state model, hard constraints, current pre-scheduling lot-sizing layer, operational objective, exact/heuristic solver split, proof semantics and current plant-data boundaries.

> The proposed future joint formulation centered on variable quantity `Q[r,k,m]` is documented separately in `MODEL_FOUNDATION_DRAFT_FA.md`. It is a meeting/design proposal and must not be confused with the implemented model described here.

## 1. Planning problem

At each planning/replanning event the system converts demand, usable inventory, material readiness, calendars, downtime and published-plan commitments into executable Banbury priorities on mixers `A/B/C`.

In the **current** architecture, job quantities are generated before scheduling. The scheduler then decides:

- whether an optional generated lot is produced;
- eligible mixer assignment;
- effective availability block;
- start/end time;
- machine sequence;
- route/aging/setup feasibility;
- optional emergency/extension decisions;
- replanning stability around the previously released schedule.

This separation is important: v2.5 has adaptive bounded lot sizing, but it is not yet joint variable-lot scheduling.

## 2. Input layers

### Plant/master data

`plant.yaml` contains:

- machines and compounds;
- compound type and processing times;
- aging times;
- routes and route-stage coefficients;
- technical lot-size limits and optional lot-sizing defaults;
- machine eligibility;
- setup/cleaning/rework rules;
- heavy/semi-heavy and contamination classifications;
- legacy scalar weights retained for reproducibility/constructive diagnostics.

### Scenario state

Scenario YAML contains:

- horizon and due times;
- customer demand;
- usable inventory;
- product priority;
- material/release state;
- shifts, continuous-capacity setting, extension tiers and downtime;
- emergency switches;
- baseline/freeze/fixed work;
- optional route-safe production target;
- optional min/max lot-sizing policy;
- solver/search/proof controls.

Malformed/non-finite values and broken references fail public preflight before model execution. v2.5 public preflight also validates the structure and effective bounds of `lot_sizing_policy`.

## 3. Scenario preparation

### Customer demand vs production target

Raw `demand_by_product` is promised demand. If production utility is enabled, preparation stores promised demand in `_service_demand_by_product` and expands `demand_by_product` only to a finite production cap.

`allow_unmet: true` is required with surplus utility so optional capacity-fill lots remain optional.

### Shared inventory order

When several products consume the same stock pool, generation order is deterministic:

1. higher `product_priority`;
2. earlier due time;
3. original demand order.

This is an explicit allocation policy, **not joint inventory optimization**.

### Surplus + shared-intermediate safety guard

A current correctness limitation is explicitly guarded: if route-safe surplus expansion is active while a positive usable **intermediate** stock pool is shared by multiple demanded products, public preflight rejects the scenario. Without joint inventory/service optimization, deterministic preprocessing could otherwise reserve scarce stock for optional surplus.

The guard prevents unsafe silent behavior; it is not the final modeling solution. Endogenous shared-inventory/material-flow allocation remains a redesign item.

### Calendar normalization

Optional shift-extension capacity is expanded first; downtime is subtracted from capacity. When `continuous_capacity_windows:true` and priced extension tiers are disabled, touching/overlapping available segments are merged into maximal continuous blocks.

Therefore a bookkeeping boundary with no physical gap does not stop a job. Any positive gap or downtime interval remains hard unavailable capacity.

When priced extension tiers are enabled, nominal boundaries are currently preserved because tier accounting maps work back to nominal shifts. Full continuous capacity plus usage-based overtime pricing remains future work.

### Freeze/replan

Explicit `fixed_jobs` and baseline rows inside `freeze_until_sec` become hard commitments.

## 4. Route-aware job generation

For product `p` with route stages `c1 -> ... -> cK`, let `gamma_pk` be physical compound batches of stage `k` required per one final-equivalent product batch.

Requirements are propagated backward:

```text
gross_k = ceil(downstream_equivalent * gamma_pk)
inv_k   = min(inventory_remaining_ck, gross_k)
net_k   = gross_k - inv_k
next_downstream_equivalent = net_k / gamma_pk
```

Residual stage quantity is then partitioned into executable priorities. Precedence arcs are created by overlap of final-equivalent quantity intervals rather than naive lot-number matching.

## 5. Bounded adaptive lot sizing — implemented v2.5 layer

For a compound with effective minimum `L`, effective maximum `U`, and required integer quantity `Q`, v2.5 solves the bounded partition subproblem before scheduling:

```text
sum_j q_j = Q
L <= q_j <= U
q_j integer
```

Primary rule: use the minimum feasible number of generated jobs. Deterministic secondary rule: front-load earlier lots while reserving enough quantity for all remaining lots to satisfy `L`.

Example:

```text
Q=22, L=5, U=10 -> [10,7,5]
```

The existing technical/type/calendar lot maximum always remains binding. Configuration may tighten it but never relax it.

If no exact integer partition exists, generation fails explicitly instead of creating an undersized remainder.

`lot_sizing_policy.enabled:false` preserves legacy max-only splitting.

### Architectural boundary

`q_j` is still fixed by generation before MILP v5/hybrid scheduling. The current scheduler does **not** choose the lot quantity itself. Consequently a fixed generated partition can theoretically be infeasible even when another partition inside the same min/max policy would fit the calendar. This is the central motivation for the proposed future `Q[r,k,m]` joint formulation.

## 6. Processing duration and technical lot limits

For current generated job `j` on mixer `m`:

```text
d_jm = q_j * t_jm
       + max(0, q_j - 1) * inter_batch_gap_j
       + embedded_cleaning_jm
```

The technical lot limit is bounded by both configured process limits and the amount that can fit an eligible capacity block. Generated jobs are not intentionally split across a real unavailable gap.

## 7. Machine eligibility

Eligibility is centralized in plant policy and scenario emergency switches. Current configured rules include, among others:

- A does not make Final work;
- Process Rework is A-only;
- BHLVX is A-only;
- B handles configured Finals/special types and allowed Masters;
- C handles configured normal/line-rework compounds;
- BINVX-on-C and line-rework-on-B require explicit emergency authorization;
- explicit `eligibility_overrides` supersede defaults.

A technically eligible mixer is further removed if the generated lot cannot fit any effective availability block.

## 8. Hard feasibility formulation — current fixed-job-quantity MILP

For each generated job `j`:

- `p_j` — present/selected;
- `u_j` — optional miss;
- `x_jm` — assignment;
- `z_jmw` — effective-window selection;
- `S_j,E_j` — start/end;
- `T_j` — tardiness;
- `y_ijm` — immediate machine-sequence arc;
- source/sink path variables;
- `Cmax` — makespan.

Core relations:

```text
p_j + u_j = 1
sum_m x_jm = p_j
sum_w z_jmw = x_jm
E_j - S_j = sum_m d_jm * x_jm
S_j >= release_j * p_j
```

Window-choice constraints contain the complete job inside one real effective availability block.

### Machine sequence/setup

Selected source/sink and immediate-predecessor arcs form one time-consistent path for selected work on each machine. For retained arc `(i,j,m)`:

```text
S_j >= E_i + setup_ijm - M_ijm(1-y_ijm)
```

Impossible arcs are pruned using precedence, fixed order and propagated earliest/latest bounds.

### Route precedence/aging

For route arc `(i,j)`:

```text
p_j <= p_i
S_j >= E_i + lag_ij - M_ij(1-p_j)
```

`lag_ij` is normally upstream aging; configured special Final spacing is handled by the shared precedence-lag policy.

Current route arcs are based on overlap of final-equivalent generated-lot intervals. If the physical process allows downstream consumption from partially completed upstream priorities, a richer material-flow/cumulative formulation may be required; this is not assumed silently.

### Hard due dates

Soft due dates use tardiness:

```text
T_j >= E_j + age_j - due_j - M_j(1-p_j)
```

With `hard_due_dates: true`:

```text
E_j + age_j <= due_j + M_j(1-p_j)
```

Hard due is currently an exact-only public contract: explicit heuristic/hybrid/local hard-due requests fail fast and `auto` forces exact.

### Fixed work

For fixed job `j`:

```text
p_j = 1
x_j,m_fix = 1
S_j = start_fix
```

## 9. Customer service in final-equivalent units

For demanded product `p`:

- `d_p` — promised customer demand;
- `I_p` — usable Final inventory actually allocated to `p` during canonical job generation, converted to product-equivalent units;
- `Q_p` — scheduled routed Final output converted through the Final-stage coefficient.

Then:

```text
short_p   = max(0, d_p - I_p - Q_p)
surplus_p = max(0, I_p + Q_p - d_p)
```

Total service shortage is:

```text
sum_p short_p + direct_shortage + line_rework_shortage
```

Only routed Final output is customer-facing; missing upstream work is not double-counted as multiple customer failures.

### Shared Final stock

One physical Final stock pool is consumed once during canonical route generation. The exact model, heuristic service-critical constructor and independent policy audit reconstruct the product-specific allocated share from the same generated job universe. The stock is therefore not credited independently to every product using that Final.

### Non-unit Final coefficients

If the Final-stage coefficient is `gamma_pF != 1`, a scheduled physical Final lot of `q` compound batches contributes:

```text
q / gamma_pF
```

customer-equivalent product batches. Exact-v5 service constraints, heuristic service-priority logic and post-solve audit use this same conversion.

## 10. Demand-time boundary and shortage fairness

Current demand scope is primarily daily/end-of-day. Native cumulative intra-day demand checkpoints are not yet part of the implemented formulation.

Current fairness:

```text
ratio_p = short_p / max(1,d_p)
fairness = max_p ratio_p
```

After total shortage is fixed, the policy minimizes the worst normalized routed-product shortage.

This fairness definition is a current software contract, not yet a final plant-approved business policy.

## 11. Production utility

For surplus `s_p`, target `k_p`, and `0 <= beta <= alpha`:

```text
U_p = alpha * min(s_p,k_p)
      + beta * max(0,s_p-k_p)
U = sum_p U_p
```

Production utility is optimized only after service shortage and fairness are protected. Because the production target is expanded before normal route generation, optional surplus includes its upstream route/aging/precedence.

Targets and marginal values remain calibration items. Zero-demand stock-building is not part of the current demand-relative utility contract.

## 12. Shift-extension cost

Each nominal shift may use one configured tier. Downtime can split it into effective solver windows, but exact/audit accounting maps those windows back to the nominal shift. The extension objective minimizes total selected/observed tier cost after higher policy levels are protected.

Current caveat: priced extension preserves nominal boundaries, so this mode is not yet the fully continuous usage-based overtime formulation proposed for the next model.

## 13. Emergency, contamination and weighing metrics

Lower-priority policy components include:

- emergency BINVX-on-C / line-rework-on-B batches when authorized;
- configured C-contamination batches;
- Heavy/Master-2 weighing-relief violations;
- direct heavy-heavy adjacency.

### Heavy/Master-2 plant-scope caveat

The current v3 implementation contains a stateful `heavy_seen_since_last_Master2` interpretation. Historical source wording, however, describes the older consecutive heavy/semi-heavy preference as mixer-A-specific. Exact machine scope and semi-heavy participation are unresolved plant semantics. Restricted `weighing_policy_machines` configuration therefore fails fast until issue #7 is resolved and scoped exact/audit/heuristic parity is implemented.

## 14. Schedule stability and WIP boundary

For movable baseline jobs, lower-priority stability terms measure:

- number of mixer changes;
- absolute start-time deviation.

Frozen work is hard-fixed rather than merely penalized.

Current replanning does **not** yet have a complete native running-WIP state such as `qty_done`, `qty_remaining`, `remaining_time`, QC/age state and persistent lot provenance. Real incident replanning therefore still requires state reconciliation outside the present fixed-job abstraction.

## 15. Full operational key — current software contract

For validated successful schedules, smaller is better lexicographically:

```text
(
  total_service_shortage,
  max_shortage_ratio,
  -production_utility,
  total_tardiness,
  extension_cost,
  emergency_batches,
  c_contamination_batches,
  weighing_relief_violations,
  heavy_adjacencies,
  baseline_machine_changes,
  baseline_start_deviation,
  sequence_setup,
  makespan
)
```

No weighted compensation across levels is permitted.

The ordering is implemented and tested as a software policy, but final plant approval—especially surplus vs tardiness/fairness semantics—remains a policy decision after the model foundation is frozen.

## 16. Exact solver — staged MILP v5

`banbury_aps/milp_v5.py` builds one hard model and exposes the objective stages sequentially.

For each nontrivial stage:

1. solve with remaining shared wall-clock budget;
2. record status/value/MIP gap/time;
3. if the stage closes under the configured proof criterion, add an **absolute** fixing band around its achieved value;
4. continue to the next stage;
5. otherwise stop and return the current valid incumbent/partial proof.

A lower stage is never optimized after an unclosed higher stage.

Status:

- `OPTIMAL_LEXICOGRAPHIC` — all stages satisfy exact proof criteria;
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` — all stages closed only under explicitly permitted approximate criteria;
- `LEXICOGRAPHIC_LIMIT_REACHED` — partial proof/incumbent.

MILP v4 remains frozen for `legacy_weighted`; its `OPTIMAL` status proves only that scalar formulation.

## 17. Large-instance hierarchical solver

The operational hierarchical path uses:

1. service-first precedence-aware gap insertion;
2. multiple seeded constructive candidates;
3. full-v3-key candidate ranking;
4. policy-native relocation/cross-machine search;
5. policy-native pair swap;
6. optional LNS with full-key acceptance.

### Explicit hierarchical heuristic — v2.5 correction

When `engine: heuristic` is requested under a hierarchical objective, each constructive restart is now evaluated separately with the full `hierarchical_v3` key. The legacy weighted scalar inside low-level construction no longer selects the final restart winner for hierarchical operation. Local/pair/LNS phases remain disabled for this explicit constructive-only request.

### Runtime budget caveat

The hierarchical portfolio shares one **phase-admission** wall budget. A phase already admitted completes atomically; a strict preemptive inner-loop deadline is still future work.

## 18. Public preflight and independent validator

Public preflight checks structural/master/scenario consistency and v2.5 lot-policy rules. Notably:

- `lot_sizing_policy.enabled` must be a boolean;
- min/max values must be positive integer/null as applicable;
- per-compound keys must be known;
- merged bounds are resolved against the technical/calendar hard maximum when base state is usable.

Package-level exact `solve(...)`, public generation, heuristic/local and validation paths use the current lot-policy-aware public contract.

`validate_result(...)` reconstructs canonical generated jobs and independently checks:

- exact scheduled/unscheduled accounting;
- malformed/non-finite/tampered rows;
- canonical identity and quantities;
- machine eligibility;
- duration and technical lot limits;
- explicit active min/max lot policy on emitted quantities;
- effective windows/downtime;
- machine overlap and setup;
- release;
- route precedence/aging/special spacing;
- fixed/frozen preservation.

Solver success plus validator success is the release boundary. If a solver-success candidate fails validation it becomes `VALIDATION_FAILED`; if the solver itself fails, its original status is preserved and validation remains diagnostic.

## 19. Replanning

Replanning is the same preparation/model/solver/validator under updated state plus baseline/frozen commitments. There is no separately maintained disruption formulation.

## 20. Current modeling boundaries / next-model backlog

The main current gaps are explicit rather than hidden:

- lot quantity is pre-generated rather than a joint scheduling variable;
- shared intermediate inventory allocation is deterministic preprocessing rather than endogenous optimization;
- route material flow/orphan optional upstream semantics need a stronger conservation model;
- demand is mainly end-of-day rather than cumulative time-phased checkpoints;
- running WIP/persistent lot identity is incomplete;
- weighing-room/pallet/aging-floor/QC/operator/raw-material capacities are not explicit resources;
- continuous capacity with priced extension still preserves nominal boundaries;
- hard due is exact-only operationally;
- Heavy/Master-2 scope and several plant parameters remain unresolved;
- hybrid time budget is not a hard preemptive deadline.

The proposed next-model foundation is tracked in issue #13 and `MODEL_FOUNDATION_DRAFT_FA.md`.

## 21. Production-release evidence

Before autonomous use require:

1. a trusted executed full regression suite for the release commit;
2. versioned authoritative plant master data;
3. resolution/sign-off of P0 plant ambiguities;
4. current runtime/CPU/RAM benchmarks on deployment hardware;
5. at least 4–8 weeks of historical replay;
6. disruption/WIP/freeze replanning tests;
7. shadow planning and planner override review;
8. objective/policy sign-off;
9. rollback/manual-control ownership.

Current GitHub Actions jobs repeatedly terminate before runner/step allocation (`steps=[]`, `runner_id=0`), so no hosted full-suite pass is claimed until pytest actually executes on a trusted runner.

Synthetic feasibility and exact proof on small instances are development evidence, not a factory release certificate.
