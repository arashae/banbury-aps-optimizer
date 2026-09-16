# Banbury APS Mathematical & Algorithmic Model

This document is the technical specification of the optimization model implemented in `banbury_aps/core.py`, `banbury_aps/milp.py`, `banbury_aps/heuristic.py`, and `banbury_aps/validation.py`, with `optimizer.py` as the CLI/facade. It is intended to be sufficiently precise for model review, validation, extension, and audit.

> **Implementation note.** Small instances are solved as a mixed-integer linear program (MILP) through `scipy.optimize.milp`, which uses HiGHS. Large instances can be routed to a separate multi-start constructive scheduler. A `HEURISTIC_FEASIBLE` solution is validated for the implemented constraints but is **not** a proof of global optimality.

## 1. Planning problem

The scheduler converts final-product demand and direct compound requirements into executable Banbury priorities on mixers A/B/C. It must jointly decide:

- which requested lots are produced inside the horizon when unmet demand is allowed;
- which eligible mixer executes each priority;
- which availability window/shift contains each priority;
- the start/end time and machine sequence;
- whether route-stage material is sufficiently aged before downstream use;
- where setup/cleaning and special separation rules consume capacity;
- how to minimize service loss and lateness while keeping the schedule compact and operationally preferable.

The model is **event-based** rather than minute-by-minute time indexed. This avoids creating one binary variable for every job-machine-time combination and is the main reason the exact formulation remains practical on small/medium cases.

---

## 2. Sets and indices

| Symbol | Meaning |
|---|---|
| J | Generated production priorities/jobs |
| M | Banbury mixers, currently {A,B,C} |
| E_j subset M | Eligible machines for job j |
| W_m | Availability windows for machine m |
| P subset JxJ | Technology/lot precedence arcs |
| J_m | Jobs that can be assigned to machine m |

A job is generated after demand netting and lot splitting. Therefore a model job is an operational **priority**, not necessarily an entire daily requirement.

---

## 3. Main parameters

For each job j:

- q_j: number of batches in the priority.
- r_j: release time (seconds from planning origin).
- d_j: due time when applicable.
- a_j: aging time after job completion before its output is usable downstream.
- P_jm: occupied processing duration on machine m, including embedded mandatory cleaning where applicable.
- mandatory_j: whether the job must be scheduled.

For machine sequencing:

- delta_ijm: transition/setup duration when job i is immediately followed by job j on machine m.
- [L_mw,U_mw]: start/end of machine availability window w.

For precedence arc (i,j) in P:

- l_ij: required lag. Normally this is aging after i; for the special Final-priority rule it can be the configured 120-minute separation.

### 3.1 Processing duration

The implemented duration is

`P_jm = q_j * t_cjm + (q_j - 1) * g_cj + e_jm`

where:

- t_cjm is per-batch mix time of compound c_j on machine m;
- g_cj is inter-batch gap (currently zero unless configured);
- e_jm is mandatory cleaning embedded into the occupied job duration.

Examples of embedded cleaning in v1 include the configured B-line pre-clean for `CCQRW`/`CKUW` and the configured C-line cleanup attached to `AHSUW`/`AHTUW`.

### 3.2 Transition setup

The transition function contains a general between-priority gap plus sequence-dependent rules. In v1, a notable rule is B-line `Final/Rework -> Master`, which reserves two `ZFLAP` cleaning batches in addition to the general priority gap.

---

## 4. Demand expansion and inventory netting

For a product route c_1,...,c_K, gross final demand is propagated backward through route-stage coefficients. At each stage:

1. compute gross required batches;
2. subtract **usable** inventory of that compound;
3. propagate only the remaining requirement upstream;
4. split the remaining quantity into priorities according to the applicable lot limit.

This is deliberately conservative: inventory is counted only when it is accepted, aged, released, and operationally usable. Quarantined/isolated/expired material should not be entered in `usable_inventory`.

Special route coefficients such as the current BHLVX ratios are represented by `route_stage_coefficients` and remain explicit configuration assumptions.

---

## 5. Exact MILP decision variables

