# Banbury APS — Mathematical and Algorithmic Model Specification

This document is the authoritative technical specification of the Banbury APS model implemented in this repository. It describes **what is modeled, what is optimized, what is validated, and what is intentionally not yet modeled**.

The implementation has two distinct optimization semantics and they must not be confused:

1. **Operational policy (`objective_mode: hierarchical_v2`)** — strict lexicographic demand-service policy used by the operational hybrid/replanning path.
2. **Exact legacy benchmark (`objective_mode: legacy_weighted`)** — weighted scalar MILP solved by HiGHS. `OPTIMAL` refers only to this exact formulation.

The operational model is intentionally conservative: a mathematically attractive schedule is rejected if it violates the independently implemented validator.

---

## 1. Planning problem

The system converts product demand, current usable inventory and plant state into executable production priorities on Banbury mixers A/B/C.

The scheduler must determine:

- which generated priorities are produced inside the horizon when unmet work is allowed;
- which eligible mixer runs each priority;
- which effective availability window contains the priority;
- start/end time and machine sequence;
- whether upstream material has completed required aging before downstream use;
- setup/cleaning/separation capacity;
- emergency-machine use and other soft operational preferences;
- how a running schedule is replanned after downtime/material changes while preserving frozen work.

A model job is an operational **priority/lot**, not necessarily a whole-day product requirement.

---

## 2. Main sets

| Symbol | Meaning |
|---|---|
| `J` | generated production priorities/jobs |
| `M` | mixers `{A,B,C}` |
| `E_j` | eligible mixers for priority `j` |
| `W_m` | effective availability windows for mixer `m` after downtime/policy preprocessing |
| `P` | technology/lot precedence arcs |
| `R` | product routes |
| `F` | demand-facing final priorities |

The same job-generation and validator semantics are used by exact and heuristic paths.

---

## 3. Input layers

### 3.1 Plant master data (`plant.yaml`)

Slow-changing technical policy:

- machines;
- compound types;
- per-machine batch processing time;
- aging time;
- routes and route-stage coefficients;
- lot-size/priority limits;
- machine eligibility;
- cleaning/setup rules;
- rework policy;
- soft sequencing preferences;
- objective/operational default weights.

### 3.2 Scenario state

Fast-changing planning state:

- horizon and daily due times;
- product demand;
- usable/aged inventory;
- product priority;
- material/weighing release times;
- blocked compounds;
- nominal shifts and machine downtime;
- baseline schedule/freeze window;
- fixed jobs;
- emergency-routing switches;
- solver controls;
- optional shift-extension policy.

---

## 4. Demand expansion and inventory netting

For product `p` with route

`c_1 -> c_2 -> ... -> c_K`

final demand is propagated backward through stage coefficients.

At each stage:

1. compute gross stage requirement;
2. subtract only **usable** inventory;
3. propagate the remaining requirement upstream;
4. split the net requirement into executable priorities using the applicable lot limit.

Inventory entered in `usable_inventory` must already be accepted/usable; isolated, rejected, unaged, reserved or expired inventory must not be counted as available supply.

### 4.1 Shared intermediate inventory

When multiple products consume the same intermediate (notably BHLVX for HTU/ILU/IRU), inventory is allocated before lot generation by:

1. larger `product_priority`;
2. earlier product due time;
3. original demand input order.

This policy prevents accidental allocation by YAML/dictionary order. It is an operational policy, not a proof of globally optimal inventory allocation.

### 4.2 Route-stage coefficients

Non-1:1 consumption ratios are explicit configuration. Current BHLVX coefficients are provisional and remain subject to plant confirmation.

---

## 5. Priority generation

For compound `c`, the lot limit is the minimum of:

- configured technical priority-size limit;
- a derived maximum quantity that can physically fit in at least one eligible effective shift window.

Current examples include:

- default Final: 60 batches;
- GIKUW/GILUW/GJKVW: 8;
- BHLVX: 11;
- CIKUX/DIKUX: provisional 20;
- line rework: 30.

Priorities are not intentionally split across availability windows.

---

## 6. Processing and setup time

For job `j`, compound `c`, mixer `m`:

`P_jm = q_j * t_cm + (q_j - 1) * g_c + embedded_clean_jm`

where:

- `q_j` = batches in the priority;
- `t_cm` = per-batch mixing time;
- `g_c` = optional within-priority inter-batch gap;
- `embedded_clean_jm` = mandatory cleaning capacity modeled inside the priority where appropriate.

Machine transitions also have sequence-dependent setup:

`delta(i,j,m)`.

The current transition function includes the general between-priority gap and documented special cleaning rules. A complete recipe-to-recipe setup matrix remains a plant-data requirement.

---

## 7. Technology precedence and aging

If `i -> j` is a route precedence arc:

`start_j >= end_i + lag_ij`.

For ordinary stage transitions:

`lag_ij = aging_after_i`.

