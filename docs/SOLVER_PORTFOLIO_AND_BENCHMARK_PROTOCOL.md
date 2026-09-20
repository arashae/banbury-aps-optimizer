# Solver Portfolio and Benchmark Protocol

## Decision

Banbury APS is a rolling-horizon, resource-constrained, sequence-dependent scheduling problem with route precedence, aging, calendars, shared intermediate inventory and commitments from a published plan. No single solver should be expected to dominate at every horizon size or disruption level.

The production policy is therefore a portfolio:

1. preflight and calendar/inventory preprocessing;
2. a deterministic feasible incumbent within a short operational budget;
3. policy-preserving improvement while time remains;
4. an exact proof or exact improvement only when the instance is small enough;
5. independent validation before publication.

This document is an implementation and benchmark contract. It does not turn development-machine timings into an SLA.

## Model-completeness audit

Already implemented and regression-tested:

- route expansion, lot splitting, machine eligibility, release time and aging;
- effective calendars after downtime, sequence-dependent setup and special spacing;
- shared BHLVX allocation policy;
- frozen baseline jobs, hard fixed start/machine semantics and independent validation;
- sparse MILP v4 for the frozen legacy-weighted benchmark;
- gap insertion, relocation local search and pair swap for large instances;
- strict hierarchical-v2 candidate acceptance in the heuristic path.

Required master-data calibration before production claims:

| Area | Required data / decision | Why it is material |
|---|---|---|
| Setup | Recipe-to-recipe setup/cleaning matrix by mixer | Current rules are a conservative partial matrix. |
| Inventory | Usable, reserved, expired, QC-hold and aging status by lot | Prevents consuming unavailable intermediate stock. |
| WIP | Actual job start/end/progress and remaining processing | Replanning must not reschedule completed or in-process work. |
| Capacity | Shift tiers, operator availability, downtime reason and recovery | 440/460/480 tier costs cannot be guessed. |
| Objectives | Service class, lateness cost and change-penalty calibration | Prevents arbitrary scalar weights. |
| Coverage | Shelf-life/storage rule and target coverage by product | Optional surplus must generate an entire feasible route. |

## Feasible-solution methods

### F0: deterministic dispatch fallback

Use topological precedence order, earliest feasible gap, and a deterministic priority key:

1. frozen/mandatory;
2. demand-facing shortage risk;
3. due-date slack after the critical downstream tail;
4. product priority;
5. processing/setup impact.

It is not the final optimizer. It is the emergency fallback that must return a validated incumbent or an explicit infeasibility diagnosis quickly.

### F1: multi-start precedence-aware gap insertion

This is the current operational default. Jobs are inserted before, between or after frozen rows; each candidate is checked against effective calendars, predecessor aging, successor commitments, setup, eligibility and release. Use controlled randomization only to diversify tie breaks, with seed logged.

Recommended controls:

- heuristic_restarts: 10 for immediate replan; 40--100 for overnight improvement;
- heuristic_lookahead_sec: restricts near-term candidate competition;
- fixed seed list for benchmark reproducibility;
- stop on wall-clock budget, not on a fixed number of attempted moves alone.

### F2: constructive CP-style repair

For a disruption that makes the frozen remainder impossible, retain fixed work, identify the minimum conflict set, and repair only the movable suffix. Use ejection chains: move a blocking job, then recursively relocate the displaced job. This is the preferred next implementation for high-disruption replanning because it maintains commitments more naturally than rebuilding every route.

## Improvement methods

### I1: large-neighborhood search (implemented)

Destroy a related subset (same mixer, same product route, tardy jobs, or rows adjacent to a setup-heavy transition) and repair it with F1. The implementation fixes every row outside the destroy set at its incumbent machine/start, then uses the existing precedence-, aging-, calendar- and setup-aware gap-insertion constructor to repair the released jobs. It alternates four neighborhoods: latest/tardy jobs, setup-heavy boundaries, a product route, and a contiguous machine block.

Acceptance is strictly policy-safe: a candidate is kept only if its full `hierarchical_v2` key does not worsen. Every attempted neighborhood, destroyed-job count, candidate key and accept/reject decision is emitted in `summary.json` under `large_neighborhood_search`. The method is deterministic for a recorded `lns_seed`.

`lns_enabled` is deliberately **off by default**. It is an improvement-budget profile, not the first-feasible path: activate it only after benchmarking it against `hierarchical_base` on the relevant scenario family. A policy-safe LNS may tie the incumbent while adding runtime; a tie is not evidence that it should be the default.

This is more suitable than a generic genetic algorithm: feasibility is preserved by the repair operator and sequence/setup structure is exploited directly.

