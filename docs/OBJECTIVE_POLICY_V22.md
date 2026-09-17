# Objective policy v2.2 — demand service, balance, soft constraints, and shift extension

## Purpose

This document freezes the current interpretation of the project discussion and the supplied three-page objective note before further algorithm work. It separates what is supported by the plant/project material from what is a modeling choice.

## 1. What the supplied objective note actually says

### Demand / surplus alternatives (page 1)

The note explicitly presents three alternatives:

1. penalize deviation from demand, with shortage penalized more strongly than surplus;
2. give surplus production some value until roughly two periods of coverage, then penalize it;
3. keep rewarding surplus beyond two periods to maximize Banbury utilization.

The discussion around the note raises the correct failure mode of a simple weighted reward: surplus reward for compound A must not be able to compensate a shortage of compound B.

### Balance among compounds (page 2)

The note separately calls for balancing deviation/shortage across compound types. This is not the same thing as minimizing total missing batches. A schedule with the same total shortage can still be operationally poor if one product is almost fully starved while another is nearly complete.

### Soft constraints (page 2)

The note treats some production preferences as soft constraints rather than physical impossibilities. The existing code already has examples of this idea: heavy/semi-heavy adjacency penalties and emergency-machine penalties. Physical eligibility, aging, precedence, fixed work, and calendar feasibility remain hard.

### Shift extension (page 3)

The supplied capacity table has four availability levels per shift:

- 420 min: regular production;
- 440 min: overlap;
- 460 min: cooperation;
- 480 min: overlap + cooperation.

Using a longer tier should carry a cost. The supplied file does not provide calibrated numerical costs, so the template contains relative placeholders and keeps this feature disabled by default.

## 2. Daily demand vs per-shift demand

The current scope remains **daily demand**. Choosing 440/460/480 minutes does not create a demand checkpoint at the end of each shift; it only changes available capacity.

A future per-shift demand model would require explicit intermediate due/checkpoint quantities, e.g. 20 batches by shift 1, 35 cumulative by shift 2, and 50 by end of day. That is deliberately not introduced in v2.2 because the current project discussion says to keep end-of-day demand for now.

## 3. Audit of the previous code

The previous scalar objective was useful for development but had four important semantic problems.

### 3.1 Upstream shortage could be counted multiple times

`unmet_batch` was applied to every dropped lot. In a multi-stage route, failing one final demand stream can therefore create missing Master 1, Master 2, and Final lots and count several of them in the objective. That is not the same as downstream/customer service shortage.

v2.2 defines demand-facing shortage using only the final routed stage. Direct requirements and line-rework requirements are counted directly.

### 3.2 A weighted sum can buy off shortage with lower-level terms

With one scalar sum, a sufficiently large improvement in another term can theoretically compensate one more missing batch. The project discussion explicitly identifies this risk for surplus reward.

Operational v2.2 therefore uses a strict lexicographic comparison rather than trying to tune one fragile set of weights.

### 3.3 Shortage balance was not an objective

The previous model minimized total missing work but had no explicit fairness/balance term across products.

v2.2 minimizes the **maximum normalized shortage ratio** after total service shortage is minimized. For product `p`:

`shortage_ratio[p] = missing_final_batches[p] / daily_demand[p]`

This makes a 10-batch shortage on a 20-batch demand more serious than a 10-batch shortage on a 200-batch demand when total shortage is otherwise tied.

### 3.4 Shift-extension cost was missing

The old calendar represented 420-minute normal capacity only. v2.2 can expand each regular shift to the largest allowed tier and then charge the smallest 420/440/460/480 tier actually used.

## 4. Operational objective hierarchy

For `objective_mode: hierarchical_v2`, candidate schedules are compared in this exact order:

1. **hard feasibility** — failed/fixed-invalid schedules lose before all feasible schedules;
2. **total service shortage batches** — routed Final shortage + direct/rework shortage;
3. **maximum normalized product shortage** — shortage balancing;
4. **total tardiness** — downstream timing;
5. **shift-extension tier cost**;
6. **emergency-machine usage**;
7. **heavy/semi-heavy adjacency violations**;
8. **baseline machine changes during replanning**;
9. **baseline start-time deviation**;
10. **sequence setup/cleaning time**;
11. **makespan**.

