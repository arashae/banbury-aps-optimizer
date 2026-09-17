# Objective Policy v2.2 — Demand Service, Fairness and Operational Priorities

This document records the objective-function decisions derived from the supplied objective note and project discussion, and explains how they map into the current codebase.

The key design decision is that operational planning uses a **strict lexicographic hierarchy**, not one fragile weighted sum.

---

## 1. Why the objective was changed

The project discussion raised two concrete risks:

1. rewarding surplus production could compensate shortage on another compound if both are placed in one scalar objective;
2. counting all missing route stages can count one downstream shortage several times.

Both are real modeling problems. v2.2 addresses them structurally rather than by guessing larger/smaller coefficients.

---

## 2. Source alternatives for production vs demand

The supplied objective note considers three broad alternatives:

### A — deviation around demand

Penalize deviation from demand, with shortage more costly than surplus.

### B — useful surplus up to target coverage

Give a smaller positive value to production above demand until approximately two coverage periods, then penalize or stop rewarding further surplus.

### C — keep rewarding surplus

Continue giving utility beyond the coverage target to encourage maximum Banbury utilization.

The current implementation does **not** copy any of these graphs literally as one scalar reward. Instead it separates service from lower-level objectives so the undesirable cross-compensation cannot occur.

---

## 3. Current operational hierarchy

For two candidate schedules, compare this tuple from left to right:

1. hard feasibility/fixed-job failure;
2. total demand-facing shortage batches;
3. maximum normalized product shortage;
4. total tardiness;
5. shift-extension tier cost;
6. emergency-routing usage;
7. heavy/semi-heavy undesirable adjacency;
8. baseline machine changes;
9. baseline start-time deviation;
10. setup/cleaning seconds;
11. makespan.

As soon as candidates differ at an earlier level, later levels are irrelevant.

Therefore one fewer shortage batch always beats any setup/makespan improvement that leaves an additional shortage batch.

---

## 4. Demand-facing shortage

For a routed product, customer/downstream service is measured at its **Final stage only**.

Example route:

`Master1 -> Master2 -> Final`

If 10 Final batches cannot be produced, the operational shortage is not automatically counted as 30 because upstream jobs are also absent.

Direct requirements and independent rework requirements count directly.

Implementation: `banbury_aps/objective_policy.py`.

---

## 5. Shortage balance

The proposal/discussion includes the idea of balancing deviations among compounds.

Current transparent definition:

`shortage_ratio_p = missing_final_p / demand_p`

and the policy minimizes:

`max_p shortage_ratio_p`

before moving to tardiness or lower-level efficiency objectives.

This normalization is important because a shortage of 10 batches on demand 20 is not equivalent to a shortage of 10 on demand 200.

This fairness definition is configurable conceptually and should be validated with planners using historical downstream impact.

---

## 6. Daily demand vs demand per shift

The current scope is **daily/end-of-day demand**.

The existence of 420/440/460/480-minute shift-capacity choices does not mean the model is planning against a separate demand target at the end of every shift.

Per-shift demand would require explicit shift-boundary quantities/due checkpoints and remains a future extension.

---

## 7. Shift-extension cost

The supplied note identifies four available-time levels:

- 420 minutes — regular production;
- 440 — overlap;
- 460 — cooperation;
- 480 — overlap + cooperation.

The current optional policy expands capacity to the maximum allowed tier and then charges the **smallest tier actually used**.

### Downtime-split correction

Downtime may split one nominal shift into multiple solver-facing effective windows, changing `shift_index`. Therefore v2.2 does not use the effective index as if it were the nominal shift index.

Scheduled rows are mapped back to the nominal shift by clock time before extension cost is calculated. This behavior has a dedicated regression test.

Numerical tier costs in the template are relative placeholders until operations supplies/calibrates meaningful values.

---

## 8. Hard vs soft constraints

The source discussion explicitly considers making some preferences soft.

The repository separates:

### Hard constraints

Must never be violated, for example:

- confirmed machine ineligibility;
- no overlap on one mixer;
- aging/precedence;
- fixed/frozen commitments;
- calendar/downtime containment.

### Emergency/soft-high rules

Technically possible but strongly undesirable unless necessary, for example enabled emergency machine routing.

### Soft preferences

Operational preferences such as avoiding certain heavy/semi-heavy consecutive sequences.

This classification is preferable to pretending every rule has the same logical status.

---

## 9. Coverage / surplus

The discussion about a small benefit for surplus up to roughly two coverage periods is reasonable, but it is **not route-safe yet**.

Simply adding extra Final jobs would ignore whether upstream Master stages, aging, materials, inventory, storage/pallet and expiry are consistent.

Therefore:

`coverage_policy.enabled: true`

currently fails fast.

The intended future policy is:

1. minimize demand shortage;
2. balance shortage;
3. minimize tardiness/operational penalties;
4. only then improve coverage toward a target;
5. no unlimited reward above the target unless plant policy explicitly requires it.

---

## 10. Shared inventory and objective interaction

Shared intermediate stock can change which upstream jobs even need to be generated. Therefore scarce shared inventory is allocated before job generation using:

1. `product_priority` descending;
2. due time ascending;
3. original input order.

This is a pre-solve policy. It should eventually be compared with a fully optimized shared-inventory allocation model if historical data shows material value.

---

## 11. Hierarchical multi-start semantics

A subtle issue existed when reusing the old multi-start heuristic: internally it picked the best restart using the legacy scalar score. That could discard a restart with better shortage/fairness before the new hierarchy saw it.

v2.2 fixes this:

- each constructive restart is run as an independent candidate;
- every candidate is directly annotated with the hierarchical key;
- the operational layer selects the best candidate;
- local search/pair swap are accepted only when the key does not worsen.

This ensures the new business semantics govern candidate selection, not only final reporting.

---

## 12. Exact MILP relationship

MILP v4 still optimizes the historical weighted scalar objective.

Therefore:

- `OPTIMAL` = exact proof for `legacy_weighted`;
- it is **not** an exact proof for `hierarchical_v2`.

Operational `auto` therefore routes hierarchical planning through the hierarchical hybrid unless explicitly overridden.

The correct exact next step is staged lexicographic MILP v5:

1. solve minimum shortage;
2. fix that optimum;
3. solve fairness;
4. fix it;
5. continue through tardiness and lower levels.

---

## 13. What should be calibrated with real data

The following are policy choices requiring historical/planner validation:

- fairness metric (`max shortage ratio` vs alternatives);
- product/service-class priority;
- overtime tier costs;
- emergency-routing penalty ordering;
- heavy-adjacency preference strength;
- schedule-stability priority;
- coverage target and marginal utility when implemented.

These should not be treated as scientific constants.

---

## 14. Acceptance criteria for this objective

Before production deployment, historical/shadow replay should confirm:

- lower-level efficiency never intentionally worsens higher-priority shortage;
- shortages are distributed in a planner-acceptable way;
- overtime is used only when it improves higher-level service enough under the agreed hierarchy;
- emergency routing occurs only under accepted conditions;
- replanning changes are operationally stable;
- coverage policy, once added, never masks unmet required demand.

See `MODEL.md`, `MODEL_FA.md`, `VALIDATION.md` and `DEPLOYMENT_CHECKLIST.md` for the surrounding model/release semantics.