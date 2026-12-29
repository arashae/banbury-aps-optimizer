# Objective Policy v3 — Service, Balanced Shortage and Useful Capacity

> The filename `OBJECTIVE_POLICY_V22.md` is retained for link compatibility. This document describes the current `hierarchical_v3` policy.

## 1. Lexicographic operational key

Every validated successful schedule is compared by one strict key, smaller better:

1. total customer-facing shortage;
2. maximum normalized shortage across demanded products;
3. negative route-safe production utility;
4. total tardiness;
5. shift-extension tier cost;
6. emergency-assignment batches;
7. C-contamination batches;
8. weighing-relief violations;
9. heavy-heavy adjacency;
10. baseline machine changes;
11. baseline start-time deviation;
12. sequence-dependent setup/cleaning;
13. makespan.

A later component can never compensate a worse earlier one. Exact v5, hierarchical candidate ranking, policy-native local/pair search, LNS acceptance and independent policy audit all use this ordering.

## 2. Customer service in final-equivalent units

For demanded product `p`:

- `d_p` — promised customer demand;
- `I_p` — usable Final inventory actually allocated to `p` during canonical job generation, in product-equivalent units;
- `Q_p` — scheduled Final output converted to product-equivalent units using the Final-stage coefficient.

```text
short_p   = max(0, d_p - I_p - Q_p)
surplus_p = max(0, I_p + Q_p - d_p)
```

Total service shortage is routed Final shortage plus missed direct and line-rework requirements. Missing upstream route stages are not counted again as customer shortage.

### Shared Final inventory

A physical Final stock pool is consumed only once during route generation. Product-specific allocated stock is reconstructed from the canonical generated job universe, so shared positive Final inventory is not credited to every product using that Final.

### Route coefficients

`route_stage_coefficients[p][c]` is physical stage-compound batches per one final-equivalent product batch. If the Final coefficient is `gamma_pF`, a scheduled Final lot of `q` physical batches contributes:

```text
q / gamma_pF
```

product-equivalent batches.

This conversion is now native in:

- exact-v5 shortage/surplus constraints;
- heuristic service-critical lot selection;
- independent policy audit.

## 3. Shortage fairness

```text
ratio_p = short_p / max(1,d_p)
fairness_loss = max_p ratio_p
```

After total shortage is protected, the policy minimizes the worst normalized product shortage.

## 4. Piecewise-linear production utility

For surplus `s_p`, approved target `k_p`, and `0 <= beta <= alpha`:

```text
U_p = alpha * min(s_p,k_p)
      + beta * max(0,s_p-k_p)
U = sum_p U_p
```

The objective minimizes `-U` only after shortage/fairness are fixed. Demand service is not mixed into production utility.

## 5. Route-safe optional production

When `production_utility_policy.enabled` is true:

- original promised demand is retained in `_service_demand_by_product`;
- only the finite production target is expanded;
- normal route generation creates the complete upstream route, lot splitting, aging and precedence for optional surplus.

Current contract requires `allow_unmet: true` so expanded capacity-fill lots stay optional.

## 6. Shift extension

Each nominal shift may choose one configured extension tier. Downtime can split a nominal shift into several effective windows, but usage/cost is mapped back to the nominal shift.

Tier definitions require a zero-cost regular tier, finite/nonnegative values, increasing unique extension sizes and nondecreasing costs.

## 7. Emergency/contamination policy

Lower-priority metrics include authorized emergency assignments and configured contamination-sensitive work on C. They are soft objective terms only when the corresponding emergency route is technically authorized.

## 8. Heavy/Master-2 policy caveat

Current v3 implementation contains:

- a stateful Heavy-since-last-Master-2 relief metric;
- a separate immediate heavy-heavy adjacency metric.

Historical supplied source wording is mixer-A-specific and includes semi-heavy language. Exact machine scope and semi-heavy participation remain unresolved plant facts (issue #7 / `DATA_ISSUES.md`). Restricted `weighing_policy_machines` configuration is therefore rejected rather than silently ignored.

## 9. Tardiness and hard due dates

Soft due dates are optimized at stage 4.

With `hard_due_dates: true`, due becomes a feasibility constraint. Exact MILP enforces it; explicit heuristic/hybrid/local hard-due entry points fail fast; `engine: auto` forces exact.

## 10. Stability

After higher-priority service/time/policy stages, replanning penalizes:

- baseline machine changes;
- absolute baseline start-time deviation.

Frozen work is hard-fixed rather than merely penalized.

## 11. Exact proof semantics

MILP v5 solves the 13 objective levels sequentially. A lower level is exposed only after the higher level closes under the configured proof contract. Closed higher stages are fixed with an absolute numerical tolerance.

Public labels:

- `OPTIMAL_LEXICOGRAPHIC` — all stages satisfy exact proof criteria;
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` — all stages closed only under explicitly permitted approximate criteria;
- `LEXICOGRAPHIC_LIMIT_REACHED` — valid incumbent/partial proof, no lower-stage optimization after the unclosed stage.

Approximate permission does not downgrade a genuinely exact zero-gap closure.

## 12. Large-instance search semantics

The hierarchical hybrid evaluates completed successful candidates with this same v3 key. Policy-native relocation/cross-machine moves, pair swaps and LNS acceptance use the same ordering.

The portfolio uses a shared phase-admission wall budget. A phase already admitted finishes atomically; preemptive interruption inside a running neighborhood is future work.

## 13. Release boundary

A solver objective is not a release certificate. Every solver-success plan must pass independent validation. Failed solver results retain their original status rather than being masked by post-validation.

## 14. What is not yet a plant fact

The objective ordering is implemented, but parameter values and some soft-rule semantics still require plant calibration/confirmation, especially:

- extension tier costs;
- product priority/surplus targets;
- Heavy/Master-2 scope;
- emergency/contamination policy interpretation.

Historical/synthetic results must not be presented as current factory savings without real replay/shadow evidence.