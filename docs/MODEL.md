# Banbury APS — Mathematical and Algorithmic Model Specification

This document is the authoritative technical specification of the Banbury APS model implemented in this repository. It describes what is generated, what is constrained, what is optimized, how exactness is reported, which solver-domain guards are currently active, and what still depends on plant confirmation.

Current audit/remediation status is tracked in `AUDIT_PROGRESS_2026_09_22_FA.md`.

The current implementation has one operational policy and two solver families:

1. **Operational policy (`objective_mode: hierarchical_v3`)** — strict lexicographic service/fairness/production/time/policy/stability objective.
2. **Exact operational solver (MILP v5)** — staged SciPy/HiGHS solves implementing that hierarchy for supported tractable instances.
3. **Large-instance operational solver** — validated hierarchical multi-start + policy-native local/pair-swap search + optional LNS for supported scenarios.
4. **Frozen legacy benchmark (`legacy_weighted`)** — MILP v4 / legacy hybrid retained only for reproducibility.

Every solver-success result is independently checked by `validate_result(...)`; solver status alone is not an operational release certificate.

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

Exact and heuristic paths share job generation, scenario preparation, plant-policy helpers and independent validation.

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
- solver/proof/search-budget controls.

### 3.3 Input integrity

Public preparation/preflight rejects malformed references, invalid calendar intervals, fractional batch counts where integer batches are required, invalid rule ranges and non-finite numeric values such as `NaN`/`Inf` before model construction.

---

## 4. Operational scenario preparation

All solver paths enter through one preparation contract.

### 4.1 Route-safe optional production target

If `production_utility_policy.enabled` is false, production target equals customer demand.

If enabled, original customer demand is retained separately in `_service_demand_by_product`, while `demand_by_product` is expanded to a finite production cap. Standard route generation is then run on the expanded target, so surplus cannot appear as Final-only work without upstream Master/aging requirements.

Current safety contract: optional surplus requires `allow_unmet: true`. Otherwise preparation fails fast rather than converting optional capacity-fill lots into mandatory demand.

### 4.2 Shared inventory ordering

When products consume a common intermediate, product iteration order is deterministic:

1. larger `product_priority`;
2. earlier due time;
3. original input order.

The generator consumes shared usable inventory in that explicit order before lot generation. This is deterministic preprocessing, not joint global inventory-allocation optimization.

### 4.3 Shift extension and downtime

If shift extension is enabled, nominal shifts are expanded to the largest configured tier, capped by the next nominal shift and horizon. Downtime is subtracted afterward, possibly splitting one nominal shift into multiple effective windows.

Tier validation requires:

- a regular tier with `extra_sec=0` and `cost=0`;
- finite/nonnegative values;
- unique increasing extension sizes;
- nondecreasing costs.

### 4.4 Freeze/fixed work

Explicit `fixed_jobs` are merged with baseline rows beginning before `freeze_until_sec`. Frozen rows preserve identity, mixer and start as hard commitments.

---

## 5. Route-aware job generation

For product `p` with route

```text
c1 -> c2 -> ... -> cK
```

requirements are propagated backward through route-stage coefficients `gamma_pk`, expressed as stage-compound batches per one final-equivalent product batch.

At stage `k`:

```text
gross_k = ceil(downstream_final_equivalent * gamma_pk)
inv_k   = min(inventory_remaining_ck, gross_k)
net_k   = gross_k - inv_k
next_downstream_final_equivalent = net_k / gamma_pk
```

The generator then:

1. deducts accepted usable inventory;
2. propagates only the residual upstream;
3. splits residual quantity by technical/window-aware lot limits;
4. creates precedence arcs between upstream/downstream lots whose final-equivalent quantity intervals overlap.

This interval-overlap rule avoids incorrect lot-number matching when stage quantities or coefficients differ.

---

## 6. Lot limits and processing duration

For compound `c`, executable lot limit is the minimum of:

