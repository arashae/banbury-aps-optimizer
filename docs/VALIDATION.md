# Validation Strategy and Acceptance Gates

Validation is treated as a separate engineering problem from optimization. A solver status alone is never sufficient to release a schedule.

The project uses four validation layers:

1. **input/preflight validation**;
2. **unit/regression tests**;
3. **independent post-solve schedule validation**;
4. **historical/shadow operational validation**.

---

## 1. Input/preflight validation

Before optimization, the public API checks scenario/master consistency. Examples include:

- unknown products/compounds;
- malformed/overlapping availability windows;
- invalid fixed-job specifications;
- unsupported policy combinations;
- invalid coverage-policy activation;
- basic range/type checks.

Failing early is preferable to returning a mathematically valid answer to a malformed plant state.

---

## 2. Automated regression suite

The branch currently contains **29 regression tests** spanning:

- small exact solve behavior;
- large stress feasibility;
- local-search non-degradation/improvement;
- pair-swap improvement;
- lot-size/special spacing;
- machine eligibility;
- gap insertion around frozen jobs;
- machine downtime;
- baseline/freeze preservation;
- exact downtime/freeze behavior;
- preflight rejection cases;
- shared intermediate inventory ordering;
- precedence-bound propagation;
- deterministic synthetic generation;
- generated-scenario solve/validation;
- operational objective/service-shortage accounting;
- shortage hierarchy semantics;
- shift-extension tier accounting;
- nominal-shift tier accounting after downtime splits;
- direct hierarchical evaluation of every constructive restart;
- coverage-policy fail-fast behavior.

Run locally:

```bash
python -m pip install -r requirements-dev.txt
pytest -q
```

### CI caveat

The private GitHub hosted runner has repeatedly returned failed jobs with `steps=null`, meaning no visible workflow step was allocated/executed. Therefore repository documentation must not claim a current `29/29 CI pass` unless a normal trusted runner actually executes pytest.

A CI-infrastructure failure is different from a test failure, but it is still a release risk that must be visible.

---

## 3. Independent schedule validator

`validate_result(...)` checks the returned schedule independently of the construction/optimization logic.

The validator checks at least:

### Demand/accounting
- requested work;
- scheduled work;
- unscheduled work;
- lot quantities and duplicate/missing IDs.

### Machine policy
- machine eligibility;
- emergency-routing policy;
- processing duration consistency.

### Calendar/capacity
- effective shift containment;
- downtime exclusion;
- machine overlap;
- required setup/separation between consecutive priorities.

### Technology flow
- route predecessor presence when downstream work is scheduled;
- precedence order;
- aging lag;
- special 120-minute spacing.

### Lot policy
- configured maximum priority size;
- special Final lot caps;
- line-rework lot cap.

### Replanning
- fixed/frozen job machine;
- fixed/frozen start time;
- no displacement of committed work.

A result with validator errors is **invalid**, even when the underlying solver reported success.

---

## 4. Objective-policy validation

For `hierarchical_v2`, correctness is not only feasibility. We also regression-test objective semantics.

Key requirements:

- upstream missing Master priorities must not double-count one downstream product shortage;
- total demand-facing shortage must dominate all lower-level KPIs;
- shortage fairness is based on normalized product shortage;
- lower setup/makespan cannot compensate for worse demand service;
- every constructive restart is compared by the hierarchical key before legacy scalar pruning can discard it;
- shift-extension cost is calculated from the smallest used tier;
- downtime-split effective windows map back to the correct nominal shift for tier costing;
- unsupported surplus/coverage policy must fail rather than silently approximate.

These tests are critical because a perfectly feasible schedule can still optimize the wrong business objective.

---

## 5. Benchmark validation

Two frozen hand-written benchmark families are kept intentionally:

### Small exact benchmark
- objective mode: `legacy_weighted`;
- used to validate the exact MILP path and historical exact reference;
- exact status must not be extrapolated to hierarchical_v2.

### Large stress benchmark
- objective mode frozen to `legacy_weighted` for reproducibility of prior search/local-search comparisons;
- validates large-instance feasibility, sequencing rules and post-optimization behavior;
- not a factory-performance claim.

Synthetic benchmarks are documented separately in `SYNTHETIC_BACKTESTING.md`.

---

## 6. Synthetic stress validation

The deterministic synthetic suite uses seed `1405` and cycles through:

- normal load;
- peak demand;
- downtime;
- tight due dates;
- shared-inventory competition;
- material-release delay.

Every seventh scenario can also be replayed as a disruption/replanning case.

Synthetic data are useful for regression, edge-condition coverage, reproducibility, performance profiling and deliberate failure injection. They are **not evidence of real plant savings**.

---

## 7. Deliberate negative tests

Production validation must include scenarios that are supposed to fail or leave unmet work.

Examples:

- no eligible mixer for a mandatory compound;
- fixed job inside downtime;
- material release after all feasible capacity;
- horizon too short for aging;
- impossible frozen sequence;
- excessive demand;
- no capacity without overtime extension;
- coverage enabled before route-safe coverage generation exists.

A model that only succeeds on easy scenarios is not validated.

---

## 8. Historical replay protocol

Before production use, replay at least 4–8 weeks of historical operation with frozen input snapshots.

For each day compare model vs actual/planner plan on:

- demand service level;
- total shortage;
- maximum product shortage ratio;
- tardiness / downstream starvation risk;
- setup/cleaning time;
- undesirable heavy adjacency;
- emergency routing;
- shift extension/overtime tier;
- mixer utilization;
- makespan where relevant;
- baseline changes during replanning;
- solve time / time to first feasible plan;
- planner override count and reason.

Do not aggregate away per-product failures. A good global service percentage can hide one badly underserved compound.

---

## 9. Replanning acceptance

For every disruption replay:

- all frozen jobs must remain identical;
- in-progress work must not be rescheduled as if it were free;
- no job may overlap newly injected downtime;
- precedence/aging must remain valid;
- mandatory/fixed work may not disappear silently;
- changed jobs and start-time deviations should be reported.

The archived compatibility runner's old freeze failure is preserved as a negative-control example in the synthetic documentation.

---

## 10. Performance validation

Measure on target hardware, not only development machines.

Record preprocessing time, time to first feasible schedule, total solve/search time, exact MILP gap when applicable, generated jobs, feasible assignments, sequence alternatives, local-search evaluations and accepted moves.

Operational SLA should be agreed for normal, peak and disruption cases.

---

## 11. Production release gates

A model version can be considered for operational release only when:

1. P0 master-data conflicts are resolved or formally accepted;
2. the regression suite passes on a trusted runner;
3. validator errors are zero on all released schedules;
4. historical replay is completed;
5. disruption/replanning acceptance is passed;
6. objective-policy behavior is reviewed with planners;
7. shift-extension/soft-constraint costs are calibrated or explicitly marked relative;
8. runtime meets the target-machine SLA;
9. shadow planning is completed;
10. manual rollback/override process exists.

See `DEPLOYMENT_CHECKLIST.md` for the operational sign-off checklist.