# Banbury APS Optimizer

Parameter-driven Advanced Planning & Scheduling for Banbury compound mixing on mixers A/B/C.

> **Current stable development line — v2.5.0-dev / hierarchical_v3.** Small/medium hierarchical cases can use staged exact HiGHS MILP v5; larger ordinary soft-due cases use the hierarchical heuristic/hybrid portfolio. MILP v4 remains frozen for `legacy_weighted` reproducibility. A separate reviewed **hierarchical_v4 experimental runtime** now exists for the 2026-09-25 service/recovery feedback; it has native constructive + relocation search but does not claim exact MILP optimality.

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
- exact staged lexicographic MILP v5 for hierarchical_v3;
- policy-native heuristic/hybrid/local/pair/LNS acceptance for hierarchical_v3;
- reviewed hierarchical_v4 constructive + relocation/cross-machine search;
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
- `docs/RECOVERY_OBJECTIVE_V4_FA.md` — authoritative late-recovery semantics after code review;
- `docs/V4_RUNTIME_FA.md` — executable v4 runtime, inputs, setup/weighing semantics and exact-solver boundary;
- `docs/MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md` — checkpoint-MILP design/proof boundary.

The reviewed foundation does **not** use compound alone as complete identity. It defines route-operation `r=(product,stage)` and the target joint quantity decision:

```text
Q[r,k,m]
```

The review also separates the customer-service horizon from the scheduling/look-ahead horizon, makes route predecessor arcs explicit, defines transition-dependent setup semantics, and adds a late-recovery service criterion.

### vNext contract helpers

`banbury_aps/model_vnext.py` implements validated helpers for:

- service vs planning horizons and explicit recovery checkpoints;
- route-operation graph / predecessor arcs;
- unambiguous adjacent conversion coefficients;
- transition-specific setup lookup with legacy fallback parity;
- stage-specific heavy-Master1 weighing release;
- shift-overlap reporting;
- pair-specific Big-M construction;
- checkpoint shortage / recovery reporting helpers.

The route-graph helper deliberately fails fast on empty routes, repeated compounds under the current compound-keyed coefficient schema, nonpositive conversion coefficients and coefficient keys outside the route. Repeated-compound routes require a future stage-indexed coefficient source instead of an ambiguous silent interpretation.

`banbury_aps/objective_policy_v4.py` implements the reviewed candidate/audit ordering:

```text
service-horizon shortage
-> shortage fairness
-> exact post-service shortage area (batch-seconds)
-> production utility usable by H_plan
-> tardiness
-> remaining operational/stability criteria
```

The v4 recovery metric integrates the shortage curve continuously from `H_service` to `H_plan` using exact Final ready events (`end + age`). Recovery checkpoints remain reporting/MILP-linearization devices, but heuristic ranking does not lose timing information between checkpoints. The audit additionally reports right-endpoint and left-endpoint checkpoint area bounds around the continuous value.

## Experimental executable hierarchical_v4 runtime

The reviewed v4 semantics are executable through:

```python
from banbury_aps import solve_v4_heuristic
result = solve_v4_heuristic(plant, scenario)
```

or:

```bash
python optimizer_v4.py \
  --plant plant.yaml \
  --scenario examples/scenario_v4_recovery.yaml \
  --out outputs/v4
```

The v4 runtime currently provides:

- `H_service` separate from `H_plan`; runtime capacity uses `H_plan` while absent default due dates remain at `H_service`;
- checkpoint-aware on-time Final accounting using `ready_after_age_sec` / `end + age`;
- exact continuous post-EOD shortage-area ranking in final-equivalent batch-seconds;
- planning-horizon production utility only for Final actually usable by `H_plan`;
- Heavy Master1 weighing-pending release logic with optional remaining weighing time;
- optional `rules.setup_sec_by_transition[m][previous][next]` matrix;
- **native pairwise setup inside v4 gap insertion**, plus independent setup post-validation;
- native v4 relocation and cross-machine local improvement ranked by the full v4 key;
- multi-candidate v4 portfolio with a shared phase-admission wall budget;
- user-facing shift labels/modes kept separate from effective capacity windows;
- standalone `optimizer_v4.py` and runnable `examples/scenario_v4_recovery.yaml`.

