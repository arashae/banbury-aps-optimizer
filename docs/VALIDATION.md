# Validation Strategy and Acceptance Gates

Validation is treated as a separate engineering problem from optimization. A solver status alone is never sufficient to release a schedule.

The project uses four validation layers:

1. **input/preflight validation**;
2. **unit/regression tests**;
3. **independent post-solve schedule validation**;
4. **historical/shadow operational validation**.

The current audit/remediation ledger is `AUDIT_PROGRESS_2026_09_22_FA.md`.

---

## 1. Input/preflight validation

Before optimization, the public API checks scenario/master consistency. The current preflight is deliberately defensive and rejects malformed data before model construction rather than depending on solver behavior.

Checks include, among others:

- unknown products, compounds and machines;
- references to compounds outside a configured route;
- unknown machine references in shifts, downtime and eligibility/rule maps;
- malformed, negative or overlapping availability windows;
- invalid fixed/frozen-job specifications;
- invalid batch/lot limits;
- non-integer batch quantities where the model requires batch counts;
- non-finite values such as `NaN`/`Inf` in time, priority, coefficient or solver-control fields;
- invalid route-stage coefficients;
- invalid objective/policy ranges;
- unsupported policy combinations.

Scenario preparation is also revalidated when called on an already-prepared scenario. Mutating service demand and expanded production target independently is rejected rather than silently trusted.

Failing early is preferable to returning a mathematically valid answer to a malformed plant state.

---

## 2. Automated regression suite

The suite spans core scheduling, exact/hybrid dispatch, objective/proof semantics, replanning, inventory allocation, input hardening, output mutation tests, pair/local/LNS search, time bounds, synthetic generation and benchmark/reporting behavior.

Important recent regression categories include:

- exact hard-due routing and feasibility;
- malformed/non-finite output mutation rejection;
- duplicate scheduled/unscheduled coverage;
- canonical output identity/KPI fields;
- malformed scenario-policy and shift-tier values;
- cross-reference/finite-range preflight validation;
- canonical service accounting for shared Final inventory and Final-stage coefficients;
- solver-status preservation when a solve itself fails;
- single-validation benchmark timing;
- exact proof retained when approximate closure was merely permitted but not used.

Run locally:

```bash
python -m pip install -r requirements-dev.txt
pytest -q
```

### Test-count rule

Do **not** maintain a static "N/N tests passed" number in this document unless it comes from an actually executed run at the referenced commit. The suite evolves frequently and a file-count or historical pass count is not current execution evidence.

### CI caveat

At the 2026-09-22 audit snapshot, the latest observed private GitHub Actions job on the branch failed before a runner/step was allocated: `steps=[]`, `runner_id=0`, with no pytest log. This is an infrastructure failure, not evidence that pytest failed, but it is also not evidence that pytest passed.

No current full-suite pass should be claimed until the suite actually executes on a trusted runner and the commit/result are recorded.

---

## 3. Independent schedule validator

`validate_result(...)` reconstructs the canonical job universe and checks the returned schedule independently of construction/search logic.

The validator is intentionally defensive: malformed rows are reported as validation errors instead of causing the validator itself to crash.

### Output structure and identity

It checks:

- scheduled/unscheduled rows are mappings;
- non-empty job IDs;
- duplicate scheduled job IDs;
- duplicate unscheduled job IDs;
- no job appears in both scheduled and unscheduled sets;
- every generated job is covered exactly once unless the result itself is a failed diagnostic;
- no unknown output job ID;
- canonical compound/product/stage/quantity identity;
- optional type/source identity when emitted.

For unscheduled rows, legacy/minimal output shape remains accepted where fields such as `stage` were never part of that row schema; if such an optional identity field is emitted, it must be correct.

### Numeric integrity

Scheduled numerical fields must be finite and internally consistent. The validator checks, where applicable:

- `start_sec` and `end_sec`;
- `duration_sec` against both `end-start` and canonical machine duration;
- `ready_after_age_sec`;
- `due_sec`;
- `tardiness_sec`;
- `shift_index`;
- integer-like batch quantities.

`NaN` and `Inf` cannot pass by exploiting comparison semantics.

### Demand/accounting

It checks:

- generated requested work;
- scheduled work;
- explicitly unscheduled work;
- batch accounting across the canonical job universe;
- mandatory jobs are not silently placed in the unscheduled set.

Business-level service shortage is separately audited by the canonical hierarchical objective/service-accounting layer; the validator's batch accounting is job-universe conservation, not a replacement for product-level service metrics.

### Machine policy

It checks:

- machine eligibility under the same emergency/configuration switches;
- canonical processing duration;
- lot-size/priority limits.

### Calendar/capacity

It checks:

- effective shift/window containment;
- downtime exclusion through the effective calendar;
- sequence-dependent setup/separation between consecutive jobs on the same machine;
- no invalid machine overlap implied by those ordered timing/setup constraints.

### Technology flow

It checks:

- downstream work cannot exist without its generated predecessor;
- precedence order;
- aging/spacing lag;
- configured special same-compound spacing.

### Due dates

For soft due dates, reported tardiness must agree with canonical completion-after-aging timing.

If `hard_due_dates: true`, the independent validator also checks:

```text
end_sec + age_after_sec <= due_sec
```

Current public solver contract routes hard-due scenarios to exact MILP; explicit heuristic/hybrid hard-due entry points fail fast until native heuristic due-bound enforcement is implemented.

### Replanning/frozen work

It checks:

- every referenced frozen job still exists in the generated universe;
- frozen jobs remain scheduled;
- frozen mixer and start time;
- configured frozen identity fields such as product/compound/stage/quantity/end/duration.

---

## 4. Solver status and release semantics

`solve_auto(...)` embeds the validator result in `result.kpis["validation"]`.

Two cases are intentionally different:

1. **Solver returned a successful candidate, validator rejects it:**
   - `success` becomes `False`;
   - status becomes `VALIDATION_FAILED`;
   - the candidate is not release eligible.

2. **Solver itself did not return a successful incumbent:**
   - original solver status (`INFEASIBLE`, limit/error status, etc.) is preserved;
   - validator output is diagnostic only;
   - the failed/empty result is not assigned a fabricated hierarchical policy key.

`release_eligible` therefore requires both solver success and validator validity.

---

## 5. Objective-policy validation

For `hierarchical_v3`, correctness is not only feasibility. Regression tests also protect business-objective semantics.

Key requirements include:

- upstream missing Master jobs must not double-count one downstream product shortage;
- total customer-facing shortage dominates every lower-level KPI;
- shortage fairness is based on normalized product shortage;
- setup/makespan improvements cannot compensate for worse service;
- every completed constructive restart is compared by the hierarchical key rather than being pre-pruned by the legacy weighted scalar;
- shift-extension cost is calculated from the smallest used nominal tier;
- downtime-split effective windows map back to the correct nominal shift for tier costing;
- direct/rework shortage uses canonical job quantities, not mutable output payloads;
- shared Final inventory is not double-credited by the independent policy audit;
- Final-stage route coefficients are converted to customer-equivalent output by the independent policy audit.

### Current service-accounting solver guard

The independent policy audit already handles shared positive Final inventory and non-unit Final-stage coefficients correctly. Native exact-v5 and heuristic service balance/search do not yet implement those two edge domains consistently, so public solve entry points currently **fail fast** for them. This is safer than allowing the solver and audit to optimize different service definitions.

The guard may be removed only after exact, heuristic and independent-audit regression tests agree on crafted cases.

---

## 6. Exact proof validation

MILP v5 records one proof row per lexicographic stage.

Important public distinctions:

