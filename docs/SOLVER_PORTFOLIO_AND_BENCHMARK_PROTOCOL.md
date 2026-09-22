# Solver Portfolio and Benchmark Protocol

## Decision

Banbury APS is a rolling-horizon, resource-constrained, sequence-dependent scheduling problem with route precedence, aging, calendars, shared intermediate inventory and commitments from a published plan. No single method should be expected to dominate every horizon size or disruption level.

The production solver is therefore a portfolio with one shared policy contract:

1. preflight and operational-state preprocessing;
2. exact staged lexicographic MILP v5 when the instance is small enough;
3. a fast precedence-aware feasible constructor for large/replanning cases;
4. policy-native local/pair-swap improvement and optional LNS while time remains;
5. independent validation before publication.

MILP v4 remains frozen only as the `legacy_weighted` reproducibility benchmark.

## Shared objective contract

All operational hierarchical methods use the same `hierarchical_v3` tuple:

1. total demand-facing shortage;
2. maximum normalized product shortage ratio;
3. negative route-safe production utility;
4. total tardiness;
5. shift-extension tier cost;
6. emergency assignment;
7. C contamination;
8. weighing-relief violations;
9. heavy adjacency;
10. baseline machine changes;
11. baseline start deviation;
12. setup/cleaning;
13. makespan.

A later component cannot compensate a worse earlier component. Exact and heuristic methods may differ in proof strength, but they may not use different operational semantics.

## Preprocessing before every solve

One prepared scenario is used by every backend:

1. preserve original service demand and optionally expand a finite route-safe production target;
2. order consumers of scarce shared inventory by configured product priority, due date and original order;
3. expand optional shift tiers, subtract downtime and materialize effective windows;
4. merge explicit fixed rows with baseline rows inside the freeze window;
5. generate lots and route-precedence arcs;
6. propagate safe earliest/latest timing bounds through the route DAG;
7. prune impossible machine-window assignments and sequence arcs;
8. fail fast on invalid plant/scenario structure.

The independent validator is not replaced by preprocessing or solver feasibility.

## Exact path — MILP v5 staged lexicographic solve

### Scope

`banbury_aps/milp_v5.py` is the exact backend for hierarchical/lexicographic objectives. `engine: milp` selects it explicitly; `engine: auto` selects it when both configured exact-size thresholds are satisfied.

The hard-feasibility structure retains the sparse v4 formulation:

- optional/mandatory presence;
- eligible machine assignment and effective-window choice;
- start/end and machine-dependent duration;
- material release;
- route precedence and aging/special separation;
- sequence paths with source/sink and sequence-dependent setup;
- hard due dates when configured;
- fixed/frozen machine and start commitments.

v5 then adds exact linear policy variables/expressions for service shortage, fairness, route-safe surplus utility, extension tiers, emergency/contamination use, weighing-relief state, heavy adjacency and schedule stability.

### Demand-facing service

For product `p`:

```text
short_p   = max(0, demand_p - usable_final_inventory_p - scheduled_final_p)
surplus_p = max(0, usable_final_inventory_p + scheduled_final_p - demand_p)
```

Only routed Final output is customer-facing. Missed upstream stages are not counted again. Missed direct and line-rework requirements are added separately to total service shortage.

### Fairness

v5 introduces a `max_shortage_ratio` variable satisfying:

```text
max_shortage_ratio >= short_p / max(1, demand_p)
```

After total shortage is fixed, minimizing this variable reproduces the operational fairness policy.

### Route-safe production utility

For surplus `s_p` and target `k_p`:

```text
U_p = alpha * min(s_p, k_p) + beta * max(0, s_p - k_p)
```

The exact model splits surplus into first-band and beyond-target variables. Stage 3 minimizes `-sum(U_p)`. Because the expanded target was created through normal route generation, optional surplus cannot bypass upstream Masters or aging.

### Shift-extension tier cost

Each nominal shift selects exactly one configured extension tier. Downtime may split that shift into effective solver windows; those windows are mapped back to the nominal shift, and work assigned to them must finish no later than the selected tier endpoint. Stage 5 minimizes the selected tier cost.