### I2: CP-SAT / constraint-programming subproblem

Fix most rows, expose a selected neighborhood, and solve assignment/order/start decisions with optional intervals and no-overlap constraints. Feed the incumbent as a hint. This is a strong matheuristic for difficult local conflicts, but it must use the same validator and lexicographic objective contract.

### I3: MILP fix-and-optimize

Reuse the sparse v4 formulation, fix all but a selected machine/time neighborhood, and optimize it under a short time limit. This is especially useful for post-breakdown repair and for certifying an improvement over a heuristic incumbent.

### I4: iterated local search / simulated annealing

Apply only after I1 is in place. Perturb by remove/reinsert, cross-machine relocation and block reversal; repair feasibility before scoring. Temperature or acceptance must never allow a worse service/fairness key under hierarchical_v2; it may only trade lower-priority setup/stability/makespan terms.

### Not recommended as the first next step

A plain GA/PSO/ACO over job permutations will spend most of its effort repairing route aging, calendar, setup and freeze violations. It should be considered only after a robust decoder/repair operator exists, and compared against LNS on equal time budgets.

## Exact path: MILP v5 staged lexicographic solves

MILP v4 proves optimality only for legacy_weighted. The next exact model must use the same semantics as hierarchical_v2.

For a small instance, solve sequentially. After each stage, add an equality fixing the achieved optimum (with an integer-safe tolerance where required), then minimize the next component:

1. demand-facing final/direct shortage;
2. maximum normalized product shortage;
3. tardiness;
4. shift-tier cost;
5. emergency assignment;
6. heavy/semi-heavy adjacency;
7. baseline machine changes;
8. baseline start deviation;
9. setup/cleaning;
10. makespan.

Requirements:

- Use the same demand-facing accounting as objective_policy.py; do not count missed upstream stages twice.
- Warm-start/hint each stage from the preceding incumbent where the solver supports it.
- Stop at the shared wall-clock budget and return the best feasible stage vector plus proof status per stage.
- Never label a time-limited incumbent as globally optimal.
- Keep legacy v4 unchanged as a frozen reproducibility baseline.

## Replanning contract

Every published replan must report:

- frozen jobs requested/preserved/violated;
- fixed jobs requested/scheduled/missing;
- downtime overlap count;
- demand-facing shortage and fairness;
- baseline machine changes and start deviation for movable jobs;
- solve time split into preprocessing, construction, improvement and validation;
- cause when no feasible schedule exists.

A progressive budget is recommended:

| Budget | Action | Result guarantee |
|---|---|---|
| 1--5 s | F0/F1 + validation | Valid incumbent or explicit infeasibility |
| 5--30 s | I1/I2 repair | Non-worsening policy key |
| 30--120 s | I3 / exact small-instance attempt | Better incumbent or partial proof |
| Overnight | multi-seed portfolio + v5 | Best audited plan, possible proof |

## Reproducible benchmark matrix

Use scripts/run_solver_benchmark.py for every experiment. It writes raw JSON and a Markdown report with environment, commit SHA, profiles, validation and the full KPI record.

| Family | Scenarios | Profiles | Primary acceptance |
|---|---|---|---|
| Exact regression | small, 14-job | legacy_exact / legacy_hybrid | exact valid, OPTIMAL/gap=0 when claimed |
| Stress | 52-job and larger synthetic | legacy_hybrid / hierarchical_auto | zero validator errors; policy-key quality at equal budget |
| Disruption | downtime/material delay/freeze | hierarchical_auto + repair methods | 100% frozen preservation, zero downtime overlap |
| Scalability | 50/100/250/500 jobs | F1, I1, I2, I3 | valid incumbent within budget; quality-time frontier |
| Historical replay | 4--8 real weeks | incumbent planner vs portfolio | service, stability, overtime and planner acceptance |

For stochastic methods, use at least 20 fixed seeds and report median, IQR, best and worst. Do not call a single seed a performance result. Compare policy keys lexicographically; do not compare legacy scalar values to hierarchical-v2 results.

## Delivery sequence

1. Run the benchmark runner with `hierarchical_base,hierarchical_lns` on frozen small/stress cases and commit raw evidence.
2. Add regression tests for the runner's profile separation, LNS non-worsening acceptance and replan fields.
3. Implement the deterministic F0 fallback and conflict-set diagnostics.
4. Add adaptive neighborhood selection and a wall-clock budget to LNS.
5. Implement MILP v5 staged objectives on the small exact instance.
6. Add CP-SAT or MILP fix-and-optimize only after the same validator/objective adapter is shared.
7. Calibrate master data and replay real history before production release.