- configured technical priority-size limit;
- maximum quantity that can fit at least one eligible effective window.

For job `j` on mixer `m`:

```text
d_jm = q_j * t_c(j),m
       + max(0, q_j - 1) * g_c(j)
       + embedded_cleaning_jm
```

Jobs are not intentionally split across availability windows.

---

## 7. Machine eligibility

Eligibility is centralized as plant policy and applied before optimization.

Configured logic includes, among other rules:

- A does not make Final work;
- Process Rework is A-only;
- BHLVX is A-only;
- B handles configured Finals/special types and allowed Masters;
- C handles configured normal/line-rework compounds;
- emergency BINVX-on-C and line-rework-on-B require explicit switches;
- `eligibility_overrides` supersede defaults when configured.

`feasible_machines(...)` further removes technically eligible mixers on which a lot cannot fit any effective window.

---

## 8. Route precedence, aging and special spacing

For process arc `(i,j) in P`:

```text
p_j <= p_i
S_j >= E_i + l_ij - M_ij * (1 - p_j)
```

Usually `l_ij` is upstream aging time. Configured special same-compound Final spacing may replace/augment ordinary lag semantics.

Before exact model construction, safe earliest/latest bounds are propagated through the precedence DAG. These bounds prune impossible machine-window assignments and tighten Big-M values.

---

# Part A — Hard feasibility model

## 9. Core decision variables

| Variable | Domain | Meaning |
|---|---|---|
| `p_j` | binary/logical | job selected/present |
| `u_j` | binary/logical | optional job missed |
| `x_jm` | binary/logical | assignment to mixer `m` |
| `z_jmw` | binary | effective-window choice |
| `S_j,E_j` | nonnegative | start/end time |
| `T_j` | nonnegative | tardiness |
| `y_ijm` | binary | immediate sequence arc `i -> j` on `m` |
| source/sink | binary/logical | path ends for each mixer |
| `Cmax` | nonnegative | makespan |

MILP v5 adds product shortage/surplus, fairness, surplus-band, extension-tier, weighing-state and stability variables.

## 10. Presence, assignment and window selection

For each job:

```text
p_j + u_j = 1
sum_m x_jm = p_j
sum_w z_jmw = x_jm
```

Mandatory/fixed jobs are forced present. An omitted optional job receives neither machine nor window.

## 11. Duration and release

```text
E_j - S_j = sum_m d_jm * x_jm
S_j >= r_j * p_j
```

Start/end are also bounded by propagated safe limits.

## 12. Effective-window containment

When `z_jmw = 1`, the complete job must fit inside the selected effective window. Job/window-specific bounds are used instead of one excessive global Big-M.

## 13. Machine sequence and setup

A retained sequence arc can be selected only when both endpoint jobs are assigned to that mixer. Source/sink and predecessor/successor equations form a time-consistent selected sequence.

For retained arc `(i,j,m)`:

```text
S_j >= E_i + delta_ijm - M_ijm * (1 - y_ijm)
```

This prevents overlap and reserves sequence-dependent setup/cleaning time.

Impossible arcs are pruned when precedence, fixed order or time bounds make them infeasible.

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

### Current backend contract

Hard due dates are feasibility constraints, not a larger tardiness weight.

- Exact MILP enforces the upper bound natively.
- Explicit heuristic/hybrid/local entry points currently reject `hard_due_dates: true`, because all insertion/rebuild neighborhoods do not yet enforce that upper bound natively.
- `engine: auto` forces exact MILP even when size thresholds would normally select the hybrid.

This exact-only behavior is the current safe contract until native heuristic hard-due support is implemented or the project confirms exact-only as permanent policy.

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

## 16. Customer-service accounting in final-equivalent units

For demanded product `p`:

- `d_p`: promised customer demand;
- `I_p^F`: accepted usable Final inventory **actually allocated to product p during canonical route generation**, converted to final-equivalent units;
- `Q_p^F`: scheduled routed Final output converted to final-equivalent units using the Final-stage coefficient.

