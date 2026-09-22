# Banbury APS — Mathematical and Algorithmic Model Specification

This document is the authoritative technical specification of the Banbury APS model implemented in this repository. It describes what is generated, what is constrained, what is optimized, how exactness is reported, and what remains an operational-data limitation.

The current implementation has one operational policy and two solver families:

1. **Operational policy (`objective_mode: hierarchical_v3`)** — strict lexicographic service/fairness/production/time/policy/stability objective.
2. **Exact operational solver (MILP v5)** — staged SciPy/HiGHS solves implementing that hierarchy for tractable instances.
3. **Large-instance operational solver** — validated hierarchical multi-start + policy-native local/pair-swap search + optional LNS.
4. **Frozen legacy benchmark (`legacy_weighted`)** — MILP v4 / legacy hybrid retained only for reproducibility.

Every published result is independently checked by `validate_result(...)`; solver status alone is not an operational release certificate.

---

## 1. Planning problem

At a planning event the system converts demand, accepted usable inventory and current plant state into executable Banbury priorities on mixers `A/B/C`.

The scheduler decides:

- which optional generated lots are produced inside the horizon;
- which technically eligible mixer processes each selected lot;
- which effective availability window contains it;
- start/end time and machine sequence;
- route/aging feasibility;
- setup/cleaning/separation capacity;
- emergency routing and other soft-policy choices;
- how a baseline schedule is replanned under downtime/material changes while preserving frozen commitments.

A model job is an executable **priority/lot**, not necessarily the whole daily requirement of a product.

---

## 2. Main sets and indices

| Symbol | Meaning |
|---|---|
| `J` | generated production priorities/jobs |
| `M` | mixers `{A,B,C}` |
| `E_j` | technically/time-window eligible mixers for job `j` |
| `W_m` | effective availability windows for mixer `m` |
| `P` | route/lot precedence arcs |
| `A_m` | retained feasible immediate-predecessor arcs on mixer `m` |
| `R` | products with customer-facing demand |
| `F` | routed Final jobs that can satisfy customer demand |
| `J_fix` | fixed/frozen jobs |

Exact and heuristic paths share job-generation, plant-policy, scenario-preparation and validator semantics.

---

## 3. Input layers

### 3.1 Plant master data (`plant.yaml`)

Slow-changing technical policy includes:

- machines;
- compounds/types;
- per-machine processing times;
- aging times;
- routes and route-stage coefficients;
- lot-size limits;
- machine eligibility and overrides;
- setup/cleaning rules;
- rework mapping/caps;
- heavy/semi-heavy and C-contamination classifications;
- legacy scalar weights used only by legacy/constructive internals.

### 3.2 Scenario state

Fast-changing run state includes:

- planning horizon and due times;
- customer demand;
- accepted usable inventory;
- product priority;
- material/weighing release times and blocked compounds;
- nominal shifts, extension tiers and downtime;
- baseline schedule/freeze boundary/fixed jobs;
- emergency-routing switches;
- optional route-safe production target;
- solver/proof controls.

---

## 4. Operational scenario preparation

All solver paths call the same preparation pipeline.

### 4.1 Route-safe optional production target

If `production_utility_policy.enabled` is false, the production target equals customer demand.

If enabled, original customer demand is retained separately in `_service_demand_by_product`, while `demand_by_product` is expanded to a finite production cap. Standard route generation is then run on the expanded target, so surplus cannot appear as Final-only work without its upstream Master/aging requirements.

Current safety contract: optional surplus requires `allow_unmet: true`. If surplus is enabled with `allow_unmet: false`, preparation fails fast instead of silently turning the expanded surplus target into mandatory hard demand. Customer service is still protected lexicographically ahead of surplus utility.

### 4.2 Shared intermediate inventory

When several products consume the same intermediate, product iteration order is deterministic:

1. larger `product_priority`;
2. earlier due time;
3. original input order.

The current generator consumes shared usable inventory according to this explicit order before lot generation. This is a reproducible operational allocation policy, not a joint global inventory-allocation optimization.

### 4.3 Shift extension and downtime

If shift extension is enabled, nominal shifts are expanded to the maximum configured tier, capped by the next nominal shift and planning horizon. Downtime is then subtracted, possibly splitting one nominal shift into several effective windows.

Tier definitions are validated so that:

- the regular tier has `extra_sec=0` and `cost=0`;
- extension values are unique/increasing;
- costs are nonnegative and nondecreasing.

These conditions keep exact-v5 tier selection and post-solve tier accounting semantically identical.

### 4.4 Freeze/fixed work

Explicit `fixed_jobs` are merged with baseline rows beginning before `freeze_until_sec`. Frozen rows preserve identity, mixer and start time as hard constraints.

