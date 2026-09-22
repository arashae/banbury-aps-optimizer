# Objective Policy v3 — Service, Balanced Shortage and Useful Capacity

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

A lower-priority component can never compensate a worse earlier component. This ordering is the shared contract used by `objective_policy.py`, exact MILP v5, policy-native local/pair-swap search, LNS acceptance and benchmark reporting.

## Customer-service accounting

For demanded product `p`, let:

- `d_p` be promised customer demand;
- `I_p^F` be accepted usable Final inventory;
- `Q_p^F` be scheduled Final output.

Then:

```text
short_p   = max(0, d_p - I_p^F - Q_p^F)
surplus_p = max(0, I_p^F + Q_p^F - d_p)
```

Total service shortage is the sum of routed Final shortage plus missed direct and line-rework requirements. Upstream Master jobs are not counted again as customer shortage. This prevents route double counting.

## Shortage balance

```text
r_p = short_p / max(1, d_p)
fairness_loss = max_p r_p
```

After total shortage has been minimized/proved, the policy minimizes this worst normalized shortage ratio. Thus a product with a small demand cannot silently absorb a much larger service fraction loss merely because its absolute batch count is small.

## Piecewise-linear production utility

Let `s_p = surplus_p`, let `k_p` be the approved surplus target, and let
`0 <= beta <= alpha`.

```text
U_p = alpha * min(s_p, k_p) + beta * max(0, s_p - k_p)
U   = sum_p U_p
```

The policy minimizes `-U` only after shortage and shortage fairness have been fixed. The template uses `alpha=0.25` and `beta=0.05` as placeholder relative values pending plant calibration.

This is intentionally **surplus utility only**. Demand service is represented by the two earlier shortage stages rather than being mixed into the production-utility number.

## Route-safe surplus

When `production_utility_policy.enabled` is true, scenario preparation keeps original customer demand in `_service_demand_by_product` and expands only the production target to a finite cap. Standard route generation then creates every required upstream Master, aging and precedence relation. Final-only surplus shortcuts are not created.

- `max_production_multiplier` or `max_production_by_product` supplies the finite cap.
- `target_surplus_by_product` defines `k_p`.

## Shift extension

If extension policy is enabled, each nominal production shift chooses one configured capacity tier. Effective solver windows may be split by downtime, but tier accounting is mapped back to the nominal shift by clock time.

Exact MILP v5 contains tier-selection binaries and minimizes tier cost at stage 5. Heuristic/hybrid candidates are audited by the same nominal-shift accounting function.

## Soft operational rules

- Heavy Masters: `BHRUX, BHRVX, CHSUX, DIQUX, DIOVX, CJKUX, CIOVX` under the current configuration.
- Semi-heavy Masters: `BHTUX, CIKUX, BINVX, BIRUX, CIQUX` under the current configuration.
- A second heavy Master after a previous heavy without an intervening `Master 2` creates a weighing-relief violation. A semi-heavy job does not reset that state.
- Immediate heavy-to-heavy adjacency is separately counted.
- C emergency/contamination metrics are evaluated from actual assignment decisions; BINVX-on-C is feasible only when the scenario explicitly enables it.

These are lower-priority soft terms. The solver may accept them when an earlier service/fairness/production/time component requires the trade-off.

## Exact proof semantics — MILP v5

`banbury_aps/milp_v5.py` solves the 13 policy components sequentially. After each stage is proved optimal, a tight fixing constraint is added before the next objective is solved.

The exact backend uses one shared wall-clock budget:

- `OPTIMAL_LEXICOGRAPHIC` means every stage was reached and proved optimal under the configured proof criterion.
- `LEXICOGRAPHIC_LIMIT_REACHED` means a feasible incumbent was found but the current stage was not proved before the budget/gap condition ended the exact path. Lower stages are not optimized after an unproved higher stage.
- `lexicographic_stages` reports stage status, value, MIP gap, solve time and `proven_optimal`.

Default proof-oriented configuration uses `lexicographic_mip_rel_gap: 0.0`. Approximate closure is available only through explicit opt-in; it must not be described as the same proof standard as a zero-gap solve.

## Large-instance search semantics

For instances above exact-size thresholds, the hierarchical hybrid generates multiple feasible gap-insertion candidates and ranks every completed candidate by this same v3 key.

Relocation/cross-machine local search and pair swap are also **policy-native**: candidate moves are selected directly by the lexicographic key rather than first being filtered by the historical weighted scalar. LNS destroy/repair acceptance uses the same key.

## Replanning

Replanning is not another objective or model. The caller sends the normal solver an updated scenario containing remaining demand, live availability/downtime/material state, the previous `baseline_schedule`, and `freeze_until_sec` (or explicit fixed rows). The same generator, objective policy, exact/hybrid portfolio and independent validator are used for the first plan and every replan.