| Variable | Domain | Meaning |
|---|---|---|
| p_j | binary | 1 if job j is produced |
| u_j | binary | 1 if job j is missed (when allowed) |
| x_jm | binary | job j assigned to machine m |
| z_jmw | binary | job j placed inside availability window w on m |
| S_j | continuous | start time |
| E_j | continuous | end time |
| T_j | continuous | tardiness |
| y_ijm | binary | i is immediate predecessor of j on m |
| src_jm | binary | j is first scheduled job on m |
| snk_jm | binary | j is last scheduled job on m |
| v_m | binary | machine m is used |
| C_max | continuous | schedule makespan |

The implementation uses sparse matrices to keep the HiGHS model compact.

---

## 6. Exact MILP constraints

### 6.1 Presence / unmet demand

For optional jobs:

`p_j + u_j = 1`

For mandatory jobs, p_j=1 and missing is disabled.

### 6.2 Assignment

`sum_{m in E_j} x_jm = p_j`

No assignment variable is created for an ineligible machine.

### 6.3 Availability-window selection

For each eligible machine:

`sum_{w in W_m} z_jmw = x_jm`

If a window is selected, the complete priority must fit inside that window. A priority is never intentionally split across shifts in v1.

### 6.4 Start/end identity

`E_j = S_j + sum_{m in E_j} P_jm * x_jm`

If the job is absent, start/end are forced to zero.

### 6.5 Release time

For a present job:

`S_j >= r_j`

`release_by_compound_sec` is the current operational abstraction for material/weighing readiness.

### 6.6 Machine-path flow

For each scheduled job on machine m, exactly one predecessor (or the source) and exactly one successor (or the sink) are selected:

`src_jm + sum_{i != j} y_ijm = x_jm`

`snk_jm + sum_{k != j} y_jkm = x_jm`

and one source/one sink exists if the machine is used. Time precedence on every selected arc, together with positive processing/setup duration, eliminates cyclic machine sequences.

### 6.7 Sequence-dependent setup

For each candidate immediate-predecessor arc:

`S_j >= E_i + delta_ijm - M(1-y_ijm)`

This formulation captures setup without time indexing.

### 6.8 Technology precedence and aging

For every generated route arc (i,j) in P:

`p_j <= p_i`

`S_j >= E_i + l_ij - M(1-p_j)`

For ordinary route stages, l_ij=a_i. Thus downstream production cannot consume an upstream lot before its aging period has elapsed.

Adjacent lots across stages are linked using overlapping **final-equivalent quantity intervals**, not merely by lot number. This is important when stage coefficients differ from 1:1.

### 6.9 Special Final separation

For configured compounds (`GIKUW`, `GILUW`, `GJKVW` by default), successive generated priorities satisfy:

`S_(j+1) >= E_j + 7200`

The 7200-second value is configuration, not hard-coded policy.

### 6.10 Lot-size limits

Lot-size limits are enforced during job generation. Examples in the current configuration:

- normal Final: max 60 batches;
- `GIKUW/GILUW/GJKVW`: max 8;
- `BHLVX`: max 11;
- `CIKUX/DIKUX`: current provisional value 20;
- line rework: max 30.

A second cap is derived from the longest eligible availability window so a generated priority can physically fit in a shift.

### 6.11 Tardiness

For due-dated final-equivalent jobs:

`T_j >= E_j + a_j - d_j - M(1-p_j), T_j >= 0`

The due-date check therefore uses *ready-after-aging* time, not only mixer completion.

### 6.12 Makespan

`C_max >= E_j for all j`

### 6.13 Fixed/frozen jobs

A baseline priority can be fixed to presence, machine, and/or start time through `fixed_jobs`. This is the mechanism used for replanning/freeze-zone integration until a plant baseline feed is connected.

---

## 7. Objective function

The exact solver uses a weighted lexicographic-like objective:

`min W_u sum q_j u_j + W_t sum T_j + W_c C_max + W_s sum delta_ijm y_ijm + W_h H + W_e E`

where:

- unmet demand is intentionally dominant;
- tardiness is second-order operational loss;
- makespan encourages compact completion;
- setup cost discourages avoidable cleaning/gaps;
- H penalizes undesirable heavy-recipe adjacency on A;
- E penalizes emergency machine assignments.

