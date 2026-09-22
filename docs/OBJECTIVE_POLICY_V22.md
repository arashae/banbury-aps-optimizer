# Objective Policy v3 — Service, Balanced Shortage and Useful Capacity

> Filename note: `OBJECTIVE_POLICY_V22.md` is retained for link compatibility; the content below describes the current `hierarchical_v3` policy.

## Operational policy

Every valid schedule is compared by one strict lexicographic key:

1. total customer-facing shortage;
2. maximum normalized shortage across demanded products;
3. negative route-safe production utility (therefore maximize useful surplus);
4. total tardiness;
5. 420/440/460/480-minute shift-extension cost;
6. emergency-assignment batches;
7. C-contamination batches;
8. weighing-relief violations;
9. direct heavy-to-heavy adjacency;
10. baseline machine changes;
11. baseline start-time deviation;
12. sequence-dependent setup/cleaning time;
13. makespan.

A lower-priority component can never compensate a worse earlier component. This ordering is the shared intended contract used by the independent `objective_policy.py` audit, exact MILP v5, policy-native local/pair-swap search, LNS acceptance and benchmark reporting.

The current audit/open-work ledger is `AUDIT_PROGRESS_2026_09_22_FA.md`.

## Customer-service accounting

For demanded product `p`, define all customer-facing quantities in **final-equivalent product units**:

- `d_p`: promised customer demand;
- `I_p^F`: accepted usable Final inventory actually allocated to product `p` by canonical route generation, converted to final-equivalent units;
- `Q_p^F`: scheduled Final output for product `p`, converted to final-equivalent units using the Final-stage route coefficient.

Then:

```text
short_p   = max(0, d_p - I_p^F - Q_p^F)
surplus_p = max(0, I_p^F + Q_p^F - d_p)
```

Total service shortage is the sum of routed Final shortage plus missed direct and line-rework requirements. Upstream Master jobs are not counted again as customer shortage. This prevents route double counting.

### Why allocated inventory, not raw inventory, matters

Shared usable inventory is consumed deterministically during route generation. Therefore the independent service audit must reconstruct the quantity that was **actually allocated to each product** from the canonical generated job universe. Reading `usable_inventory[final_compound]` independently for every product would double-credit one shared Final stock quantity.

The same principle applies to route coefficients: if the Final-stage coefficient is not one compound batch per one product-equivalent batch, raw Final job quantity is not itself customer-equivalent output.

`banbury_aps/service_accounting.py` centralizes these conversions for the independent policy audit.

### Current native-solver parity guard

The independent audit now handles:

- shared positive Final inventory across demanded products;
- non-unit Final-stage route coefficients.

Native exact-v5 service constraints and heuristic service-critical construction do **not yet** implement both edge domains with the same final-equivalent semantics. Public solve entry points therefore fail fast for those domains rather than allowing the solver to optimize one service definition and the audit to score another.

This is a temporary implementation guard, not a business assumption. It may be removed only after exact, heuristic and independent-audit crafted regressions agree.

## Shortage balance

```text
r_p = short_p / max(1, d_p)
fairness_loss = max_p r_p
```

After total shortage has been minimized/proved, the policy minimizes this worst normalized shortage ratio. Thus a product with a small demand cannot silently absorb a much larger service fraction loss merely because its absolute batch count is small.

## Piecewise-linear production utility

Let `s_p = surplus_p`, let `k_p` be the approved surplus target, and let `0 <= beta <= alpha`.

```text
U_p = alpha * min(s_p, k_p) + beta * max(0, s_p - k_p)
U   = sum_p U_p
```

The policy minimizes `-U` only after shortage and shortage fairness have been fixed. The template uses relative placeholder values pending plant calibration.

This is intentionally **surplus utility only**. Demand service is represented by the two earlier shortage stages rather than being mixed into the production-utility number.

## Route-safe surplus

When `production_utility_policy.enabled` is true, scenario preparation keeps original customer demand in `_service_demand_by_product` and expands only the production target to a finite cap. Standard route generation then creates every required upstream Master, aging and precedence relation. Final-only surplus shortcuts are not created.

- `max_production_multiplier` or `max_production_by_product` supplies the finite cap.
- `target_surplus_by_product` defines `k_p`.
- current generator contract requires `allow_unmet: true`; otherwise optional expanded route lots would become mandatory and preparation fails fast.

The production target and customer-service demand are therefore separate concepts.

## Shift extension

If extension policy is enabled, each nominal production shift chooses one configured capacity tier. Effective solver windows may be split by downtime, but tier accounting is mapped back to the nominal shift by clock time.

