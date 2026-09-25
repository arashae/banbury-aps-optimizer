# Banbury APS Optimizer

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

## Reviewed next-model contract

The 2026-09-25 meeting feedback is captured in:

- `docs/MODEL_FOUNDATION_DRAFT_FA.md` — reviewed Sets / Parameters / Variables;
- `docs/MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` — first complete constraint pass;
- `docs/MODEL_FOUNDATION_DECISION_SHEET_FA.md` — decision matrix;
- `docs/MEETING_FOLLOWUP_2026_09_25_FA.md` — feedback traceability;
- `docs/MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md` — review decisions, implementation boundary and test evidence;
- `docs/RECOVERY_OBJECTIVE_V4_FA.md` — authoritative late-recovery semantics after code review.

The reviewed foundation does **not** use compound alone as complete identity. It defines route-operation `r=(product,stage)` and the target joint quantity decision:

```text
Q[r,k,m]
```

The review also separates the customer-service horizon from the scheduling/look-ahead horizon, makes route predecessor arcs explicit, defines transition-dependent setup semantics, and adds a late-recovery service criterion.

### Experimental contract/audit helpers

`banbury_aps/model_vnext.py` implements validated helpers for:

- service vs planning horizons and explicit recovery checkpoints;
- route-operation graph / predecessor arcs;
- unambiguous adjacent conversion coefficients;
- transition-specific setup lookup with legacy fallback;
- stage-specific heavy-Master1 weighing release;
- shift-overlap reporting;
- pair-specific Big-M construction;
- checkpoint shortage / recovery reporting helpers.

`banbury_aps/objective_policy_v4.py` implements the reviewed candidate/audit ordering:

```text
service-horizon shortage
-> shortage fairness
-> exact post-service shortage area (batch-seconds)
-> production utility
-> tardiness
-> remaining operational/stability criteria
```

The v4 recovery metric integrates the shortage curve continuously from `H_service` to `H_plan` using exact Final ready events (`end + age`). Recovery checkpoints remain reporting/possible MILP-linearization devices, but audit ranking does not lose timing information between checkpoints.

`hierarchical_v3` semantics remain unchanged for reproducibility. The v4 module is **not yet wired as the default exact/search solver** and the runtime still uses fixed generated `q_j` rather than the target joint `Q[r,k,m]`. Do not claim the joint formulation or exact v4 as production-implemented until solver/validator migration is complete.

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

The order above is the current software contract, **not yet a final plant-approved policy**.

## Solver portfolio

### Exact hierarchical — MILP v5

`engine: milp` with a current hierarchical objective runs staged HiGHS MILPs.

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

The following remain active runtime/backlog items:

- joint lot sizing + scheduling is not the current default runtime formulation;
- shared inventory allocation is deterministic preprocessing, not joint optimization;
- `hierarchical_v4` is currently a reviewed audit/candidate contract, not a wired exact solver;
- complete running-WIP state (`qty_done`, `qty_remaining`, remaining time) is not modeled;
- weighing/pallet/QC/operator/raw-material resources are not explicit capacity constraints;
- continuous capacity with priced extension tiers still preserves nominal shift boundaries;
- Heavy/Master-2 machine scope/semi-heavy semantics are not yet plant-confirmed;
- several plant parameters/rules remain provisional;
- hard due is exact-only operationally;
- current GitHub Actions infrastructure may fail before executing pytest; only runs with actual steps are test evidence;
- current-v5 factory runtime/SLA has not been established on real historical data.

## Service accounting

Current v3 customer service is final-equivalent:

```text
available_p = allocated_usable_final_equivalent_p
            + scheduled_final_equivalent_p
shortage_p  = max(0, demand_p - available_p)
```

The reviewed code also contains checkpoint-aware Final accounting via `scheduled_final_equivalents_by_checkpoint(...)`, which uses `ready_after_age_sec` (or `end + age`) to avoid crediting post-deadline Final as on-time service in the vNext/v4 contract. Duplicate schedule rows cannot create extra checkpoint service credit.

Shared positive Final inventory and non-unit Final-stage coefficients are supported by the current exact v5, heuristic service logic and independent audit. This does **not** mean shared inventory allocation itself is globally optimized.

## Replanning

Replanning uses the same current planning pipeline with updated:

- remaining demand/inventory;
- material release/block state;
- downtime/calendar;
- baseline schedule;
- freeze horizon/fixed jobs.

The reviewed next-model contract adds stage-specific preparation semantics: a 2-hour weighing lead is applied only to heavy Master1 work when weighing remains incomplete. Running/partial WIP still requires the richer state model described in the review document.

## Hard due dates

`hard_due_dates:true` is a feasibility constraint.

- exact v5 enforces it;
- explicit heuristic/hybrid/local paths fail fast;
- `engine:auto` forces exact for hard-due scenarios.

## Validation

A current solver result is release-eligible only when:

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

- `docs/MODEL_FOUNDATION_DRAFT_FA.md` — reviewed next-model foundation;
- `docs/MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` — reviewed constraint pass;
- `docs/RECOVERY_OBJECTIVE_V4_FA.md` — exact late-recovery semantics;
- `docs/MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md` — decisions and evidence boundary;
- `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` — comprehensive issue backlog;
- `docs/CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md` — current v2.5 lot/window semantics;
- `docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` — current validation protocol;
- `docs/OPERATIONS.md` — current operational runbook;
- `docs/SOURCE_TRACEABILITY.md` — source/rule traceability;
- `docs/MODEL.md` / `docs/MODEL_FA.md` — implemented current model documentation;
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

GitHub Actions runs that end before any steps execute are not evidence of either a pytest pass or a code-test failure.

## License

See `LICENSE.md`.
