# Banbury APS Optimizer

> **Data Privacy Notice:** All compound codes, processing times, plant rules, and scenarios in this public repository are **anonymized and synthetic** for demonstration and benchmarking. No proprietary factory records or real production orders are included.


Parameter-driven Advanced Planning & Scheduling for Banbury compound mixing on mixers A/B/C.

> **Current development line — v2.5.0-dev.** Operational planning uses `hierarchical_v3`. Small/medium hierarchical cases can use staged exact HiGHS MILP v5; larger ordinary soft-due cases use the hierarchical heuristic/hybrid search portfolio. MILP v4 remains frozen for `legacy_weighted` reproducibility.

## Current implemented scope

- three heterogeneous mixers A/B/C;
- multi-stage product routes and route coefficients;
- per-compound/per-machine processing times;
- machine eligibility and emergency overrides;
- continuous-time start/end decisions;
- downtime subtraction and availability windows;
- optional 420/440/460/480 extension tiers;
- route precedence, aging and special spacing;
- sequence-dependent setup/cleaning;
- usable inventory netting;
- deterministic shared-inventory allocation;
- final-equivalent service accounting, including shared positive Final stock and non-unit Final-stage coefficients;
- daily/end-of-day demand, due dates and tardiness;
- direct requirements and line rework;
- baseline/freeze/fixed-job replanning;
- route-safe optional surplus production;
- bounded adaptive min/max lot partitioning;
- exact staged lexicographic MILP v5;
- policy-native heuristic/hybrid/local/pair/LNS acceptance;
- independent post-solve validation;
- benchmark/runtime/CPU/RAM tooling.

## v2.5 continuous windows and lot sizing

Two recent changes are important:

1. touching availability windows may be merged into one continuous capacity block when `continuous_capacity_windows:true` and priced shift extension is off;
2. `lot_sizing_policy` supports minimum and maximum batches per generated job and solves the bounded integer partition exactly before scheduling.

Current lot sizing is **not yet a joint variable-lot-size scheduling MILP**. The current generator chooses the partition first and the scheduler assigns/times those jobs afterward.

## Model redesign now under review

The proposed next formulation for the meeting is documented in:

`docs/MODEL_FOUNDATION_DRAFT_FA.md`

The proposal does **not** use compound alone as the complete identity. It defines a route-operation `r=(product,stage)` and proposes the primary quantity variable:

```text
Q[r,k,m]
```

= batches of operation `r` in candidate priority-slot `k` on mixer `m`.

Binary activation/assignment, start/end, window and sequence variables remain necessary for setup, timing and logical constraints. This is a draft decision document; the runtime model has not yet been replaced by this formulation.

The complete issue backlog is in:

`docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`

## Operational objective — hierarchical_v3

Successful candidates are compared lexicographically:

1. total customer-facing service shortage;
2. maximum normalized product shortage;
3. negative production utility;
4. total tardiness;
5. shift-extension cost;
6. emergency batches;
7. C-contamination batches;
8. weighing-relief violations;
9. heavy-heavy adjacency;
10. baseline machine changes;
11. baseline start deviation;
12. sequence setup/cleaning;
13. makespan.

The order above is the current software contract, **not yet a final plant-approved policy**. In particular the placement/calibration of surplus utility and fairness is still a decision item.

## Solver portfolio

### Exact hierarchical — MILP v5

`engine: milp` with a hierarchical objective runs staged HiGHS MILPs.

Statuses:

- `OPTIMAL_LEXICOGRAPHIC` — every stage closes under the exact criterion;
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` — approximate closure was explicitly allowed;
- `LEXICOGRAPHIC_LIMIT_REACHED` — a valid incumbent/partial proof exists but the full hierarchy was not closed.

### Hierarchical heuristic/hybrid

Large soft-due cases use policy-native candidate comparison and improvement search.

From v2.5, explicit `engine: heuristic` in hierarchical mode also evaluates constructive restarts one-by-one with the full v3 key; the legacy weighted scalar no longer selects the final restart winner for hierarchical use.

The hybrid `solver_time_limit_sec` is currently a **phase-admission budget**, not a hard preemptive deadline inside an admitted neighborhood.

### Legacy v4

`legacy_weighted` exists for historical reproducibility. `OPTIMAL` from v4 proves only that legacy scalar formulation.

## Important current limitations

The following are not hidden; they are active backlog items:

- joint lot sizing + scheduling is not implemented yet;
- shared inventory allocation is deterministic preprocessing, not joint optimization;
- demand is mainly end-of-day, not native intra-day cumulative checkpoints;
- complete running-WIP state (`qty_done`, `qty_remaining`, remaining time) is not modeled;
- weighing/pallet/QC/operator/raw-material resources are not explicit capacity constraints;
- continuous capacity with priced extension tiers still preserves nominal shift boundaries;
- Heavy/Master-2 machine scope/semi-heavy semantics are not yet plant-confirmed;
- several plant parameters/rules remain provisional;
- hard due is exact-only operationally;
- current GitHub Actions infrastructure fails before executing pytest;
- current-v5 factory runtime/SLA has not been established on real historical data.

## Service accounting

Customer service is final-equivalent:

```text
available_p = allocated_usable_final_equivalent_p
            + scheduled_final_equivalent_p
shortage_p  = max(0, demand_p - available_p)
```

Shared positive Final inventory and non-unit Final-stage coefficients are supported natively by exact v5, heuristic service-priority logic and the independent policy audit.

This does **not** mean shared inventory allocation itself is globally optimized.

## Replanning

Replanning uses the same planning pipeline with updated:

- remaining demand/inventory;
- material release/block state;
- downtime/calendar;
- baseline schedule;
- freeze horizon/fixed jobs.

Running/partial WIP still requires a richer state model in the next redesign.

## Hard due dates

`hard_due_dates:true` is a feasibility constraint.

- exact v5 enforces it;
- explicit heuristic/hybrid/local paths fail fast;
- `engine:auto` forces exact for hard-due scenarios.

## Validation

A solver result is release-eligible only when:

```text
result.success == true
AND
validation.valid == true
```

The validator independently checks identity/coverage, eligibility, duration, calendar/downtime, sequence setup, release, precedence/aging, lot limits and frozen commitments.

## Quick start

```bash
python -m venv .venv
# activate the environment
pip install -r requirements.txt
python optimizer.py --plant plant.yaml --scenario scenario_template.yaml --out outputs/current
```

## Key documentation

- `docs/MODEL_FOUNDATION_DRAFT_FA.md` — proposed Sets / Indices / Parameters / Decision Variables for the next joint model;
- `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` — comprehensive issue backlog;
- `docs/CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md` — current v2.5 lot/window semantics;
- `docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` — current validation protocol;
- `docs/OPERATIONS.md` — current operational runbook;
- `docs/SOURCE_TRACEABILITY.md` — source/rule traceability;
- `docs/MODEL.md` / `docs/MODEL_FA.md` — implemented model documentation;
- `docs/RUNTIME_CAPACITY_BENCHMARK_FA.md` — runtime/capacity benchmark protocol.

## Evidence boundary

Synthetic/frozen benchmark results are development evidence only. Production-readiness still requires:

- a trusted full regression run on the referenced commit;
- authoritative plant inputs;
- resolution of P0 policy/data ambiguity;
- current runtime/CPU/RAM benchmarks;
- 4–8 weeks real historical replay;
- real WIP/disruption replanning tests;
- planner/process sign-off.

GitHub Actions runs that end with `steps=[]` and `runner_id=0` did not execute pytest and are not evidence of either a pass or a code-test failure.

## License

See `LICENSE.md`.