Then:

```text
short_p   = max(0, d_p - I_p^F - Q_p^F)
surplus_p = max(0, I_p^F + Q_p^F - d_p)
```

Total service shortage is:

```text
sum_p short_p + direct_shortage + rework_shortage
```

Only Final output is customer-facing for routed products; upstream misses are not double-counted.

### Canonical allocation requirement

Raw `usable_inventory[final_compound]` must not be credited independently to every product using that Final. Shared stock is consumed during canonical route generation, so the service audit reconstructs each product's actual allocated share from the generated job universe.

Likewise, raw Final compound batches are not necessarily one-for-one customer units when the Final-stage coefficient is not `1.0`.

`banbury_aps/service_accounting.py` is the independent canonical accounting layer.

### Current solver-domain guard

Independent auditing supports the two cases below correctly, but native exact-v5 service constraints and heuristic service-critical construction do not yet have parity for them:

1. positive usable Final inventory shared by multiple demanded products;
2. Final-stage route coefficient != `1.0`.

Public exact/heuristic solve entry points therefore fail fast for these edge domains. This guard prevents the optimizer and independent audit from using different service definitions. It is an implementation limitation, not a business assumption.

## 17. Shortage fairness

```text
r_p = short_p / max(1,d_p)
fairness = max_p r_p
```

After total shortage is minimized, policy minimizes maximum normalized shortage ratio.

## 18. Piecewise-linear production utility

For surplus `s_p`, approved target `k_p`, and `0 <= beta <= alpha`:

```text
U_p = alpha * min(s_p,k_p)
      + beta * max(0,s_p-k_p)
U = sum_p U_p
```

The objective minimizes `-U` only after shortage/fairness are fixed. This is surplus utility only; customer demand is protected by earlier stages.

## 19. Shift-extension tier cost

Each nominal shift chooses one configured tier. Work assigned to downtime-fragmented effective windows belonging to that nominal shift must finish within the chosen endpoint.

Tier cost is the sum of selected nominal-shift costs.

## 20. Emergency and contamination metrics

Current policy counts configured cases such as:

- BINVX assigned to C under emergency authorization;
- line rework assigned to B when emergency mode permits;
- configured contamination-sensitive compounds on C.

These are soft objective terms when corresponding emergency switches allow the assignment.

## 21. Heavy/Master-2 weighing state — implementation vs plant scope

Current v5/audit implementation contains a stateful interpretation:

```text
heavy_seen_since_last_Master2
```

with behavior:

- path source starts clear;
- heavy Master sets state;
- Master 2 resets state;
- other/semi-heavy work carries state;
- a heavy job entered with state already set contributes a weighing-relief violation.

Immediate heavy-heavy arcs are counted separately.

### Scope caveat

Supplied source traceability explicitly describes the historical preference as avoiding heavy/semi-heavy consecutive work **on mixer A**. The broader all-path Heavy/Master-2 interpretation in parts of current v5/audit is therefore not yet confirmed plant truth. Exact machine scope and semi-heavy participation are unresolved in `DATA_ISSUES.md` and must be reconciled before autonomous release.

Do not present the broader implementation behavior as a confirmed factory rule merely because code currently contains it.

## 22. Schedule stability

For baseline schedule the model measures:

- number of machine changes;
- sum of absolute start-time deviations.

Frozen jobs remain hard-fixed. Stability terms apply only after earlier service/time/policy components are protected.

## 23. Full operational key

For successful validated schedules, smaller is better lexicographically:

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

No weighted compensation across levels is allowed.

A failed solver result is not assigned a fabricated operational key.

---

# Part C — Exact operational solver: MILP v5

## 24. Staged lexicographic algorithm

`banbury_aps/milp_v5.py` builds the hard model once, then solves policy stages sequentially.

