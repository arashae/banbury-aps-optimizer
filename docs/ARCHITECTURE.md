# Banbury APS Architecture

This repository separates **plant truth**, **scenario state**, **objective policy**, **solver/search**, and **independent validation**. The design goal is one operational meaning across every solution method, with proof strength varying by engine rather than objective semantics silently changing.

## 1. Architectural layers

```text
Plant master data + live Scenario state
                 |
                 v
        Preflight / policy guards
                 |
                 v
  Route-safe target + shared-stock order
  shift tiers + downtime + freeze/fixed state
                 |
                 v
       Route-aware job generation
                 |
                 v
     Bounds / assignment / arc pruning
                 |
          +------+-------+
          |              |
          v              v
 Exact MILP v5      Hierarchical Hybrid
 hierarchical_v3    hierarchical_v3
  staged proofs      multi-start +
                     policy-native LS/
                     pair swap + LNS
          |              |
          +------+-------+
                 v
       Independent validator
                 |
                 v
        CSV / JSON / proof KPIs
```

A separate frozen branch of the portfolio remains available for historical reproducibility:

```text
legacy_weighted -> exact MILP v4 or legacy hybrid
```

The legacy branch is not used to claim operational-v3 optimality.

---

## 2. Code layout

### Domain and shared policy

- `banbury_aps/core.py` — domain objects, route expansion, lot splitting, processing/setup policy and generated jobs.
- `banbury_aps/preflight.py` — fail-fast master/scenario validation.
- `banbury_aps/scenario_policy.py` — route-safe production target, shared-inventory ordering and common state preparation.
- `banbury_aps/capacity_policy.py` — validated 420/440/460/480 tier contract, calendar expansion and nominal-shift usage accounting.
- `banbury_aps/preprocess.py` — downtime subtraction, freeze/baseline normalization and feasible-machine helpers.
- `banbury_aps/objective_policy.py` — authoritative demand-facing service accounting and `hierarchical_v3` comparison key.
- `banbury_aps/time_bounds.py` — safe precedence-based earliest/latest propagation.

### Exact path

- `banbury_aps/exact.py` — exact dispatcher by objective semantics.
- `banbury_aps/milp_v5.py` — staged exact hierarchical-v3 SciPy/HiGHS model.
- `banbury_aps/milp_v4.py` — frozen exact legacy-weighted benchmark.
- older `milp*.py` modules are historical/development references.

### Large-instance operational path

- `banbury_aps/heuristic.py` — precedence-aware multi-start gap-insertion constructor.
- `banbury_aps/hierarchical_search.py` — policy-native same-machine relocation, cross-machine relocation and pair swap.
- `banbury_aps/lns.py` — policy-safe related-neighborhood destroy/repair.
- `banbury_aps/local_search.py` and `swap_search.py` — legacy scalar neighborhoods retained for `legacy_weighted` compatibility and shared feasibility reconstruction.
- `optimizer.py` — auto routing, candidate portfolio, final policy audit, validation gate, CLI and output writing.

### Safety and interface

- `banbury_aps/validation.py` — independent post-solve hard-constraint audit.
- `banbury_aps/api.py` — public wrappers applying shared scenario preparation/preflight.
- `banbury_aps/__init__.py` — stable package exports.

### Benchmark/testing

- `scripts/run_solver_benchmark.py` — profile-separated legacy/v5/hybrid benchmark runner with proof ledger capture.
- `tests/` — regressions for exact routing/proofs, objective semantics, tier accounting, replanning and search behavior.
- `synthetic/` and synthetic scripts — deterministic stress/backtest framework.

---

## 3. One operational objective contract

The operational contract is `hierarchical_v3`, compared lexicographically:

1. total demand-facing shortage;
2. maximum normalized shortage;
3. negative route-safe surplus utility;
4. tardiness;
5. shift-extension cost;
6. emergency assignment;
7. C contamination;
8. weighing-relief violations;
9. heavy adjacency;
10. baseline machine changes;
11. baseline start deviation;
12. setup/cleaning;
13. makespan.

`objective_policy.py` is the external/audit implementation of this contract. MILP v5 models the same components internally. Hierarchical local search and LNS evaluate candidates with the same key.

This removes the old architectural mismatch where v4 could prove one scalar objective while operational selection used another hierarchy.

---

## 4. Exact-v5 architecture

MILP v5 reuses the sparse hard-feasibility structure of v4 but adds exact linear policy variables and solves objectives in stages.

After each stage is proved optimal, v5 adds a tight fixing constraint before exposing the next lower-priority objective. All stages share one wall-clock budget.

Status semantics:

- `OPTIMAL_LEXICOGRAPHIC` — every stage was reached and proved under configured proof criteria.
- `LEXICOGRAPHIC_LIMIT_REACHED` — valid incumbent/partial proof; lower stages after the unproved stage are not optimized.