Engine semantics for this experimental path:

- `engine: heuristic` — constructive v4 portfolio only;
- `engine: hybrid` or `engine: local` — constructive portfolio + native v4 relocation/cross-machine improvement;
- `engine: auto` — uses the local phase when `local_search_enabled:true` (default);
- `engine: matheuristic` — fail-fast until a v4-native MILP repair backend exists;
- `engine: milp` — fail-fast until the matching checkpoint/exact v4 formulation exists.

Important boundaries:

- `hierarchical_v3` remains unchanged for reproducibility;
- exact MILP v5 is **not** used for v4, because its service balance does not implement the reviewed service-checkpoint/recovery semantics;
- exact entry points fail fast on v4 rather than returning a mislabeled v5 proof;
- `exact_optimality_claimed=false` for the current v4 runtime;
- the runtime still uses generated fixed lots/jobs, not the target joint `Q[r,k,m]` formulation;
- shared inventory allocation remains preprocessing rather than a joint decision;
- native v4 pair-swap/LNS and matheuristic repair are not implemented yet.

## Exact-v6 checkpoint groundwork

`banbury_aps/checkpoint_milp.py` is executable formulation infrastructure for the first exact-v6 phase. It adds reusable MILP variables/constraints for:

- `complete_by[i,h]` binary Final usability at EOD/recovery checkpoints;
- exact boundary classification using `end + age`;
- checkpoint shortage by product;
- EOD total service shortage, including direct and line-rework missing quantities;
- EOD max-shortage fairness;
- monotone checkpoint shortages;
- right-endpoint recovery objective and left-endpoint conservative recovery bound.

This is **not yet the full v6 scheduling solver**. A future scheduling MILP can be exact for the checkpoint formulation after this block is wired into assignment/sequencing, while the event-time continuous v4 recovery audit remains the independent semantic reference. A checkpoint proof must not be relabeled as an exact proof of the continuous recovery integral unless equivalence is established.

The complete issue backlog is in `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`.

## Operational objective — hierarchical_v3

Successful v3 candidates are compared lexicographically:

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

The order above is the current v3 software contract, **not yet a final plant-approved policy**.

## Solver portfolio

### Exact hierarchical — MILP v5 / v3 semantics

`engine: milp` with a v3 hierarchical objective runs staged HiGHS MILPs.

Statuses:

- `OPTIMAL_LEXICOGRAPHIC` — every stage closes under the exact criterion;
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` — approximate closure was explicitly allowed;
- `LEXICOGRAPHIC_LIMIT_REACHED` — a valid incumbent/partial proof exists but the full hierarchy was not closed.

### Hierarchical v3 heuristic/hybrid

Large soft-due v3 cases use policy-native candidate comparison and improvement search. Explicit `engine: heuristic` in hierarchical_v3 mode evaluates constructive restarts with the full v3 key.

The hybrid `solver_time_limit_sec` is currently a **phase-admission budget**, not a hard preemptive deadline inside an admitted neighborhood.

### Hierarchical v4 heuristic/hybrid

Use `solve_v4_heuristic` or `optimizer_v4.py`. The constructor natively uses transition-specific setup; optional native relocation/cross-machine search rebuilds every candidate under v4 feasibility and accepts moves only by the full v4 key. Exact MILP optimality is not claimed.

### Legacy weighted

`legacy_weighted` exists for historical reproducibility. `OPTIMAL` from the legacy MILP proves only that legacy scalar formulation.

## Important current limitations

The following remain active runtime/backlog items:

- joint lot sizing + scheduling is not the current runtime formulation;
- shared inventory allocation is deterministic preprocessing, not joint optimization;
- exact full-scheduling `hierarchical_v4` / checkpoint MILP is not implemented;
- native v4 pair-swap/LNS and MILP-repair neighborhoods are not implemented;
- complete running-WIP state (`qty_done`, `qty_remaining`, remaining time) is not modeled;
- weighing/pallet/QC/operator/raw-material resources are not explicit capacity constraints; current v4 weighing is a release-time abstraction;
- continuous capacity with priced extension tiers still preserves nominal shift boundaries;
- Heavy/Master-2 machine scope/semi-heavy semantics are not yet plant-confirmed;
- several plant parameters/rules remain provisional;
- hard due is exact-only for v3; v4 hard-due currently fails fast because no matching exact backend exists;
- current GitHub Actions infrastructure fails before allocating a runner (`runner_id=0`, `steps=[]`); only runs with actual steps are test evidence;
- current factory runtime/SLA has not been established on real historical data.

## Service accounting

Current v3 customer service is final-equivalent:

```text
available_p = allocated_usable_final_equivalent_p
            + scheduled_final_equivalent_p