### Weighing-relief state

For each selected mixer path, v5 propagates a binary state meaning “a heavy Master has occurred since the last Master 2.”

- source path start: state is clear;
- heavy Master: state becomes set;
- Master 2: state resets;
- other/semi-heavy work: state carries forward;
- a heavy job whose incoming state is already set contributes one weighing-relief violation.

Immediate heavy-heavy sequence arcs are counted separately as the next policy component.

### Exact stage sequence

v5 solves the 13 components in policy order. After a stage is proved optimal, it adds a fixing band around that achieved value and solves the next stage.

A lower stage is **not** entered after an unproved higher stage.

### Time/gap semantics

The whole staged solve shares one `solver_time_limit_sec` wall-clock budget.

Primary controls:

```yaml
lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

Default behavior requests zero relative gap for proof stages. If a stage stops without the configured proof criterion, the current feasible incumbent is returned and lower stages are not optimized.

### Status contract

- `OPTIMAL_LEXICOGRAPHIC`: all 13 stages were reached and proved under the configured proof criterion.
- `LEXICOGRAPHIC_LIMIT_REACHED`: valid incumbent/partial proof only; do not describe it as globally lexicographic optimal.
- exact-stage details are emitted under `lexicographic_stages` with value, status, gap, solve time and `proven_optimal`.

The independent validator must still return zero hard-rule errors.

## Frozen legacy exact path — MILP v4

`objective_mode: legacy_weighted` deliberately stays on MILP v4. This preserves historical regression behavior and old scalar benchmark comparability.

An `OPTIMAL` status from v4 proves only the frozen weighted scalar expression. It must not be mixed numerically with `hierarchical_v3` results.

## Large-instance feasible construction

### F1: multi-start precedence-aware gap insertion

This remains the operational large-instance constructor.

1. place explicit/frozen jobs first;
2. maintain predecessor-ready work;
3. for each ready job, inspect every eligible machine and holes before/between/after scheduled rows;
4. reject slots that violate release, aging, successor commitment, setup or effective-window containment;
5. use controlled seeded diversification to produce independent candidates;
6. score every **completed** candidate by the full `hierarchical_v3` key.

The constructor uses fast placement/tie-break signals internally. Those signals do not become the final policy objective and cannot eliminate a completed candidate before hierarchical comparison.

## Policy-native local improvement

### Relocation and cross-machine relocation

`banbury_aps/hierarchical_search.py` rebuilds every candidate sequence with the same feasibility reconstruction used by the established local search. Candidate selection itself is based directly on the v3 tuple.

This closes an important pre-v5 weakness: a move that improves service/fairness/another earlier policy component can now be selected even if its historical weighted scalar score is numerically worse.

### Pair swap

The same rule applies to pair swaps. Every candidate swap is reconstructed and compared by `hierarchical_v3`, not by the old weighted score.

Legacy scalar local search/pair swap remains available only for `legacy_weighted` profiles.

## Large-neighborhood search (LNS)

LNS releases a related subset of movable jobs and fixes the complement at its incumbent machine/start.

Neighborhoods currently rotate among:

- tardy/latest work;
- setup-heavy boundaries;
- one product route;
- a contiguous machine block.

Repair uses the same precedence-aware gap-insertion constructor. A candidate is accepted only if its complete hierarchical policy key does not worsen. Explicit frozen jobs are never selected for destruction.

`lns_enabled` remains off by default for immediate replanning because it is an improvement-budget option, not the first-feasible path.

## Auto-routing policy

`solve_auto(...)` estimates generated jobs, feasible assignments and directed sequence-arc scale before choosing a backend.

- hierarchical/lexicographic + below exact thresholds → exact v5;
- hierarchical/lexicographic + above thresholds → hierarchical hybrid;
- `legacy_weighted` + below exact thresholds → v4;
- `legacy_weighted` + above thresholds → legacy hybrid.

The former `allow_legacy_exact_for_hierarchical` mismatch switch is no longer needed by auto routing; it remains in the template only for backward-compatible scenario parsing.

## Replanning contract

Replanning uses the same model and portfolio under changed state.

Every published replan should report:

- frozen jobs requested/preserved/violated;
- fixed jobs requested/scheduled/missing;
- downtime overlap count;
- demand-facing shortage and fairness;
- production utility if enabled;
- extension tier usage;
- baseline machine changes and start deviation for movable work;
- solver engine/status and exact-stage proof state when applicable;
- solve time and validation result;
- explicit cause when no feasible schedule exists.

Suggested operational budget profiles:

| Budget | Path | Interpretation |
|---|---|---|
| 1–5 s | gap insertion + validation | fast valid incumbent or explicit failure |
| 5–30 s | policy-native local/pair repair | better/non-worse v3 incumbent |
| 30–120 s | LNS or exact v5 when size permits | improvement and/or partial proof |
| overnight | multi-seed hybrid + exact v5 where tractable | best audited plan; possible full proof |

These are planning profiles, not measured SLAs.

## Reproducible benchmark profiles

Use `scripts/run_solver_benchmark.py`.

Current profiles:

| Profile | Engine | Objective | Purpose |
|---|---|---|---|
| `legacy_exact` | MILP v4 | legacy_weighted | frozen exact regression |
| `legacy_hybrid` | hybrid | legacy_weighted | frozen large-search regression |
| `hierarchical_exact` | MILP v5 | hierarchical_v3 | exact stage/proof benchmark |
| `hierarchical_auto` | auto | hierarchical_v3 | production routing behavior |
| `hierarchical_base` | forced hybrid | hierarchical_v3 | large-search baseline |
| `hierarchical_lns` | forced hybrid + LNS | hierarchical_v3 | equal-path LNS comparison |

`hierarchical_base` and `hierarchical_lns` deliberately force the hybrid engine, so a small scenario does not silently bypass LNS by routing to exact v5.

The benchmark JSON records:

- selected engine/revision;
- validator errors;
- policy objective and full key;
- `lexicographic_optimal` and per-stage proof records;
- shortage/tardiness/setup/makespan;
- local/pair/LNS diagnostics;
- environment, commit and wall-clock timing.

## Benchmark acceptance rules

1. Never compare engine-native scalar objective values across different objective modes.
2. `legacy_exact` is fully proved only when v4 returns `OPTIMAL` with zero proof gap.
3. `hierarchical_exact` is fully proved only when it returns `OPTIMAL_LEXICOGRAPHIC` and every stage has `proven_optimal: true`.
4. A time-limited v5 incumbent remains useful but must be reported as partial proof.
5. Hybrid/LNS methods are compared by the v3 lexicographic key at equal time/seed budgets.
6. Every result must pass the independent validator.
7. For stochastic search, use fixed seed sets and report median/IQR plus best/worst rather than a single lucky seed.
8. Historical replay should cover at least 4–8 real weeks before operational claims.

## Benchmark matrix

| Family | Scenarios | Primary evidence |
|---|---|---|
| Exact regression | small generated cases | all-stage v5 proof + zero validator errors |
| Legacy regression | frozen small case | unchanged v4 behavior |
| Stress/scalability | 50/100/250/500+ jobs | valid-incumbent quality/time frontier |
| Disruption | downtime/material delay/freeze | frozen preservation, zero overlap, service/stability |
| Surplus/tier cases | production utility + extension enabled | route-safe output and exact stage accounting |
| Historical replay | 4–8 real weeks | service, stability, overtime, planner acceptance |

## Remaining production work

The solver architecture is no longer blocked by the v4/v3 objective mismatch, but production deployment still depends on authoritative data and calibration:

- recipe-to-recipe cleaning/setup matrix by mixer;
- usable/reserved/QC/aging inventory state by lot;
- actual WIP/completed/in-process state;
- live shift/operator/downtime data;
- planner-approved product priority, surplus targets and extension-tier costs;
- historical replay and shadow-planning acceptance.

Synthetic feasibility and exactness on small instances are development evidence, not a plant release certificate.