`lexicographic_stages` is the machine-readable proof ledger.

### Service/surplus modeling

For each demanded product, v5 models shortage and surplus from the same signed Final-service balance and uses a binary service-side variable so a product cannot simultaneously report shortage and surplus. This is important because surplus utility is optimized after shortage/fairness; the formulation must preserve the true `max(0,·)` semantics rather than allowing algebraic cancellation.

### Shift tiers

Exact tier binaries and heuristic audit use the same validated tier definition from `capacity_policy.py`. Costs must be nondecreasing with extension size, and downtime-fragmented windows map back to their nominal shift.

### Weighing state

v5 propagates a binary “heavy seen since last Master 2” state along each mixer path. Heavy work sets it, Master 2 clears it, and semi-heavy/other work carries it. A heavy job entered with the state already set records one relief violation.

---

## 5. Large-instance architecture

The constructive scheduler remains optimized for fast feasibility: fixed rows first, predecessor-ready jobs, feasible holes on eligible machines, and controlled randomized diversification.

The completed schedules are then compared by the full v3 policy key.

Unlike the pre-v5 path, relocation/cross-machine and pair-swap candidate **selection itself** is now policy-native. A move that improves an earlier operational component is not discarded merely because a historical scalar diagnostic worsens.

LNS fixes the incumbent complement, destroys a related movable neighborhood, repairs it through the same feasibility-aware constructor, and accepts only a non-worse v3 key.

---

## 6. Auto routing

`solve_auto(...)` estimates generated jobs and directed sequencing scale.

- hierarchical + below exact thresholds -> MILP v5;
- hierarchical + above thresholds -> hierarchical hybrid;
- legacy weighted + below thresholds -> MILP v4;
- legacy weighted + above thresholds -> legacy hybrid.

This is a solver-selection decision, not an objective-policy decision.

---

## 7. Scenario-preparation boundary

The same preparation path is used for first planning and replanning:

1. preserve customer demand and optionally build a finite route-safe surplus target;
2. deterministically order shared-inventory consumers;
3. validate/expand shift-extension tiers;
4. subtract downtime;
5. merge baseline/freeze and explicit fixed state;
6. generate jobs and precedence.

A current safety guard requires route-safe surplus policy to use `allow_unmet: true`; otherwise expanded surplus lots would be interpreted by the present generator as hard mandatory demand. The system fails fast instead of silently changing policy meaning.

---

## 8. Replanning architecture

Replanning remains a state update, not a second model:

- previous plan -> `baseline_schedule`;
- near-term commitments -> `freeze_until_sec` / fixed jobs;
- completed/WIP and remaining demand/inventory updated;
- downtime/material releases updated;
- same preparation, solver portfolio and validator called again.

Frozen commitments are hard. Stability metrics for movable work are lower-priority operational objectives.

---

## 9. Independent validation boundary

The validator is deliberately separate from solver/search code and checks generated-job accounting, eligibility, duration/lot limits, effective calendars, overlap/setup, release, route precedence/aging/special spacing and fixed/frozen identity/machine/start preservation.

A solver `success=True` is not sufficient for publication. `solve_auto` converts the public result to `VALIDATION_FAILED` when hard validator errors remain.

---

## 10. Reproducibility boundary

Frozen example scenarios remain `legacy_weighted` where needed to preserve historical v4 comparisons. Operational-v5 experiments override objective mode via explicit benchmark profiles rather than silently rewriting the frozen fixtures.

Benchmark profiles separate:

- `legacy_exact`;
- `legacy_hybrid`;
- `hierarchical_exact`;
- `hierarchical_auto`;
- forced-hybrid `hierarchical_base`;
- forced-hybrid `hierarchical_lns`.

Engine-native scalar values are never compared across objective modes.

---

## 11. Design principles

- **One plant/state semantics** across engines.
- **One operational objective contract** across exact and large-search paths.
- **Proof status is explicit**; time-limited incumbents are not mislabeled optimal.
- **Plant policy outside solver internals** where practical.
- **No silent unsafe target expansion**.
- **Service before secondary optimization**.
- **Independent validation before release**.
- **Frozen legacy behavior for reproducibility, not as current policy**.
- **Future simulator reuse** through shared eligibility/duration/setup/objective/validator layers.

---

## 12. Future event-driven decision engine

The intended simulator/agent extension remains:

```text
State -> Feasible Action Generator -> Policy/Agent -> Transition -> Next Event
```

State can contain mixer status, WIP, aging inventory, remaining shift capacity, demand, material readiness, downtime and commitments. Candidate policies — deterministic dispatch, beam/look-ahead, rollout/MCTS, RL with action masking or hybrid learning/search — should all be evaluated by the same operational objective and independent validator rather than reimplementing plant rules.