For each nontrivial stage:

1. set stage objective;
2. call SciPy/HiGHS with remaining shared wall-clock budget;
3. record status/value/MIP gap/time;
4. if stage closes under configured criterion, add a tight fixing band;
5. continue to next stage;
6. otherwise stop and return current valid incumbent/partial-proof metadata if one exists.

A lower objective is never optimized after an unclosed higher objective.

## 25. Exact proof controls

```yaml
solver_time_limit_sec: 120
lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

Strict mode requests zero relative gap and rejects a loose approximate request unless explicit approximate permission is enabled.

Approximate permission is not forced labeling: if all stages actually satisfy exact numerical proof criteria, exact public status is retained.

## 26. Exact status semantics

- `OPTIMAL_LEXICOGRAPHIC` — every stage actually satisfies the exact proof criterion.
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` — every stage closed only under explicitly permitted approximate criterion; exact optimality is not claimed.
- `LEXICOGRAPHIC_LIMIT_REACHED` — feasible incumbent/partial proof; lower stages after the unclosed stage are not optimized.
- failure/infeasibility before a successful incumbent preserves an explicit solver status.

`kpis.lexicographic_stages` is the proof ledger.

## 27. Auto routing

Before solving, `solve_auto(...)` estimates generated jobs, feasible machine assignments and sequence-arc scale.

Ordinary routing:

- hierarchical + below exact thresholds → v5;
- hierarchical + above thresholds → hierarchical hybrid;
- legacy weighted + below thresholds → v4;
- legacy weighted + above thresholds → legacy hybrid.

Contract overrides may supersede thresholds. Currently hard-due scenarios force exact. Unsupported service-accounting edge domains fail fast before backend execution.

---

# Part D — Large-instance operational solver

## 28. Multi-start gap-insertion construction

The large-instance path places fixed work first and schedules predecessor-ready jobs into feasible holes before, between or after existing rows.

Placement checks include:

- effective calendar/downtime;
- release time;
- predecessor completion + aging;
- already-scheduled successor commitments;
- machine eligibility;
- processing duration;
- setup before/after insertion;
- baseline/emergency information.

Controlled seeds generate candidate attempts. Every completed successful candidate is ranked by the v3 policy key; failed attempts rank after every successful incumbent and receive no fabricated objective key.

## 29. Policy-native relocation and pair swap

`hierarchical_search.py` reuses feasibility reconstruction for proposed moves while candidate selection uses the v3 tuple.

Neighborhoods include:

- same-machine relocation;
- cross-machine relocation;
- same-machine pair swap.

Legacy scalar local search remains only for `legacy_weighted` reproducibility.

## 30. Large-neighborhood search and shared wall budget

LNS releases a related subset of movable jobs, fixes the complement at incumbent machine/start and repairs through precedence-aware construction.

Destroy families include tardy/latest work, setup-heavy boundaries, product-related work and contiguous machine blocks. A completed repair is accepted only if its hierarchical key does not worsen.

### Hierarchical portfolio budget

The hierarchical hybrid uses `solver_time_limit_sec` as one shared **phase-admission** wall budget across multi-start candidates and enabled local/pair/LNS phases.

- candidate zero is always attempted;
- no new phase starts after budget exhaustion;
- an admitted phase finishes atomically;
- any final-phase overrun is reported;
- actual evaluated-candidate count may be lower than requested maximum;
- `SolveResult.solve_seconds` reports whole portfolio wall time.

This is not yet a preemptive deadline inside a running neighborhood. Strict-SLA interruption inside local/LNS loops is open work.

---

# Part E — Frozen legacy benchmark

## 31. MILP v4

MILP v4 is retained as exact backend for `legacy_weighted` scenarios. Its weighted scalar broadly includes unmet quantity, tardiness, setup, makespan, heavy adjacency, emergency assignment and stability terms.