---

## 5. Route-aware job generation

For product `p` with route

```text
c1 -> c2 -> ... -> cK
```

requirements are propagated backward through route-stage coefficients.

At each stage `k`:

```text
gross_k = ceil(downstream_final_equivalent * gamma_pk)
net_k   = max(0, gross_k - usable_inventory_ck)
```

The generator then:

1. deducts accepted usable inventory;
2. propagates the residual upstream;
3. splits residual quantity by technical/window-aware lot limits;
4. creates precedence arcs between upstream/downstream lots whose final-equivalent quantity intervals overlap.

This interval-overlap rule avoids incorrect lot-number matching when stage quantities or coefficients differ.

---

## 6. Lot limits and processing duration

For compound `c`, the executable lot limit is the minimum of:

- configured technical priority-size limit;
- the maximum quantity that can fit at least one eligible effective window.

For job `j` on mixer `m`:

```text
d_jm = q_j * t_c(j),m
       + max(0, q_j - 1) * g_c(j)
       + embedded_cleaning_jm
```

where `q_j` is batch count, `t` is per-batch mix time, and `g` is an optional inter-batch gap.

Jobs are not intentionally split across availability windows.

---

## 7. Machine eligibility

Eligibility is centralized as plant policy and applied before optimization.

Current configured logic includes restrictions such as:

- A does not make Final work;
- Process Rework is A-only;
- BHLVX is A-only;
- B handles configured Finals/special types and allowed Masters;
- C handles configured normal/line-rework compounds;
- emergency BINVX-on-C and line-rework-on-B require explicit switches;
- `eligibility_overrides` supersede defaults when configured.

`feasible_machines(...)` further removes technically eligible mixers on which the lot cannot fit any effective time window.

---

## 8. Route precedence, aging and special spacing

For process arc `(i,j) in P`:

```text
p_j <= p_i
S_j >= E_i + l_ij - M_ij * (1 - p_j)
```

Usually `l_ij` is the upstream aging time. Configured special same-compound Final spacing may replace the ordinary lag.

Before exact model construction, safe earliest/latest bounds are propagated through the precedence DAG. These bounds prune impossible machine-window assignments and tighten Big-M values.

---

# Part A — Hard MILP feasibility model

## 9. Decision variables

Core exact variables include:

| Variable | Domain | Meaning |
|---|---|---|
| `p_j` | `{0,1}` logically | job selected/present |
| `u_j` | `{0,1}` logically | optional job missed |
| `x_jm` | `{0,1}` logically | assignment to mixer `m` |
| `z_jmw` | `{0,1}` | effective-window choice |
| `S_j,E_j` | nonnegative | start/end time |
| `T_j` | nonnegative | tardiness |
| `y_ijm` | `{0,1}` | immediate sequence arc `i -> j` on `m` |
| source/sink | binary/logical | path ends for each mixer |
| `Cmax` | nonnegative | makespan |

MILP v5 adds policy variables described later: product shortage/surplus, fairness, surplus bands, extension-tier binaries, weighing state, stability deviations, etc.

## 10. Presence, assignment and window selection

For each job:

```text
p_j + u_j = 1
sum_m x_jm = p_j
sum_w z_jmw = x_jm
```

Mandatory/fixed jobs are forced present. An omitted optional job receives neither a machine nor a window.

## 11. Duration and release

```text
E_j - S_j = sum_m d_jm * x_jm
S_j >= r_j * p_j
```

Start/end are also bounded by safe propagated limits.

## 12. Effective-window containment

When `z_jmw = 1`, the whole job must fit inside that effective window. The implementation uses job/window-specific safe bounds rather than one global excessive Big-M.

## 13. Machine sequence and setup

A retained arc can be selected only when both endpoint jobs are assigned to the mixer.

Source/sink plus immediate-predecessor/successor flow equations form one time-consistent sequence path for selected work on each mixer.

For retained arc `(i,j,m)`:

```text
S_j >= E_i + delta_ijm - M_ijm * (1 - y_ijm)
```

This simultaneously prevents overlap and reserves sequence-dependent setup/cleaning time.

Impossible arcs are removed before solve if precedence, fixed ordering or timing bounds make them impossible.

## 14. Tardiness and hard due dates

For a due job:

```text
T_j >= E_j + age_j - D_j - M_j(1-p_j)
T_j >= 0
```

If `hard_due_dates` is enabled:

```text
E_j + age_j <= D_j + M_j(1-p_j)
```

Makespan satisfies `Cmax >= E_j` for every selected job.

## 15. Fixed/frozen work and replanning

