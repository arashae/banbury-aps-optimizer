# Solver Portfolio and Benchmark Protocol

## Decision

Banbury APS is a rolling-horizon, resource-constrained, sequence-dependent scheduling problem with route precedence, aging, calendars, shared intermediate inventory and commitments from a published plan. No single method should be expected to dominate every horizon size or disruption level.

The operational solver is therefore a portfolio with one shared policy contract:

1. preflight and operational-state preprocessing;
2. exact staged lexicographic MILP v5 when the instance/contract requires or permits it;
3. a fast precedence-aware feasible constructor for large/replanning cases;
4. policy-native local/pair-swap improvement and optional LNS while the shared search budget admits more phases;
5. independent validation before publication.

MILP v4 remains frozen only as the `legacy_weighted` reproducibility benchmark.

Current audit/open work is tracked in `AUDIT_PROGRESS_2026_09_22_FA.md`.

## Shared objective contract

All operational hierarchical methods are intended to use the same `hierarchical_v3` tuple:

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

A later component cannot compensate a worse earlier component. Exact and heuristic methods may differ in proof strength, but they may not intentionally use different operational semantics.

Two edge domains currently have an explicit fail-fast parity guard rather than silently divergent semantics: shared positive Final inventory across multiple demanded products, and non-unit Final-stage route coefficients. See **Service-accounting parity guard** below.

## Preprocessing before every solve

One prepared scenario is used by every backend:

1. preserve original service demand and optionally expand a finite route-safe production target;
2. order consumers of scarce shared inventory by configured product priority, due date and original order;
3. expand optional shift tiers, subtract downtime and materialize effective windows;
4. merge explicit fixed rows with baseline rows inside the freeze window;
5. generate lots and route-precedence arcs;
6. propagate safe earliest/latest timing bounds through the route DAG;
7. prune impossible machine-window assignments and sequence arcs;
8. fail fast on invalid plant/scenario structure and unsupported solver-domain combinations.

Scenario/preflight parsing rejects malformed, non-finite and non-integer batch/control values instead of relying on solver behavior.

The independent validator is not replaced by preprocessing or solver feasibility.

## Exact path — MILP v5 staged lexicographic solve

### Scope

`banbury_aps/milp_v5.py` is the exact backend for hierarchical/lexicographic objectives. `engine: milp` selects it explicitly. `engine: auto` selects it when exact-size thresholds permit **or when the current contract requires exact feasibility, such as `hard_due_dates: true`**.

The hard-feasibility structure retains the sparse v4 formulation:

- optional/mandatory presence;
- eligible machine assignment and effective-window choice;
- start/end and machine-dependent duration;
- material release;
- route precedence and aging/special separation;
- sequence paths with source/sink and sequence-dependent setup;
- hard due dates when configured;
- fixed/frozen machine and start commitments.

v5 then adds linear policy variables/expressions for service shortage, fairness, route-safe surplus utility, extension tiers, emergency/contamination use, weighing-relief state, heavy adjacency and schedule stability.

### Demand-facing service

The canonical policy definition uses final-equivalent product units:

```text
short_p   = max(0, demand_p - allocated_final_inventory_equiv_p - scheduled_final_equiv_p)
surplus_p = max(0, allocated_final_inventory_equiv_p + scheduled_final_equiv_p - demand_p)
```

Only routed Final output is customer-facing. Missed upstream stages are not counted again. Missed direct and line-rework requirements are added separately to total service shortage.

The independent audit reconstructs the Final inventory actually allocated to each product during route generation and converts Final-stage quantities through their route coefficient.

### Service-accounting parity guard

The 2026-09-22 audit found that native exact-v5 and heuristic service construction do not yet implement two edge domains with the same final-equivalent accounting as the independent audit:

- one positive usable Final stock pool shared by more than one demanded product;
- a Final-stage route coefficient other than `1.0`.

