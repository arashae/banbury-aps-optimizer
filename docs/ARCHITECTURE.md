# Banbury APS Architecture

This repository separates **plant truth**, **scenario state**, **optimization/search**, and **independent validation**. The goal is to make every operational assumption visible and replaceable without hiding policy inside a solver.

## 1. Architectural layers

```text
Plant master data + Scenario state
              |
              v
      Preflight validation
              |
              v
  Calendar / freeze preprocessing
              |
              v
 Route expansion + inventory netting
              |
              v
      Generated priorities/jobs
              |
       +------+-------+
       |              |
       v              v
 Exact MILP v4   Operational Hybrid
 legacy weighted  hierarchical_v2
       |              |
       +------+-------+
              v
     Independent validator
              |
              v
       CSV / JSON / KPIs
```

The same generated jobs and plant-policy helpers are used across solver paths. Exact and heuristic engines are therefore alternatives for solving/constructing schedules, not separate plant models.

---

## 2. Code layout

### Domain and policy

- `banbury_aps/core.py` — domain objects, route expansion, lot splitting, processing/setup policy and base job generation.
- `banbury_aps/preflight.py` — fail-fast validation of master/scenario data.
- `banbury_aps/preprocess.py` — downtime subtraction, freeze/baseline normalization, feasible-machine helpers.
- `banbury_aps/scenario_policy.py` — operational scenario preparation including shared-inventory ordering and shift-extension policy.
- `banbury_aps/objective_policy.py` — demand-facing shortage accounting, shortage-balance metrics and lexicographic operational objective.
- `banbury_aps/capacity_policy.py` — 420/440/460/480 capacity-tier expansion and usage accounting.

### Exact path

- `banbury_aps/exact.py` — public exact-engine wrapper.
- `banbury_aps/milp_v4.py` — current sparse SciPy/HiGHS exact formulation.
- `banbury_aps/time_bounds.py` — safe precedence-based earliest/latest bound propagation used to prune impossible MILP choices.
- older `milp*.py` modules remain historical/development references and are not the authoritative exact backend.

### Large-instance operational path

- `banbury_aps/heuristic.py` — precedence-aware multi-start gap-insertion constructor.
- `banbury_aps/local_search.py` — constraint-guided insertion/relocation improvement.
- `banbury_aps/swap_search.py` — pair-swap neighborhood.
- `optimizer.py` — engine selection, hierarchical candidate comparison, CLI and output writing.

### Safety and interface

- `banbury_aps/validation.py` — independent post-solve constraint audit.
- `banbury_aps/api.py` — public wrappers that apply preflight and scenario-policy preprocessing consistently.
- `banbury_aps/__init__.py` — stable package exports.

### Data/testing

- `plant.yaml` — slow-changing plant master/policy.
- `scenario_template.yaml` — editable operational scenario contract.
- `examples/` — frozen benchmark scenarios.
- `scripts/generate_synthetic_suite.py` — deterministic synthetic scenario generator.
- `scripts/run_synthetic_backtest.py` — replay/backtest runner.
- `tests/` — regression tests.
- `synthetic/` — frozen synthetic manifests/representative scenarios/reference results.

---

## 3. Configuration boundary

The architecture intentionally separates:

### `plant.yaml`
Technical rules that should change rarely:

- routes;
- compound/mixer processing times;
- aging;
- machine eligibility;
- priority-size rules;
- cleaning/setup rules;
- rework rules;
- documented soft preferences.

### Scenario YAML
State that can change every planning run:

- demand/due;
- usable inventory;
- material release;
- downtime;
- current baseline/freeze;
- emergency switches;
- product priority;
- objective mode;
- optional capacity-extension policy;
- solver/search controls.

This boundary is essential for auditability: changing today's demand must not mutate plant physics, and correcting a plant rule must not require rewriting solver code.

---

## 4. Operational objective architecture

The project now distinguishes two objective layers.

### Operational `hierarchical_v2`

Candidate schedules are compared by a lexicographic tuple whose top levels are demand shortage and shortage balance. Lower-level KPIs cannot compensate for worse service.

This policy lives outside the exact MILP so it can also evaluate heuristic/local-search/simulator solutions consistently.

### Exact `legacy_weighted`

MILP v4 retains the historical weighted scalar objective for reproducible exact benchmarking. `OPTIMAL` applies to that formulation only.

This deliberate separation prevents an exact-solver status from being misinterpreted as proof for a different operational objective.

---

## 5. Shared inventory preprocessing

Shared intermediate inventory is allocated before route expansion using operational ordering:

1. `product_priority` descending;
2. due time ascending;
3. original input order.

The reason for doing this before `generate_jobs` is that the generated upstream workload itself depends on which product consumed the shared stock.

---

## 6. Calendar architecture

Nominal shifts first pass through `capacity_policy.py` expansion (if enabled), then downtime subtraction. The resulting effective windows are the only windows seen by job generation/solver/validator.

This makes lot-size derivation, solver capacity and validation use the same calendar semantics.

---

## 7. Replanning architecture

Replanning is modeled as a state update, not a separate scheduling problem:

- previous schedule becomes `baseline_schedule`;
- near-term committed work becomes frozen using `freeze_until_sec`;
- started/non-movable work can be explicitly fixed;
- capacity/material state is updated;
- only flexible future work is rescheduled.

This design is intentionally compatible with a future event-driven simulator: the simulator will update system state at events while the same policy/eligibility/validator modules remain reusable.

---

## 8. Search architecture

Large cases use three layers:

1. multi-start feasible construction;
2. insertion/relocation local search;
3. pair-swap improvement.

For `hierarchical_v2`, alternative incumbents are evaluated with the strict policy key. Local improvement is never allowed to worsen an earlier service criterion merely to improve setup/makespan.

---

## 9. Validation boundary

The validator is intentionally independent of search logic. A bug in a constructor should therefore be detectable by a separate implementation of operational checks.

The validator is a release gate, not a diagnostic convenience. Any `valid: false` schedule is non-releasable.

---

## 10. Design principles

- **Plant policy outside solver internals** where practical.
- **One scenario semantics** across exact, heuristic, local search and validation.
- **No silent data assumptions**: provisional values are documented.
- **Service before secondary optimization**.
- **Validation independent of construction**.
- **Fast feasible replanning before expensive proof** for large operational cases.
- **Reproducibility**: benchmark scenarios freeze objective mode and seed-sensitive settings.
- **Explicit model boundaries**: unsupported coverage/surplus is rejected rather than approximated incorrectly.
- **Future simulator reuse**: state/action logic should call existing eligibility, duration, setup and validation layers rather than reimplement plant rules.

---

## 11. Future architecture: event-driven decision engine

Planned extension:

```text
State -> Feasible Action Generator -> Policy/Agent -> Transition -> Next Event
```

State should contain mixer status, WIP, aging inventory, remaining shift capacity, demand, material readiness, downtime and frozen commitments.

Actions should be masked by plant constraints and represented approximately as `(mixer, compound/priority, batch_count)` plus explicit wait/capacity-extension actions when appropriate.

Candidate policies can then be compared under the same objective/validator:

- deterministic KPI/dispatch policy;
- look-ahead/beam search;
- rollout/MCTS;
- RL with action masking;
- hybrid search/learning.

The simulator is an extension of the current architecture, not a replacement for the plant model.