For fixed job `j` with committed mixer `m(j)` and start `s_fix_j`:

```text
p_j = 1
x_j,m(j) = 1
S_j = s_fix_j
```

Replanning uses the same model after updating demand, inventory, releases, downtime, baseline and freeze state.

---

# Part B — Operational objective `hierarchical_v3`

## 16. Customer-service accounting

For demanded product `p`:

```text
short_p   = max(0, d_p - I_p^F - Q_p^F)
surplus_p = max(0, I_p^F + Q_p^F - d_p)
```

where `I_p^F` is accepted usable Final inventory and `Q_p^F` is scheduled routed Final output.

Total service shortage is:

```text
sum_p short_p + direct_shortage + rework_shortage
```

Only Final output is customer-facing for routed products; upstream misses are not double-counted.

## 17. Shortage fairness

```text
r_p = short_p / max(1,d_p)
fairness = max_p r_p
```

After total shortage is minimized, the policy minimizes the maximum normalized shortage ratio.

## 18. Piecewise-linear production utility

For surplus `s_p`, approved target `k_p`, and `0 <= beta <= alpha`:

```text
U_p = alpha * min(s_p,k_p)
      + beta * max(0,s_p-k_p)
U = sum_p U_p
```

The objective minimizes `-U` only after shortage/fairness are fixed.

This utility applies to **surplus only**. Customer demand service is represented by the earlier shortage stages.

## 19. Shift-extension tier cost

Each nominal shift chooses one configured tier. Work assigned to any downtime-fragmented effective window belonging to that nominal shift must finish within the selected tier endpoint.

The cost component is the sum of selected nominal-shift tier costs.

## 20. Emergency and contamination metrics

Current policy counts, among configured cases:

- BINVX assigned to C as emergency use;
- line rework assigned to B when emergency mode permits it;
- configured contamination-sensitive compounds assigned to C.

These are soft objective terms, not technical infeasibility, when their emergency switches allow the assignment.

## 21. Heavy/Master-2 weighing state

The operational rule is not merely immediate adjacency.

For each mixer path v5 propagates a binary state:

```text
heavy_seen_since_last_Master2
```

- path source starts clear;
- heavy Master sets the state;
- Master 2 resets it;
- other/semi-heavy work carries it forward;
- a heavy job entered with state already set contributes a weighing-relief violation.

Immediate heavy-heavy arcs are counted separately as the next objective component.

## 22. Schedule stability

For a baseline schedule the model measures:

- number of machine changes;
- sum of absolute start-time deviations.

Frozen jobs remain hard-fixed. Stability terms apply only after service/time/soft-policy components ahead of them have been protected.

## 23. Full operational key

For valid schedules, smaller is better lexicographically:

```text
(
  total_service_shortage,
  max_shortage_ratio,
  -production_utility,
  total_tardiness,
  extension_cost,
  emergency_batches,
  C_contamination_batches,
  weighing_relief_violations,
  heavy_adjacencies,
  baseline_machine_changes,
  baseline_start_deviation,
  sequence_setup,
  makespan
)
```

No weighted compensation across these levels is allowed.

---

# Part C — Exact operational solver: MILP v5

## 24. Staged lexicographic algorithm

`banbury_aps/milp_v5.py` builds the hard model once, then solves 13 stages in the order above.

For stage `k`:

1. set the stage objective;
2. call SciPy/HiGHS with the remaining shared wall-clock budget;
3. record status/value/MIP gap/time;
4. if the stage is proved under the configured proof criterion, add a tight fixing constraint around its optimum;
5. continue to stage `k+1`;
6. otherwise stop immediately and return the best valid incumbent with partial-proof metadata.

A lower objective is never optimized after an unproved higher objective.

## 25. Exact proof controls

