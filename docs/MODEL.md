# Banbury APS — Mathematical and Algorithmic Model Specification

This is the authoritative technical specification of the current Banbury APS implementation (`v2.4.2-dev`). It describes the common state model, hard constraints, operational objective, exact/heuristic solver split, proof semantics and current plant-data boundaries.

## 1. Planning problem

At each planning/replanning event the system converts demand, usable inventory, material readiness, calendars, downtime and published-plan commitments into executable Banbury priorities on mixers `A/B/C`.

A generated job is an executable lot/priority. Decisions include:

- whether an optional generated lot is produced;
- eligible mixer assignment;
- effective availability window;
- start/end time;
- machine sequence;
- route/aging/setup feasibility;
- optional emergency/extension decisions;
- replanning stability around the previously released schedule.

## 2. Input layers

### Plant/master data

`plant.yaml` contains:

- machines and compounds;
- compound type and processing times;
- aging times;
- routes and route-stage coefficients;
- lot-size rules;
- technical machine eligibility;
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
- shifts, extension tiers and downtime;
- emergency switches;
- baseline/freeze/fixed work;
- optional route-safe production target;
- solver/search/proof controls.

Malformed/non-finite values and broken references fail preflight before model construction.

## 3. Scenario preparation

### Customer demand vs production target

Raw `demand_by_product` is promised demand. If production utility is enabled, preparation stores promised demand in `_service_demand_by_product` and expands `demand_by_product` only to a finite production cap.

`allow_unmet: true` is required with surplus utility so optional capacity-fill lots remain optional.

### Shared inventory order

When several products consume the same stock pool, generation order is deterministic:

1. higher `product_priority`;
2. earlier due time;
3. original demand order.

This is an explicit allocation policy, not joint inventory optimization.

### Calendar normalization

Optional shift-extension capacity is expanded first; downtime is then subtracted. Lot generation and every solver consume the same normalized effective windows, avoiding different job universes between preprocessing and search.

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

Residual stage quantity is split by lot limits. Precedence arcs are created by overlap of final-equivalent quantity intervals, rather than naive lot-number matching.

## 5. Processing duration and lot limits

For job `j` on mixer `m`:

```text
d_jm = q_j * t_jm
       + max(0, q_j - 1) * inter_batch_gap_j
       + embedded_cleaning_jm
```

Executable lot limit is bounded by both configured technical limit and the amount that can fit an eligible effective window. Jobs are not intentionally split across windows.

## 6. Machine eligibility

Eligibility is centralized in plant policy and scenario emergency switches. Current configured rules include, among others:

- A does not make Final work;
- Process Rework is A-only;
- BHLVX is A-only;
- B handles configured Finals/special types and allowed Masters;
- C handles configured normal/line-rework compounds;
- BINVX-on-C and line-rework-on-B require explicit emergency authorization;
- explicit `eligibility_overrides` supersede defaults.

A technically eligible mixer is further removed if the lot cannot fit any effective window.

## 7. Hard feasibility formulation

For each job `j`:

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

Window-choice constraints contain the complete job in one effective window.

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

## 8. Customer service in final-equivalent units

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

Only routed Final output is customer-facing; missing upstream work is not double-counted.

### Shared Final stock

One physical Final stock pool is consumed once during canonical route generation. The exact model, heuristic service-critical constructor and independent policy audit reconstruct the product-specific allocated share from the same generated job universe. The stock is therefore not credited independently to every product using that Final.

### Non-unit Final coefficients

If the Final-stage coefficient is `gamma_pF != 1`, a scheduled physical Final lot of `q` compound batches contributes:

```text
q / gamma_pF
```

customer-equivalent product batches. Exact-v5 service constraints, heuristic service-priority logic and post-solve audit use this same conversion.

## 9. Shortage fairness

```text
ratio_p = short_p / max(1,d_p)
fairness = max_p ratio_p
```

After total shortage is fixed, the policy minimizes the worst normalized product shortage.