- `OPTIMAL_LEXICOGRAPHIC`: every stage actually meets the exact proof criterion;
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: all stages closed under an explicitly permitted approximate gap but exact optimality is not claimed;
- `LEXICOGRAPHIC_LIMIT_REACHED`: feasible partial proof; lower stages are not exposed after an unproved higher stage.

`allow_approximate_lexicographic_proof: true` is permission to accept approximate closure; it does **not** force an exact zero-gap solve to be mislabeled approximate.

---

## 7. Benchmark validation

Frozen hand-written benchmark families may intentionally retain `legacy_weighted` for historical reproducibility. Current operational profiles use hierarchical semantics and must not be compared by engine-native scalar values across modes.

The benchmark runner uses the validation already produced by `solve_auto(...)`. It does not execute `validate_result(...)` a second time, so reported end-to-end wall time is not inflated by duplicate full validation.

Synthetic benchmarks are documented separately in `SYNTHETIC_BACKTESTING.md`.

---

## 8. Synthetic stress validation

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

## 9. Deliberate negative tests

Production validation must include scenarios that are supposed to fail or leave unmet work.

Examples:

- no eligible mixer for a mandatory compound;
- fixed job inside downtime;
- material release after all feasible capacity;
- horizon too short for aging;
- impossible frozen sequence;
- excessive demand;
- no capacity without overtime extension;
- hard due date impossible inside available capacity;
- malformed/non-finite input;
- unsupported service-accounting domain while the temporary guard remains active.

A model that only succeeds on easy scenarios is not validated.

---

## 10. Historical replay protocol

Before production use, replay at least 4–8 weeks of historical operation with frozen input snapshots.

For each day compare model vs actual/planner plan on:

- demand service level;
- total shortage;
- maximum product shortage ratio;
- tardiness / downstream starvation risk;
- setup/cleaning time;
- undesirable heavy/weighing behavior under the confirmed plant scope;
- emergency routing;
- shift extension/overtime tier;
- mixer utilization;
- makespan where relevant;
- baseline changes during replanning;
- solve time / time to first feasible plan;
- planner override count and reason.

Do not aggregate away per-product failures. A good global service percentage can hide one badly underserved product.

---

## 11. Replanning acceptance

For every disruption replay:

- all frozen jobs must remain identical;
- in-progress work must not be rescheduled as if it were free;
- no job may overlap newly injected downtime;
- precedence/aging must remain valid;
- mandatory/fixed work may not disappear silently;
- changed jobs and start-time deviations should be reported.

The archived compatibility runner's old freeze failure is preserved as a negative-control example in the synthetic documentation.

---

## 12. Performance validation

Measure on target hardware, not only development machines.

Record preprocessing time, time to first feasible schedule, total portfolio wall time, exact MILP gap/proof ledger when applicable, generated jobs, feasible assignments, sequence alternatives, local-search evaluations and accepted moves.

The hierarchical hybrid currently uses one shared **phase-admission wall budget**. A phase that has already started may finish beyond that budget and the overrun is recorded. This is not a preemptive deadline inside an individual neighborhood, so a strict SLA still requires deadline-aware inner loops.

Operational SLA should be agreed for normal, peak and disruption cases.

---

## 13. Production release gates

A model version can be considered for operational release only when:

1. P0 master-data conflicts are resolved or formally accepted;
2. the regression suite passes on a trusted runner at the release commit;
3. validator errors are zero on all released solver-success schedules;
4. temporary solver-domain guards are either intentionally accepted/documented or replaced by native implementations;
5. historical replay is completed;
6. disruption/replanning acceptance is passed;
7. objective-policy behavior is reviewed with planners;
8. shift-extension/soft-constraint costs are calibrated or explicitly marked relative;
9. runtime meets the target-machine SLA;
10. shadow planning is completed;
11. manual rollback/override process exists.

See `DEPLOYMENT_CHECKLIST.md` and `AUDIT_PROGRESS_2026_09_22_FA.md` for the operational sign-off and current open-work ledger.