shortage_p  = max(0, demand_p - available_p)
```

The reviewed v4 path uses checkpoint-aware Final accounting via `scheduled_final_equivalents_by_checkpoint(...)`, which uses `ready_after_age_sec` (or `end + age`) to avoid crediting post-deadline Final as on-time service. Duplicate schedule rows cannot create extra checkpoint service credit.

Shared positive Final inventory and non-unit Final-stage coefficients are supported by current accounting. This does **not** mean shared inventory allocation itself is globally optimized.

## Replanning

Current replanning supports updated demand/inventory, release/block state, downtime/calendar, baseline schedule and freeze/fixed jobs.

The v4 path additionally supports:

```yaml
replan_time_sec: 36000
weighing_pending_compounds: [CHSUX]
weighing_remaining_sec_by_compound:
  CHSUX: 2700
```

The release delay applies only when the compound is both a heavy compound and `Master 1`. Master2 does not receive the same lead again.

Running/partial WIP still requires the richer state model described in the review documents.

## Validation

A solver result is release-eligible only when:

```text
result.success == true
AND
validation.valid == true
```

Current validation checks identity/coverage, eligibility, duration, calendar/downtime, sequence setup, release, precedence/aging, lot limits and frozen commitments. The v4 runtime additionally performs an independent transition-matrix setup check after construction/search.

## Quick start — stable v3

```bash
python -m venv .venv
# activate the environment
pip install -r requirements.txt
python optimizer.py --plant plant.yaml --scenario scenario_template.yaml --out outputs/current
```

## Quick start — reviewed v4

```bash
python optimizer_v4.py \
  --plant plant.yaml \
  --scenario examples/scenario_v4_recovery.yaml \
  --out outputs/v4
```

## Key documentation

- `docs/V4_RUNTIME_FA.md` — executable reviewed v4 runtime and implementation boundary;
- `docs/MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md` — exact checkpoint formulation design and proof boundary;
- `docs/MODEL_FOUNDATION_DRAFT_FA.md` — reviewed next-model foundation;
- `docs/MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` — reviewed constraint pass;
- `docs/RECOVERY_OBJECTIVE_V4_FA.md` — exact late-recovery semantics;
- `docs/MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md` — decisions and evidence boundary;
- `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` — comprehensive issue backlog;
- `docs/CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md` — current v2.5 lot/window semantics;
- `docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` — current validation protocol;
- `docs/OPERATIONS.md` — current operational runbook;
- `docs/SOURCE_TRACEABILITY.md` — source/rule traceability;
- `docs/MODEL.md` / `docs/MODEL_FA.md` — implemented stable v3 model documentation;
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

Earlier isolated vNext contract tests passed before the later test expansion. The current branch has many additional tests, but hosted GitHub Actions currently creates a job with `runner_id=0` and no executed steps. Therefore no current full-suite pass is claimed, and those infrastructure failures are not treated as code-test failures.

## License

See `LICENSE.md`.