The key property is strict dominance: a later term can never compensate a worse earlier term.

## 5. Why coverage is not enabled yet

The discussion about giving a small benefit to production above demand is reasonable, but the current lot generator creates route work only to satisfy demand after inventory netting.

Simply adding extra Final lots would be physically wrong because surplus production may require additional Master 1 / Master 2 / Process Rework stages, aging, material readiness, and shared intermediate inventory. Therefore `coverage_policy.enabled: true` currently fails fast.

The correct future implementation is a **route-aware surplus layer**:

1. meet demand first;
2. only when primary shortage is zero (or under an explicitly approved rule), generate optional coverage lots;
3. generate the whole upstream chain required by those lots;
4. cap coverage by target days, expiry, storage/pallet constraints, and material availability;
5. give the coverage objective a lower lexicographic priority than shortage/fairness/tardiness.

This directly avoids the failure mode discussed in the meeting where surplus of A could compensate shortage of B.

## 6. Shared intermediate inventory

Shared usable inventory such as `BHLVX` must not be consumed according to arbitrary YAML/Python mapping order. The public operational scenario is now reordered before lot generation by:

1. larger `product_priority` first;
2. earlier due date second;
3. original input order only as the final tie-break.

This policy is deterministic and testable. It is still a planning policy rather than a proof of globally optimal inventory allocation; historical shortage data may justify a richer allocation model later.

## 7. Shift-extension policy

The scenario schema now supports:

```yaml
shift_extension_policy:
  enabled: false
  tiers:
    - {extra_sec: 0,    cost: 0.0, label: regular_420}
    - {extra_sec: 1200, cost: 1.0, label: overlap_440}
    - {extra_sec: 2400, cost: 2.0, label: cooperation_460}
    - {extra_sec: 3600, cost: 3.0, label: overlap_plus_cooperation_480}
```

The numerical costs are placeholders only. When enabled, capacity is expanded up to the maximum allowed tier, never beyond the next nominal shift start or planning horizon. The policy audit charges the smallest tier reached by scheduled work.

## 8. Exact MILP compatibility

MILP v4 still optimizes the legacy weighted scalar objective. It can be forced with `engine: milp`, but an `OPTIMAL` status then means optimal for that legacy scalar formulation, **not** optimal for `hierarchical_v2`.

For this reason operational `engine: auto` does not silently choose MILP v4 when `objective_mode: hierarchical_v2` unless `allow_legacy_exact_for_hierarchical: true` is explicitly set.

The correct exact follow-up is MILP v5 with staged lexicographic solves:

1. solve minimum service shortage;
2. constrain stage-1 optimum and minimize maximum shortage ratio;
3. constrain both and minimize tardiness;
4. continue with overtime/soft/stability/setup terms.

That will restore a meaningful exact optimality claim for the operational objective.

## 9. What this means for the simulation/RL idea

The event-driven simulation idea remains strong, especially for replanning. However the simulator/agent must use the same hard constraints and the same objective semantics defined here. Otherwise RL would only learn an inconsistent reward faster.

Recommended order:

1. freeze state/action/transition semantics;
2. reuse this objective hierarchy as the first deterministic policy/evaluator;
3. benchmark greedy/look-ahead/beam or MCTS policies;
4. only then train RL with action masking and the same simulator.

The existing MILP/hybrid solver remains useful as an oracle/benchmark for small instances and as a validation baseline for the simulator.

## 10. Current non-goals

v2.2 does **not** claim:

- per-shift demand optimization;
- route-safe surplus/coverage optimization;
- calibrated economic costs for 440/460/480 tiers;
- exact optimality under the new hierarchical policy;
- production readiness without real plant backtesting.

Those are explicit future work rather than hidden assumptions.