For configured same-compound priority-spacing rules (for example GIKUW/GILUW/GJKVW), the lag is the configured special separation.

When stage coefficients differ from 1:1, lots are connected using overlapping **final-equivalent quantity intervals**, rather than naively matching lot numbers.

---

## 8. Machine eligibility

Eligibility is centralized as plant policy and is separate from the mathematical solver.

Current strict interpretation includes:

- A cannot make Final;
- Process Rework is A-only;
- BHLVX is A-only;
- B handles Finals/CQR/900/MSL/White and explicitly enabled Masters;
- C handles the configured normal and line-return-rework compounds;
- emergency BINVX on C and emergency line rework on B require explicit switches;
- `eligibility_overrides` can replace default policy.

This separation is important because the source timing table and narrative restrictions are not perfectly identical.

---

## 9. Effective calendars and downtime

Nominal shift windows are preprocessed before scheduling.

`machine_downtime` is subtracted from the nominal calendar. This can split one nominal shift into multiple effective windows and can reduce the maximum feasible lot size.

### 9.1 Optional shift-extension policy

The supplied objective note describes four capacity tiers:

- 420 min — regular production;
- 440 min — overlap;
- 460 min — cooperation;
- 480 min — overlap + cooperation.

The repository exposes this through `shift_extension_policy`. Extension is a **capacity decision**, not a per-shift-demand model. The operational KPI charges the smallest tier actually used. Numerical tier costs are configurable and currently provisional unless plant-calibrated values are supplied.

---

## 10. Replanning and frozen work

The model supports:

- `baseline_schedule`;
- `freeze_until_sec`;
- explicit `fixed_jobs`;
- machine downtime updates;
- material release changes.

Baseline jobs whose start is before the freeze threshold become hard frozen jobs. Frozen work must preserve its machine and start time. The validator independently verifies those commitments.

This is the current bridge toward a future event-driven simulator/agent architecture: replanning is represented as a new state with committed work fixed and remaining decisions reopened.

---

# Part A — Operational objective (`hierarchical_v2`)

## 11. Why weighted sums were not sufficient

A single weighted score creates two risks:

1. one product shortage can theoretically be compensated by improvement in a lower-level KPI;
2. counting every missing upstream route stage can count the same downstream service failure multiple times.

The operational policy therefore compares candidate schedules **lexicographically** rather than relying on fragile weight magnitudes.

## 12. Demand-facing shortage

For routed products, service shortage is counted at the **Final stage only**. Missing Master1/Master2 priorities are not separately counted as additional customer/demand shortage for the same final demand.

Direct requirements and independent rework requirements are counted directly.

This produces a demand-facing shortage measure rather than a sum of all missing intermediate work.

## 13. Shortage balance / fairness

For product `p`:

`shortage_ratio_p = missing_final_batches_p / demand_p`.

The second service criterion is:

`max_p shortage_ratio_p`.

This discourages a schedule that satisfies one product fully while leaving another disproportionately short, even when total missing batches are similar.

Alternative fairness definitions can be substituted later, but this one is transparent and scale-normalized.

## 14. Operational lexicographic key

Candidate schedules are compared in this strict order:

1. hard infeasibility / fixed-job failure;
2. total demand-facing shortage batches;
3. maximum normalized product shortage;
4. total tardiness;
5. shift-extension tier cost;
6. emergency assignment usage;
7. heavy/semi-heavy undesirable adjacency;
8. baseline machine changes;
9. baseline start-time deviation;
10. setup/cleaning time;
11. makespan.

A lower-level improvement cannot buy off a worse higher-level service result.

The evaluated components are exposed under:

`kpis.policy_objective`.

---

## 15. Coverage / production above demand

The supplied discussion considers giving a smaller utility to production above daily demand, potentially up to a target coverage such as two periods.

This repository **does not yet generate surplus Final lots**, because doing so safely requires generation of the complete optional upstream route with:

- route coefficients;
- aging;
- materials/release;
- shared inventory;
- capacity;
- expiry/storage/pallet policy.

Therefore `coverage_policy.enabled: true` currently fails fast rather than producing physically inconsistent surplus.

The intended future hierarchy is:

1. meet/ balance required demand;
2. only then increase useful target coverage;
3. no reward beyond a configured target unless explicitly approved.

---

# Part B — Exact MILP benchmark (`legacy_weighted`)

## 16. Exact decision variables

The current exact backend is MILP v4 using SciPy/HiGHS.

Core variables include:

- `p_j`: priority present;
- `u_j`: priority missed where allowed;
- `x_jm`: machine assignment;
- `z_jmw`: shift/window choice;
- `S_j`, `E_j`: start/end;
- `T_j`: tardiness;
- machine immediate-predecessor/source/sink variables;
- makespan variable.

The formulation is sparse.

## 17. Exact constraints

The MILP contains:

- presence/miss balance;
- machine assignment;
- availability-window choice;
- start/end duration identity;
- release constraints;
- machine path flow;
- sequence-dependent setup;
- route precedence/aging;
- special priority spacing;
- fixed machine/start constraints;
- tardiness;
- makespan.

### 17.1 MILP v4 preprocessing

Before model construction, v4 propagates safe earliest/latest time bounds through the technology DAG. Impossible machine/shift alternatives and some impossible sequence arcs are removed before HiGHS is called.

Normal due dates remain soft unless explicitly configured otherwise.

## 18. Exact objective

The exact backend still solves a weighted scalar objective broadly consisting of:

`unmet + tardiness + makespan + setup + heavy adjacency + emergency assignment + stability`.

The exact benchmark scenarios are frozen to `objective_mode: legacy_weighted` for reproducibility.

`OPTIMAL` means HiGHS proved optimality for this exact weighted formulation. It does **not** prove optimality for the operational hierarchical policy.

The next exact-model milestone is staged lexicographic MILP v5.

---

# Part C — Large-instance operational solver

## 19. Feasible construction

The operational large-instance path uses multi-start, precedence-aware gap insertion. It can place jobs before, between and after frozen work rather than append-only sequencing.

Candidate placement checks include:

- effective calendar/downtime;
- release time;
- predecessor completion + aging;
- successor/frozen commitments;
- machine eligibility;
- processing duration;
- setup before and after insertion;
- emergency penalties/stability information.

Multiple deterministic/randomized restarts create alternative incumbents.

## 20. Local improvement

Validated incumbents can be improved by:

1. insertion/relocation neighborhood;
2. optional cross-machine relocation;
3. same-machine pair-swap neighborhood.

Every candidate is reconstructed against model constraints before acceptance.

Under `hierarchical_v2`, a move is accepted only if the strict policy key is not worsened. A lower-level setup/makespan improvement cannot worsen demand service.

---

## 21. Independent validator

`validate_result(...)` is deliberately separate from the solver path.

It checks, among other things:

- requested/scheduled/unscheduled accounting;
- machine eligibility;
- processing duration;
- effective calendar containment;
- machine overlap and required setup;
- release times;
- route precedence and aging;
- special spacing;
- lot-size limits;
- fixed/frozen job requirements.

A result that fails validation must not be released operationally, regardless of solver status.

---

## 22. Status semantics

- `OPTIMAL` — global optimality proven for the exact legacy-weighted MILP instance.
- `LIMIT_REACHED` — exact search stopped before proof; an incumbent may exist.
- `INFEASIBLE` — exact formulation has no feasible schedule under the supplied hard constraints.
- `HEURISTIC_FEASIBLE` — validated operational incumbent; no global-optimality claim.
- `HEURISTIC_LOCAL_IMPROVED` — validated heuristic incumbent improved by local search; no global-optimality claim.

---

## 23. Current modeling boundaries

Not yet modeled as fully authoritative resource constraints because confirmed data are missing:

- raw-material BOM and real-time stock consumption;
- weighing-room resource capacity;
- pallet/aging-floor capacity;
- QC/laboratory release capacity;
- operator/crew skill restrictions;
- energy/peak-power limits;
- complete sequence-dependent setup matrix;
- stochastic breakdown distributions;
- explicit shelf-life/expiry inventory dynamics inside the scheduling horizon;
- route-safe surplus/coverage production;
- per-shift demand checkpoints;
- calibrated monetary costs for overtime/setup/emergency routing.

These are explicit extension points, not hidden assumptions.

---

## 24. Future event-driven decision engine

A natural next architecture is an event-driven simulator in which state contains mixer status, WIP, aging inventory, material readiness, shift capacity, demand and frozen commitments. An action is an eligible `(mixer, compound, batch_count)` choice, with infeasible actions masked by the same plant-policy layer.

The existing model then becomes:

- source of plant constraints/action masking;
- benchmark/oracle for small cases;
- rollout baseline for greedy/beam/MCTS/RL policies;
- independent validator for simulator-generated schedules.

The simulator should be developed only after state/action/reward semantics are frozen; otherwise RL would learn inconsistencies rather than improve decisions.

---

## 25. Production-validation protocol

Before automatic operational release:

1. freeze/version plant master data;
2. resolve P0 ambiguities in `DATA_ISSUES.md`;
3. calibrate shift-extension and soft-policy costs;
4. replay at least 4–8 weeks of real historical operation;
5. compare service, fairness, tardiness, setup, overtime, stability and planner overrides;
6. run machine-failure/material-delay replanning tests;
7. run shadow planning with planners;
8. record every override reason;
9. define runtime/quality SLA on target hardware;
10. release only after constraint fidelity and data quality are signed off.

See also `OBJECTIVE_POLICY_V22.md`, `DATA_REQUIREMENTS_FA.md`, `VALIDATION.md`, and `DEPLOYMENT_CHECKLIST.md`.