The numerical weights in `plant.yaml` should be treated as **policy parameters** and calibrated with planners rather than interpreted as monetary costs unless the plant explicitly supplies cost conversions.

---

## 8. Machine eligibility logic

Eligibility is policy-driven and centralized in `eligible_machines(...)`. The current strict interpretation includes:

- A: no Final; Process Rework A-only; `BHLVX` A-only.
- B: Final/CQR/900/MSL/White plus specifically enabled Masters; optional permissive Master mode.
- C: configured normal set plus configured line-rework set.
- `BINVX -> C` only through emergency switch.
- line rework -> B only through emergency switch.
- explicit `eligibility_overrides` has highest priority.

This separation is deliberate: plant policy can be corrected without rewriting the mathematical solver.

---

## 9. Line rework

Requested line rework is generated as independent priorities. Where a parent/main compound mapping exists, v1 applies:

`rework_qty <= floor(rho * (usable_main_inventory + planned_main_production))`

with default rho=0.30. This percentage is currently an unresolved plant-data item because one supplied numerical example conflicts with the written 30% rule.

---

## 10. Hybrid large-instance scheduler

The hybrid engine is a separate fast scheduling path, not an LP/MILP relaxation. Each restart:

1. builds the precedence-ready set;
2. scores urgency/criticality and route position;
3. evaluates feasible append placements on eligible machines/windows;
4. includes releases, aging, setup, emergency penalties, due dates, and look-ahead;
5. commits a placement and updates readiness;
6. uses controlled randomized tie-breaking to explore different sequences;
7. retains the best candidate according to service/tardiness/makespan criteria.

The returned schedule is then passed through the same independent validator used for exact results.

### Solver-selection policy

`engine: auto` uses `exact_job_threshold` to choose the path. This threshold is operational tuning, not a theoretical boundary. It should be benchmarked on the deployment server.

---

## 11. Independent validation

`validate_result(...)` is intentionally outside the solve construction. It checks, among other items:

- machine eligibility;
- machine overlap;
- shift containment;
- release-time compliance;
- route precedence and aging;
- configured priority-size limits;
- special 120-minute spacing;
- fixed-job requirements where represented.

A schedule that fails validation should not be released to operations, regardless of solver status.

---

## 12. Feasibility versus optimality

The repository distinguishes these concepts explicitly:

- `OPTIMAL`: HiGHS proved global optimality for the exact MILP under the current model/data.
- `LIMIT_REACHED`: an incumbent may exist, but optimality was not proved within the limit.
- `INFEASIBLE`: the exact model proved no schedule exists under the supplied hard constraints.
- `HEURISTIC_FEASIBLE`: the hybrid engine produced a schedule that passes implemented validation; no global optimality claim is made.

Operationally, a fast validated schedule can be more useful than spending excessive time proving a tiny optimality gap. The acceptable trade-off must be agreed with the plant.

---

## 13. Current modeling boundaries

The following are not yet explicit resource constraints because authoritative operational data were not supplied:

- raw-material BOM and real-time raw-material inventory;
- weighing-room capacity / simultaneous weighing resources;
- pallet/aging-floor capacity and location;
- laboratory/quality-release capacity;
- stochastic or predictive machine breakdowns;
- operator/crew availability and skill restrictions;
- energy/peak-power constraints;
- exact two-hour freeze derived automatically from the live baseline schedule;
- sequence-dependent matrix beyond the currently documented rules;
- costs of scrap, lateness, changeover, overtime, and emergency routing in monetary units.

These are extension points, not hidden assumptions. See [`DATA_REQUIREMENTS_FA.md`](DATA_REQUIREMENTS_FA.md) for the data required to implement them safely.

---

## 14. Recommended model-validation protocol

Before production release:

1. freeze a versioned plant master dataset;
2. resolve every P0 ambiguity in `DATA_ISSUES.md`;
3. replay at least 4-8 weeks of historical days;
4. compare feasibility, service, tardiness, setups, overtime, and planner overrides;
5. inspect every validator warning/failure;
6. run shadow planning in parallel with human planners;
7. document override reasons;
8. calibrate objective weights and auto-engine threshold;
9. define an operational SLA (e.g. first feasible solution and final time limit);
10. release only after planners sign off on constraint fidelity.