```yaml
solver_time_limit_sec: 120
lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

The default is proof-oriented: v5 requests zero relative gap per stage. The old `mip_rel_gap` remains a legacy-v4 control unless approximate lexicographic proof is explicitly enabled.

## 26. Exact status semantics

- `OPTIMAL_LEXICOGRAPHIC` — all 13 stages reached and proved under the configured criterion.
- `LEXICOGRAPHIC_LIMIT_REACHED` — a feasible incumbent exists but the current stage was not proved; this is not a global lexicographic-optimality certificate.
- failure/infeasibility before an incumbent is returned with an explicit lexicographic status.

`kpis.lexicographic_stages` is the proof ledger.

## 27. Auto routing

Before solving, `solve_auto(...)` estimates generated jobs, feasible machine assignments and sequence-arc scale.

- hierarchical + below exact thresholds → v5;
- hierarchical + above thresholds → hierarchical hybrid;
- legacy weighted + below thresholds → v4;
- legacy weighted + above thresholds → legacy hybrid.

---

# Part D — Large-instance operational solver

## 28. Multi-start gap-insertion construction

The large-instance path places fixed work first and repeatedly schedules predecessor-ready jobs into feasible holes before, between or after existing rows.

Placement checks:

- effective calendar/downtime;
- release time;
- predecessor completion + aging;
- already-scheduled successor commitments;
- machine eligibility;
- processing duration;
- setup before/after insertion;
- baseline/emergency information.

Controlled seeds generate multiple completed candidates. Every completed candidate is ranked by the v3 policy key.

## 29. Policy-native relocation and pair swap

`hierarchical_search.py` reuses the established full feasibility reconstruction for every proposed move, but candidate selection itself uses the v3 tuple.

This matters because a policy-improving move is allowed even if its historical weighted scalar diagnostic becomes numerically worse.

Neighborhoods include:

- same-machine relocation;
- cross-machine relocation;
- same-machine pair swap.

Legacy scalar local search remains only for `legacy_weighted` reproducibility.

## 30. Large-neighborhood search

LNS releases a related subset of movable jobs, fixes the complement at incumbent machine/start, and repairs the neighborhood through the same precedence-aware gap-insertion constructor.

Destroy families include:

- tardy/latest work;
- setup-heavy boundaries;
- product-related work;
- contiguous machine blocks.

A repair is accepted only if its complete hierarchical key does not worsen.

---

# Part E — Frozen legacy benchmark

## 31. MILP v4

MILP v4 is retained unchanged as the exact backend for `legacy_weighted` scenarios. It solves a weighted scalar broadly containing unmet quantity, tardiness, setup, makespan, heavy adjacency, emergency assignment and stability terms.

`OPTIMAL` from v4 proves only that frozen scalar expression. It is intentionally not presented as operational-v3 optimality.

Frozen `scenario_small.yaml` and `scenario_stress.yaml` remain legacy-weighted regression fixtures; benchmark profiles can override their objective mode without rewriting the fixtures.

---

# Part F — Independent validation

## 32. Validator boundary

`validate_result(...)` independently checks, among other things:

- each generated job is scheduled or explicitly unscheduled exactly once;
- machine eligibility;
- processing duration and lot limits;
- effective-window containment and downtime;
- machine overlap and sequence-dependent setup;
- release times;
- route precedence/aging/special spacing;
- fixed/frozen identity, machine and start preservation;
- malformed/unknown schedule rows without crashing the validator.

`solve_auto(...)` converts the public result to `VALIDATION_FAILED` if hard validator errors remain.

---

## 33. Replanning workflow

At a disruption/replan event:

1. observe current time and plant state;
2. retain completed/committed work in baseline/fixed state;
3. set the freeze boundary;
4. update remaining demand/inventory/material releases/downtime;
5. run normal preparation + auto solver + independent validation;
6. publish only a validated result;
7. retain service, extension, stability and proof KPIs for audit.

There is no separately maintained “breakdown model” that can diverge from the base formulation.

---

## 34. Current modeling boundaries

The optimizer architecture now aligns exact and large-instance operational objectives, but several production resources still require authoritative data before they can be modeled as hard constraints:

- raw-material BOM and real-time stock consumption;
- weighing-room resource capacity;
- pallet/aging-floor capacity;
- QC/laboratory release capacity;
- operator/crew skill restrictions;
- energy/peak-power limits;
- complete recipe-to-recipe setup matrix;
- stochastic breakdown distributions;
- shelf-life/expiry dynamics inside the horizon;
- per-shift customer-demand checkpoints;
- calibrated economic/operational tier and soft-policy values;
- jointly optimized shared-intermediate inventory allocation.

These are explicit extension points, not hidden assumptions.

---

## 35. Production-validation protocol

Before automatic plant release:

1. version/freeze plant master data;
2. resolve P0 data ambiguities;
3. confirm heavy/semi-heavy/Master-2 and C-emergency semantics;
4. calibrate product priority, surplus target and extension-tier policy;
5. run the complete regression suite on a trusted runner;
6. replay at least 4–8 weeks of real operation;
7. test machine-failure/material-delay replanning;
8. shadow-plan with planners and record override reasons;
9. define runtime/quality targets on deployment hardware;
10. release only after data quality and constraint fidelity are signed off.

Synthetic feasibility or a small-instance exact proof is development evidence, not a plant deployment certificate.

See also `OBJECTIVE_POLICY_V22.md`, `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`, `DATA_REQUIREMENTS_FA.md`, `VALIDATION.md`, and `DEPLOYMENT_CHECKLIST.md`.
