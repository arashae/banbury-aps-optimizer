# Optimizer v2 — industrial replanning, objective policy and fast post-optimization

## Why v2 exists

v1 proved that Banbury routes, aging, machine eligibility, priority-size limits, cleaning/setup and inventory netting can be represented in Python. v2 focuses on the operational problem: **produce a valid plan quickly, replan when reality changes, and make the objective semantics explicit enough that the solver cannot improve a low-priority KPI by sacrificing demand service.**

## Current architecture

The repository now has four distinct layers:

1. **Plant/process truth** — routes, processing times, machine eligibility, aging, batch limits and cleaning rules.
2. **Operational scenario policy** — daily demand, shared-stock allocation order, shift/downtime calendar, optional 420/440/460/480 capacity extension, baseline/freeze state and material releases.
3. **Solver engines** — exact HiGHS MILP v4 and large-instance gap-insertion + local-search/pair-swap paths.
4. **Independent validation and policy audit** — hard-constraint validation plus demand/fairness/overtime/stability KPIs.

## Replanning semantics

`baseline_schedule` and `freeze_until_sec` convert already-committed work into hard fixed jobs. Downtime is subtracted from effective calendars before placement. The large-instance heuristic can insert work before, between and after existing/frozen jobs instead of appending everything to the tail.

This means a breakdown or material delay does not require a separate mathematical problem definition; it changes the scenario state/calendar and the same planning pipeline is rerun while frozen work stays fixed.

## Shared intermediate inventory

Usable shared inventory such as `BHLVX` must not depend on YAML/Python iteration order. Operational preprocessing now orders competing product routes by:

1. larger `product_priority`;
2. earlier due date;
3. original input order as the last tie-break.

This is a deterministic planning policy and is separately regression-tested.

## Objective policy v2.2

The supplied project discussion identified a real risk in simple weighted rewards: surplus or another attractive term must not compensate a shortage on another compound. The old scalar objective also penalized every missing upstream lot, which can double-count one downstream shortage across several route stages.

Operational `objective_mode: hierarchical_v2` therefore uses a strict lexicographic key:

1. hard feasibility;
2. total demand-facing shortage batches — routed products are counted only at their Final stage;
3. maximum normalized product shortage `missing_i / demand_i` — shortage balance;
4. total tardiness;
5. shift-extension tier cost;
6. emergency-machine usage;
7. heavy/semi-heavy adjacency;
8. baseline machine changes;
9. baseline start-time deviation;
10. setup/cleaning time;
11. makespan.

Later terms can never compensate a worse earlier term. Full rationale and source mapping: [`OBJECTIVE_POLICY_V22.md`](OBJECTIVE_POLICY_V22.md).

## Daily demand vs per-shift demand

Current scope remains daily/end-of-day demand. The 420/440/460/480 choices are capacity choices only. A future per-shift demand model will require explicit product quantities/due checkpoints at shift boundaries; it is not implied by overtime/shift extension.

## Shift-extension policy

The supplied plant note lists:

- 420 min regular;
- 440 min overlap;
- 460 min cooperation;
- 480 min overlap + cooperation.

`shift_extension_policy` can expand each nominal 420-minute window to the largest allowed tier, capped at the next shift start/horizon. The policy audit charges the smallest tier actually reached by work. Numerical tier costs are not supplied by the plant, so the feature is disabled by default and template values are explicitly placeholders.

## Coverage / surplus production

The project discussion also considers giving a small benefit to production above demand, especially up to roughly two coverage periods. v2.2 deliberately does **not** fake this by adding extra Final jobs.

A physically correct surplus decision must generate all required upstream stages, aging, inventory flows and material usage. Until that route-aware layer exists, `coverage_policy.enabled: true` fails fast.

The intended future hierarchy is: first satisfy demand and balance shortages; then, only as a lower-level objective, use genuinely spare capacity to improve coverage up to a calibrated target.

## Exact MILP v4

MILP v4 keeps the structural improvements introduced during v2 development:

- only feasible machine/shift alternatives are created;
- start/end bounds are tightened by release/calendar windows;
- safe earliest/latest bounds are propagated through the technology DAG;
- sequence arcs contradicting precedence/fixed order/time windows are removed;
- Big-M values are smaller and job-specific where possible.

The frozen small benchmark previously produced `OPTIMAL` objective **108,603**, gap **0.0**, with roughly **369 variables / 235 binaries / 777 constraints** under the legacy scalar objective.

### Important exact-objective limitation

MILP v4 still optimizes that legacy weighted scalar objective. Therefore `OPTIMAL` means optimal for the legacy formulation, not for `hierarchical_v2`.

Operational `engine: auto` does not silently route `hierarchical_v2` to MILP v4 unless `allow_legacy_exact_for_hierarchical: true` is explicitly enabled. The correct exact follow-up is MILP v5 with staged lexicographic solves.

## Large-instance path

For the frozen stress benchmark, the large-instance pipeline is:

1. precedence-aware gap-insertion construction;
2. insertion/relocation local search;
3. same-machine pair-swap neighborhood;
4. independent validation.

On the frozen 52-job / 1,739-batch legacy stress case, development work reduced the legacy score from **316,486 → 215,981**, removed heavy A adjacencies **2 → 0**, reduced setup **6,420 → 6,240 s**, and retained zero unscheduled/tardiness with zero validation errors. These numbers remain regression evidence for the frozen legacy objective and are not production savings.

Under `hierarchical_v2`, multiple constructive candidates are generated with different deterministic seeds. The candidate with the best strict policy key is selected; local-search or pair-swap results are accepted only if they do not worsen that key.

## Synthetic backtesting

The branch contains a deterministic 42-day suite (seed `1405`) covering:

- normal load;
- peak demand;
- downtime;
- tight due dates;
- shared intermediate inventory;
- material-release delays.

The archived `legacy_compat` results remain explicitly labeled as old-runner regression evidence. Current-v2 acceptance requires full validation, frozen-job preservation during replan, no downtime overlap and no silent relaxation of mandatory/fixed work.

## Regression gate

The branch now contains **27 tests** across:

- core optimizer/replanning/preflight;
- shared-inventory policy;
- pair-swap quality;
- precedence time-bound propagation;
- synthetic generation/solve cases;
- objective hierarchy / service-shortage accounting / shift-tier policy.

GitHub Actions on the private repository has intermittently failed before any hosted step is allocated (`steps=null`). A CI failure with no steps is therefore not treated as evidence of a Python test failure; merge still waits for a trusted full run.

## Next technical work

1. implement staged exact MILP v5 for the same hierarchical objective used operationally;
2. build route-aware optional coverage lots after service shortage reaches its approved threshold;
3. calibrate 440/460/480 tier costs from operations;
4. decide whether shortage balance should remain `max shortage ratio` or use downstream-starvation/service-class weights;
5. replay 4–8 weeks of real demand/inventory/WIP/downtime/planner overrides;
6. only after objective/state semantics stabilize, build the proposed event-driven simulator and compare greedy/look-ahead/beam/MCTS/RL policies against the existing solver oracle.

## Production-readiness gate

Do not call v2 production-ready until `DATA_ISSUES.md` P0 items are resolved, P0 feeds in `DATA_REQUIREMENTS_FA.md` exist, real historical days are replayed, objective/tier coefficients are calibrated, breakdown/replanning is tested with real WIP, and planner acceptance criteria are defined on target hardware.