## 10. Production utility

For surplus `s_p`, target `k_p`, and `0 <= beta <= alpha`:

```text
U_p = alpha * min(s_p,k_p)
      + beta * max(0,s_p-k_p)
U = sum_p U_p
```

Production utility is optimized only after service shortage and fairness are protected. Because the production target is expanded before normal route generation, optional surplus includes its upstream route/aging/precedence.

## 11. Shift-extension cost

Each nominal shift chooses one configured tier. Downtime may split it into effective solver windows, but exact/audit accounting maps those windows back to the nominal shift. Tier endpoint constrains work assigned to that shift; stage 5 minimizes total selected tier cost.

## 12. Emergency, contamination and weighing metrics

Lower-priority policy components include:

- emergency BINVX-on-C / line-rework-on-B batches when authorized;
- configured C-contamination batches;
- Heavy/Master-2 weighing-relief violations;
- direct heavy-heavy adjacency.

### Heavy/Master-2 plant-scope caveat

The current v3 implementation contains a stateful `heavy_seen_since_last_Master2` interpretation. Historical source wording, however, describes the older consecutive heavy/semi-heavy preference as mixer-A-specific. Exact machine scope and semi-heavy participation are unresolved plant semantics. Restricted `weighing_policy_machines` configuration therefore fails fast until issue #7 is resolved and scoped exact/audit/heuristic parity is implemented.

## 13. Schedule stability

For movable baseline jobs, lower-priority stability terms measure:

- number of mixer changes;
- absolute start-time deviation.

Frozen work is hard-fixed rather than merely penalized.

## 14. Full operational key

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

## 15. Exact solver — staged MILP v5

`banbury_aps/milp_v5.py` builds one hard model and exposes the 13 objective stages sequentially.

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

## 16. Large-instance hierarchical solver

The operational hybrid path uses:

1. service-first precedence-aware gap insertion;
2. multiple seeded candidates ranked by the full v3 key;
3. policy-native relocation/cross-machine search;
4. policy-native pair swap;
5. optional LNS with full-key acceptance.

The portfolio shares one phase-admission wall budget. A phase already admitted completes atomically; a strict preemptive inner-loop deadline is future work.

## 17. Independent validator

`validate_result(...)` reconstructs the canonical generated jobs and independently checks:

- exact scheduled/unscheduled accounting;
- malformed/non-finite/tampered rows;
- canonical identity and quantities;
- machine eligibility;
- duration/lot limits;
- effective windows/downtime;
- machine overlap and setup;
- release;
- route precedence/aging/special spacing;
- fixed/frozen preservation.

Solver success plus validator success is the release boundary. If a solver-success candidate fails validation it becomes `VALIDATION_FAILED`; if the solver itself fails, its original status is preserved and validation remains diagnostic.

## 18. Replanning

Replanning is the same preparation/model/solver/validator under updated state plus baseline/frozen commitments. There is no separately maintained disruption formulation.

## 19. Current modeling boundaries

Production deployment still depends on authoritative data/confirmation for areas such as:

- full raw-material/BOM and real-time consumption;
- weighing-room/pallet/aging-floor/QC capacity;
- operator/crew restrictions;
- complete recipe-to-recipe setup matrix;
- energy limits;
- shelf-life dynamics;
- per-shift demand checkpoints;
- calibrated extension/emergency/surplus values;
- plant-confirmed Heavy/Master-2 scope;
- live WIP/downtime/inventory feeds.

## 20. Production-release evidence

Before autonomous use require:

1. a trusted executed full regression suite for the release commit;
2. versioned authoritative plant master data;
3. resolution/sign-off of P0 plant ambiguities;
4. at least 4–8 weeks of historical replay;
5. disruption/freeze replanning tests;
6. shadow planning and planner override review;
7. measured runtime/quality targets on deployment hardware;
8. rollback/manual-control ownership.

Synthetic feasibility and exact proof on small instances are development evidence, not a factory release certificate.