`OPTIMAL` from v4 proves only that frozen scalar expression. It is not operational-v3 optimality.

Frozen legacy fixtures remain for reproducibility; operational benchmark profiles may override objective mode in copied scenarios.

---

# Part F — Independent validation and release

## 32. Validator boundary

`validate_result(...)` reconstructs canonical jobs and independently checks, among other things:

- output rows are structurally valid mappings;
- scheduled/unscheduled IDs are nonempty, unique and nonoverlapping;
- canonical product/compound/stage/quantity identity;
- finite timing/KPI values;
- duration, ready-after-age, due/tardiness and shift-index consistency;
- machine eligibility;
- lot limits;
- effective-window/downtime containment;
- sequence-dependent setup/nonoverlap;
- release times;
- route precedence/aging/special spacing;
- fixed/frozen identity, machine and start preservation;
- generated batch accounting.

Malformed/non-finite rows are reported as errors without crashing the validator.

### Public status behavior

- solver-success + validator errors → `VALIDATION_FAILED`, `success=false`;
- solver failure/infeasibility keeps its original solver status; validation is diagnostic and does not mask root cause.

`release_eligible` requires solver success and valid independent validation.

## 33. Replanning workflow

At disruption/replan:

1. observe current plant state;
2. retain completed/committed work in baseline/fixed state;
3. set freeze boundary;
4. update remaining demand/inventory/material releases/downtime;
5. run normal preparation + solver portfolio + independent validation;
6. publish only a release-eligible result;
7. retain service, extension, stability, proof and timing KPIs for audit.

There is no separately maintained breakdown model that can diverge from base formulation.

---

## 34. Current modeling and implementation boundaries

Production resources still requiring authoritative data include:

- raw-material BOM and real-time stock consumption;
- weighing-room resource capacity;
- pallet/aging-floor capacity;
- QC/laboratory release capacity;
- operator/crew skill restrictions;
- energy/peak-power limits;
- complete recipe-to-recipe setup matrix;
- stochastic breakdown distributions;
- shelf-life/expiry dynamics inside horizon;
- per-shift customer-demand checkpoints;
- calibrated extension and soft-policy values;
- jointly optimized shared-intermediate inventory allocation.

Current implementation gaps that are explicitly guarded/tracked include:

- native exact/heuristic parity for shared positive Final stock across products;
- native exact/heuristic parity for non-unit Final-stage coefficients;
- native hard-due enforcement in heuristic/local-search moves;
- confirmed Heavy/Master-2 mixer scope and semi-heavy semantics;
- preemptive inner-loop wall-clock deadlines for strict hybrid SLA.

These are explicit boundaries, not hidden assumptions.

---

## 35. Production-validation protocol

Before automatic plant release:

1. version/freeze plant master data;
2. resolve P0 data/rule ambiguities or obtain formal acceptance;
3. confirm Heavy/semi-heavy/Master-2 and emergency semantics;
4. close or explicitly accept current guarded solver domains;
5. calibrate product priority, surplus target and extension-tier policy;
6. run complete regression suite on a trusted runner at the release commit;
7. replay at least 4–8 weeks of real operation;
8. test machine-failure/material-delay replanning;
9. shadow-plan with planners and record override reasons;
10. define runtime/quality targets on deployment hardware;
11. release only after data quality, constraint fidelity and rollback procedure are signed off.

At the 2026-09-22 audit snapshot, hosted GitHub Actions was failing before runner/step allocation, so there is no current trusted full-suite pass claim.

Synthetic feasibility or small-instance exact proof is development evidence, not a plant deployment certificate.

See also `OBJECTIVE_POLICY_V22.md`, `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`, `CONFIGURATION.md`, `DATA_REQUIREMENTS_FA.md`, `DATA_ISSUES.md`, `VALIDATION.md`, `DEPLOYMENT_CHECKLIST.md`, and `AUDIT_PROGRESS_2026_09_22_FA.md`.