Public exact/heuristic solve entry points currently reject those domains before solving. This is a correctness guard, not a business limitation. It must be removed only after exact-v5 constraints, heuristic service-critical logic and the independent audit agree on crafted regressions.

### Fairness

v5 introduces a `max_shortage_ratio` variable satisfying the intended policy relation:

```text
max_shortage_ratio >= short_p / max(1, demand_p)
```

After total shortage is fixed, minimizing this variable reproduces the operational fairness policy for supported service-accounting domains.

### Route-safe production utility

For surplus `s_p` and target `k_p`:

```text
U_p = alpha * min(s_p, k_p) + beta * max(0, s_p - k_p)
```

The exact model splits surplus into first-band and beyond-target variables. Stage 3 minimizes `-sum(U_p)`. Because the expanded target was created through normal route generation, optional surplus cannot bypass upstream Masters or aging.

`allow_unmet: true` is required while route-safe optional production is enabled so optional expanded lots cannot silently become mandatory demand.

### Shift-extension tier cost

Each nominal shift selects exactly one configured extension tier. Downtime may split that shift into effective solver windows; those windows are mapped back to the nominal shift, and work assigned to them must finish no later than the selected tier endpoint. Stage 5 minimizes selected tier cost.

Tier parsing is shared/validated: regular tier `extra_sec=0,cost=0`, finite nonnegative values, unique increasing extension sizes and nondecreasing costs.

### Weighing-relief state — source-scope caveat

The current v5 implementation propagates a binary state meaning “a heavy Master has occurred since the last Master 2” along selected mixer paths:

- source path start: state clear;
- heavy Master: state set;
- Master 2: state reset;
- other/semi-heavy work: state carried;
- a heavy job with incoming state already set contributes a violation.

Immediate heavy-heavy sequence arcs are counted separately.

However, supplied source traceability describes the original consecutive-heavy/semi-heavy preference as **mixer-A-specific**. The exact machine scope and role of semi-heavy recipes are therefore unresolved plant semantics, recorded in `DATA_ISSUES.md`. Current implementation behavior must not be presented as confirmed factory scope until reconciled.

### Exact stage sequence

v5 solves the 13 components in policy order. After a stage closes under the configured criterion, it adds a tight fixing band around that achieved value and solves the next stage.

A lower stage is **not** entered after an unclosed higher stage.

### Time/gap semantics

The whole staged solve shares one `solver_time_limit_sec` wall-clock budget.

Primary controls:

```yaml
lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

Strict mode rejects a nonzero requested lexicographic MIP gap. Approximate closure requires explicit opt-in.

`allow_approximate_lexicographic_proof: true` is permission, not forced underclaim: if every stage actually satisfies the exact numerical proof criterion, the public result remains exact.

### Status contract

- `OPTIMAL_LEXICOGRAPHIC`: all stages actually satisfy the exact proof criterion.
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: every stage closed only under an explicitly permitted approximate criterion; exact optimality is not claimed.
- `LEXICOGRAPHIC_LIMIT_REACHED`: valid incumbent/partial proof only; lower stages are not optimized after the unclosed stage.
- stage details are emitted under `lexicographic_stages`, including closure/exact flags where applicable.

The independent validator must still return zero hard-rule errors before release.

## Frozen legacy exact path — MILP v4

`objective_mode: legacy_weighted` deliberately stays on MILP v4. This preserves historical regression behavior and old scalar benchmark comparability.

An `OPTIMAL` status from v4 proves only the frozen weighted scalar expression. It must not be mixed numerically with `hierarchical_v3` results.

## Hard due-date routing contract

`hard_due_dates: true` is a feasibility contract, not a stronger tardiness weight.

Current behavior:

- exact MILP enforces the due upper bound for present jobs;
- explicit heuristic/hybrid/local entry points reject hard-due scenarios because insertion/rebuild neighborhoods do not yet enforce the upper bound natively at every move;
- `engine: auto` forces the exact path even when exact job/arc thresholds would otherwise select the hybrid.

This avoids returning a fast schedule that is structurally feasible but violates a supposedly hard due date.

Native hard-due heuristic support is separate open work; until implemented, documentation and operational calling code must respect the exact-only contract.

## Large-instance feasible construction

### F1: multi-start precedence-aware gap insertion

This remains the operational large-instance constructor for supported scenario domains.

1. place explicit/frozen jobs first;
2. maintain predecessor-ready work;
3. for each ready job, inspect every eligible machine and holes before/between/after scheduled rows;
4. reject slots that violate release, aging, successor commitment, setup or effective-window containment;
5. use controlled seeded diversification to produce independent candidates;
6. score every **completed successful** candidate by the full `hierarchical_v3` key.

A failed solver attempt sorts after every successful incumbent and is not assigned a fabricated policy key.

The constructor uses fast placement/tie-break signals internally. Those signals do not become the final policy objective and cannot eliminate a completed candidate before hierarchical comparison.

## Policy-native local improvement

### Relocation and cross-machine relocation

`banbury_aps/hierarchical_search.py` rebuilds every candidate sequence with feasibility reconstruction and ranks candidate moves by the v3 tuple.

This closes an important pre-v5 weakness: a move that improves service/fairness/another earlier policy component can be selected even if its historical weighted scalar score is numerically worse.

### Pair swap

The same rule applies to pair swaps. Every candidate swap is reconstructed and compared by `hierarchical_v3`, not by the old weighted score.

Legacy scalar local search/pair swap remains available only for `legacy_weighted` profiles.

## Large-neighborhood search (LNS)

LNS releases a related subset of movable jobs and fixes the complement at its incumbent machine/start.

Neighborhoods rotate among tardy/latest work, setup-heavy boundaries, one product route and contiguous machine blocks. Repair uses the precedence-aware constructor. A candidate is accepted only if its complete hierarchical policy key does not worsen. Explicit frozen jobs are never intentionally selected for destruction.

`lns_enabled` remains off by default for immediate replanning because it is an improvement-budget option, not the first-feasible path.

## Shared hierarchical wall budget

The hierarchical hybrid now uses one `solver_time_limit_sec` **phase-admission budget** across multi-start candidates and optional local/pair/LNS phases.

Contract:

1. candidate zero is always admitted so at least one incumbent attempt exists;
2. before each later candidate/phase, elapsed wall time is checked;
3. once budget is exhausted, no new phase starts;
4. an admitted phase is allowed to finish atomically so no partial schedule state is published;
5. any resulting budget overrun is recorded explicitly;
6. `SolveResult.solve_seconds` reports whole portfolio wall time, not only the selected candidate's internal timer.

KPIs record requested/evaluated candidates, candidate/phase timing, exhaustion and overrun.

This is **not yet preemptive**. A single expensive local/LNS phase cannot currently be interrupted safely in the middle. Strict operational deadlines therefore require future deadline-aware inner loops.

## Auto-routing policy

`solve_auto(...)` estimates generated jobs, feasible assignments and directed sequence-arc scale before choosing a backend.

For ordinary supported scenarios:

- hierarchical/lexicographic + below exact thresholds → exact v5;
- hierarchical/lexicographic + above thresholds → hierarchical hybrid;
- `legacy_weighted` + below exact thresholds → v4;
- `legacy_weighted` + above thresholds → legacy hybrid.

Contract overrides may supersede size thresholds. Currently `hard_due_dates: true` forces exact rather than allowing a soft-tardiness heuristic fallback.

Unsupported service-accounting edge domains fail fast before backend execution.

## Post-solve status and validation contract

`solve_auto(...)` attaches independent validation to `result.kpis["validation"]`.

- solver success + validator valid → release-eligible candidate;
- solver success + validator invalid → `VALIDATION_FAILED` and not release eligible;
- solver failure/infeasibility keeps the original solver status; validation is diagnostic and the result is not given a fake policy key.

This preserves the distinction between “the optimization problem/solver did not return an incumbent” and “the solver returned a candidate that violates the independent contract.”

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
- whole-portfolio solve time and validation result;
- explicit cause when no feasible schedule exists.

Suggested planning-budget profiles may be used as engineering targets, but they are **not measured SLAs** until benchmarked on target hardware. Because the hybrid budget is currently phase-admission rather than preemptive, an admitted final phase may finish after the configured target.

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

`hierarchical_base` and `hierarchical_lns` deliberately force the hybrid engine so a small scenario does not silently bypass LNS by routing to exact v5.

The benchmark JSON records selected engine/revision, embedded validator evidence, policy objective/full key, exact proof information, shortage/tardiness/setup/makespan, search diagnostics, environment/commit and wall-clock timing.

### Single-validation timing rule

`solve_auto(...)` already performs the independent release validation. The benchmark runner reuses that embedded result rather than calling `validate_result(...)` a second time. Its wall time therefore represents one complete `solve_auto` execution including its internal policy audit and release validation.

## Benchmark acceptance rules

1. Never compare engine-native scalar objective values across different objective modes.
2. `legacy_exact` is fully proved only when v4 returns `OPTIMAL` under its frozen exact criterion.
3. `hierarchical_exact` is exactly proved only when public status is `OPTIMAL_LEXICOGRAPHIC` and the stage ledger supports exact closure.
4. `APPROXIMATE_LEXICOGRAPHIC_CLOSED` is not an exact certificate.
5. `LEXICOGRAPHIC_LIMIT_REACHED` remains useful incumbent/partial-proof evidence but is not global lexicographic optimality.
6. Hybrid/LNS methods are compared by the v3 lexicographic key at controlled seed/time budgets.
7. Every solver-success result must pass the independent validator.
8. For stochastic search, use fixed seed sets and report distributional timing/quality rather than a single lucky seed.
9. Historical replay should cover at least 4–8 real weeks before operational performance claims.
10. Do not report a hosted CI pass when a workflow failed before executing visible steps.

## Benchmark matrix

| Family | Scenarios | Primary evidence |
|---|---|---|
| Exact regression | small generated cases | exact/approximate stage ledger + validator |
| Legacy regression | frozen small case | unchanged v4 behavior |
| Stress/scalability | 50/100/250/500+ jobs | valid-incumbent quality/time frontier |
| Disruption | downtime/material delay/freeze | frozen preservation, zero overlap, service/stability |
| Surplus/tier cases | production utility + extension enabled | route-safe output and tier accounting |
| Service edge cases | shared Final / non-unit Final coeff | exact/heuristic/audit agreement before guard removal |
| Historical replay | 4–8 real weeks | service, stability, overtime, planner acceptance |

## Current CI evidence

At the 2026-09-22 audit snapshot, observed GitHub Actions jobs on this branch were failing before a runner/step was allocated (`steps=[]`, `runner_id=0`). This is infrastructure failure evidence only. It neither proves nor disproves pytest correctness.

A trusted full regression execution at the release commit remains a P0 merge gate.

## Remaining production work

The solver architecture is no longer blocked by the old v4/v3 objective mismatch, but production deployment still depends on both correctness closure and authoritative data:

- native exact/heuristic service parity for currently guarded edge domains;
- decision on native heuristic hard-due support vs permanent exact-only contract;
- confirmed Heavy/Master-2 machine scope and semi-heavy interpretation;
- trusted full regression execution;
- recipe-to-recipe cleaning/setup matrix by mixer;
- usable/reserved/QC/aging inventory state by lot;
- actual WIP/completed/in-process state;
- live shift/operator/downtime data;
- planner-approved product priority, surplus targets and extension-tier costs;
- historical replay and shadow-planning acceptance.

Synthetic feasibility and exactness on small instances are development evidence, not a plant release certificate.