Tier validation requires:

- a zero-cost regular tier with `extra_sec=0`;
- finite, nonnegative values;
- unique increasing extension sizes;
- nondecreasing costs.

Exact MILP v5 contains tier-selection binaries and minimizes tier cost at stage 5. Heuristic/hybrid candidates are audited by the same nominal-shift accounting definition.

## Soft operational rules

Current configuration distinguishes:

- Heavy Masters: `BHRUX, BHRVX, CHSUX, DIQUX, DIOVX, CJKUX, CIOVX`;
- Semi-heavy Masters: `BHTUX, CIKUX, BINVX, BIRUX, CIQUX`.

The current v3 implementation contains two separate lower-priority concepts:

1. a stateful Heavy/Master-2 relief violation;
2. immediate heavy-to-heavy adjacency.

### Scope caveat — unresolved plant semantics

Supplied source traceability explicitly describes an earlier preference to avoid heavy/semi-heavy work consecutively **on mixer A**. The newer implementation introduced a Heavy-since-last-Master-2 state and parts of exact/audit logic currently apply that state more broadly across mixer paths.

That broader scope is **not yet confirmed as a plant fact**. The exact machine scope and the role of semi-heavy recipes are recorded as unresolved in `DATA_ISSUES.md`. Until confirmed, benchmark/report language should describe this as the current implementation interpretation, not as a verified factory rule.

C emergency/contamination metrics are evaluated from actual assignment decisions; BINVX-on-C is feasible only when the scenario explicitly enables it.

All these terms are lower priority than service/fairness/production/tardiness/extension stages.

## Tardiness and hard due dates

Tardiness is stage 4 when due dates are soft.

`hard_due_dates: true` changes the contract: the due bound becomes feasibility rather than a soft objective trade-off. Current public behavior is:

- exact MILP enforces `end + age <= due` for a present due job;
- explicit heuristic/hybrid entry points fail fast because every insertion/rebuild/local move does not yet natively enforce the upper bound;
- `engine: auto` forces the exact path instead of silently weakening hard due into soft tardiness.

Native heuristic hard-due support remains open work unless the project intentionally adopts exact-only hard due as the permanent contract.

## Exact proof semantics — MILP v5

`banbury_aps/milp_v5.py` solves the 13 policy components sequentially. After each stage closes under the configured criterion, a tight fixing constraint is added before the next objective is solved.

The exact backend uses one shared wall-clock budget across stages.

Public proof labels distinguish exact proof from approximate closure:

- `OPTIMAL_LEXICOGRAPHIC`: every stage actually satisfies the exact proof criterion;
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: every stage closed only under an explicitly permitted approximate criterion; exact optimality is not claimed;
- `LEXICOGRAPHIC_LIMIT_REACHED`: a feasible incumbent/partial proof exists but the current stage was not closed; lower stages are not optimized afterward.

`allow_approximate_lexicographic_proof: true` is permission. If every stage still reaches the exact gap criterion, exact status is retained.

`lexicographic_stages` records the stage ledger.

## Large-instance search semantics

For instances above exact-size thresholds, the hierarchical hybrid generates feasible gap-insertion candidates and ranks every completed candidate by this same v3 key.

Relocation/cross-machine local search and pair swap are policy-native: completed moves are selected by the lexicographic key rather than first being filtered by the historical weighted scalar. LNS acceptance uses the same key.

### Shared wall budget

The hierarchical portfolio uses `solver_time_limit_sec` as a shared **phase-admission wall budget**:

- candidate zero is always attempted;
- after the budget expires, no additional candidate or improvement phase is admitted;
- an already-admitted phase finishes atomically so a partial schedule state is never returned;
- any overrun by that final phase is reported;
- `solve_seconds` reports the whole portfolio wall time.

This is not yet a preemptive deadline inside one running local-search or LNS phase. Strict-SLA inner-loop interruption is separate open work.

## Solver failure, validation and release

A failed solver result is not a schedule candidate and is not assigned a fabricated policy key.

After `solve_auto(...)`:

- solver-success + valid independent validation => release-eligible candidate;
- solver-success + invalid validation => `VALIDATION_FAILED`;
- solver failure/infeasibility keeps its original solver status, with validation retained only as diagnostics.

## Replanning

Replanning is not another objective or model. The caller sends the normal solver an updated scenario containing remaining demand, live availability/downtime/material state, the previous `baseline_schedule`, and `freeze_until_sec` (or explicit fixed rows). The same generator, objective policy, exact/hybrid portfolio and independent validator are used for the first plan and every replan.
