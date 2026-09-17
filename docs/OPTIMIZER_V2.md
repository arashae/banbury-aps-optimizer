# Optimizer v2.2 — industrial replanning, objective policy and fast post-optimization

## Why v2.2 exists

v1 proved that Banbury routes, aging, machine eligibility, priority-size limits, cleaning/setup and inventory netting can be represented in Python. v2/v2.2 focuses on the operational problem: **produce a valid plan quickly, replan when reality changes, and make objective semantics explicit enough that a low-priority KPI cannot improve by sacrificing demand service.**

## Current architecture

The repository has four distinct layers:

1. **Plant/process truth** — routes, processing times, machine eligibility, aging, batch limits and cleaning rules.
2. **Operational scenario policy** — daily demand, shared-stock allocation order, shift/downtime calendar, optional 420/440/460/480 capacity extension, baseline/freeze state and material releases.
3. **Solver engines** — exact HiGHS MILP v4 and large-instance gap-insertion + local-search/pair-swap paths.
4. **Independent validation and policy audit** — hard-constraint validation plus demand/fairness/overtime/stability KPIs.

## Replanning semantics

`baseline_schedule` and `freeze_until_sec` convert already-committed work into hard fixed jobs. Downtime is subtracted from effective calendars before placement. The large-instance heuristic can insert work before, between and after existing/frozen jobs instead of appending everything to the tail.

A breakdown or material delay therefore changes scenario state/calendar and the same planning pipeline is rerun while frozen work stays fixed.

## Shared intermediate inventory

Usable shared inventory such as `BHLVX` must not depend on YAML/Python iteration order. Operational preprocessing orders competing product routes by:

1. larger `product_priority`;
2. earlier due date;
3. original input order as the last tie-break.

This policy is deterministic and regression-tested.

## Objective policy v2.2

A simple weighted score has two important failure modes:

- surplus/setup/makespan improvements can theoretically compensate a shortage elsewhere;
- missing upstream lots can double-count one downstream service failure across multiple route stages.

Operational `objective_mode: hierarchical_v2` therefore uses the strict lexicographic key:

1. hard feasibility;
2. total demand-facing shortage batches — routed products count only their Final stage;
3. maximum normalized product shortage `missing_i / demand_i`;
4. total tardiness;
5. shift-extension tier cost;
6. emergency-machine usage;
7. heavy/semi-heavy adjacency;
8. baseline machine changes;
9. baseline start-time deviation;
10. setup/cleaning time;
11. makespan.

Later terms can never compensate a worse earlier term. Full rationale: `OBJECTIVE_POLICY_V22.md`.

## Hierarchical multi-start correction

The low-level heuristic historically selected the best schedule among several restarts using its legacy scalar score. If that batching were reused unchanged, a restart with better demand/fairness could be discarded before the hierarchical policy ever saw it.

v2.2 therefore evaluates **every constructive restart independently** at the operational policy layer:

1. run one constructive restart per seed;
2. annotate it with the hierarchical objective key;
3. compare all restart candidates lexicographically;
4. choose the best service/fairness candidate;
5. run local search and pair swap only if the strict key does not worsen.

This preserves the intended objective semantics throughout candidate selection instead of only auditing the final legacy-selected result.

## Daily demand vs per-shift demand

Current scope remains daily/end-of-day demand. The 420/440/460/480 choices are capacity choices only. A future per-shift demand model requires explicit product quantities/due checkpoints at shift boundaries; it is not implied by overtime/shift extension.

## Shift-extension policy

The supplied plant note lists:

- 420 min regular;
- 440 min overlap;
- 460 min cooperation;
- 480 min overlap + cooperation.

`shift_extension_policy` can expand each nominal 420-minute window to the largest allowed tier, capped at the next shift start/horizon. The policy audit charges the smallest tier actually reached by work. Numerical tier costs are not supplied by the plant, so the feature is disabled by default and template values are explicitly placeholders.

### Downtime-safe tier accounting

Downtime can split one nominal shift into several effective solver windows. v2.2 maps scheduled rows back to the **nominal shift by clock time** before overtime tier costing, rather than assuming solver-facing `shift_index` remains identical. This prevents a post-downtime segment from being charged against the wrong 420/440/460/480 tier.

## Coverage / surplus production

The project discussion considers giving a small benefit to production above demand, especially up to roughly two coverage periods. v2.2 deliberately does **not** fake this by adding extra Final jobs.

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

MILP v4 still optimizes the legacy weighted scalar objective. Therefore `OPTIMAL` means optimal for the legacy formulation, not for `hierarchical_v2`.

Operational `engine: auto` does not silently route `hierarchical_v2` to MILP v4 unless `allow_legacy_exact_for_hierarchical: true` is explicitly enabled. The correct exact follow-up is MILP v5 with staged lexicographic solves.

## Large-instance path

For the frozen stress benchmark, the large-instance pipeline is:

1. precedence-aware gap-insertion construction;
2. insertion/relocation local search;
3. same-machine pair-swap neighborhood;
4. independent validation.

On the frozen 52-job / 1,739-batch legacy stress case, development work reduced the legacy score from **316,486 → 215,981**, removed heavy A adjacencies **2 → 0**, reduced setup **6,420 → 6,240 s**, and retained zero unscheduled/tardiness with zero validation errors. These numbers remain regression evidence for the frozen legacy objective and are not production savings.

Under `hierarchical_v2`, every constructive restart is directly compared using the strict operational key. Local-search or pair-swap output is accepted only if it does not worsen that key.

## Synthetic backtesting

The repository contains a deterministic 42-day suite (seed `1405`) covering:

- normal load;
- peak demand;
- downtime;
- tight due dates;
- shared intermediate inventory;
- material-release delays.

Archived `legacy_compat` results remain explicitly labeled as old-runner regression evidence. Current-v2.2 acceptance requires full validation, frozen-job preservation during replan, no downtime overlap and no silent relaxation of mandatory/fixed work.

## Regression gate

The branch/main merge candidate contains **29 tests** across:

- core optimizer/replanning/preflight;
- shared-inventory policy;
- pair-swap quality;
- precedence time-bound propagation;
- synthetic generation/solve cases;
- objective hierarchy / service-shortage accounting;
- shift-tier policy including downtime-split nominal-shift mapping;
- hierarchical candidate-search semantics.

GitHub Actions on the private repository has intermittently failed before any hosted step is allocated (`steps=null`). A CI failure with no steps is not evidence of a Python test failure, but it still means a hosted `29/29` pass has not been established.

## Next technical work

1. implement staged exact MILP v5 for the same hierarchical objective used operationally;
2. build route-aware optional coverage lots after service shortage reaches its approved threshold;
3. calibrate 440/460/480 tier costs from operations;
4. decide whether shortage balance should remain `max shortage ratio` or use downstream-starvation/service-class weights;
5. replay 4–8 weeks of real demand/inventory/WIP/downtime/planner overrides;
6. build the event-driven simulator and compare greedy/look-ahead/beam/MCTS/RL policies against the existing solver oracle.

## Production-readiness gate

Do not call v2.2 production-ready until `DATA_ISSUES.md` P0 items are resolved, P0 feeds in `DATA_REQUIREMENTS_FA.md` exist, real historical days are replayed, objective/tier coefficients are calibrated, breakdown/replanning is tested with real WIP, the full regression suite runs on a trusted runner, and planner acceptance criteria are defined on target hardware.