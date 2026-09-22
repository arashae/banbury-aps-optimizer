# Operations Runbook

This runbook describes how to prepare, solve, validate, replan and archive a Banbury APS schedule. The model remains **shadow/pilot decision support** until the deployment gates in `DEPLOYMENT_CHECKLIST.md` and the P0 items in `AUDIT_PROGRESS_2026_09_22_FA.md` are closed.

---

## 1. Daily planning workflow

### Step 1 — freeze the input snapshot

Create a dated scenario from `scenario_template.yaml` and archive the exact plant/config revision used.

Record at minimum:

- scenario date/time;
- planner/operator;
- Git commit/tag;
- plant master-data version;
- source timestamps for demand/inventory/downtime feeds.

### Step 2 — load customer demand

Enter daily/end-of-day demand in `demand_by_product` and product-specific due times in `due_by_product_sec` where known.

Current production scope is **daily/end-of-day demand**, not explicit per-shift demand checkpoints.

Batch quantities are integer counts. Fractional quantities or non-finite values are rejected rather than silently truncated.

### Step 3 — load usable inventory

Only include inventory that is genuinely usable:

- aged;
- QC released;
- not isolated/rejected;
- not reserved elsewhere;
- not expired.

Shared intermediate inventory is allocated deterministically by:

1. higher `product_priority`;
2. earlier due time;
3. original input order.

This is an explicit preprocessing policy, not global stock-allocation optimization.

#### Current Final-inventory guard

Do not run a production scenario with one **positive usable Final stock pool shared by multiple demanded products** until native solver parity work is complete. The independent audit can account for it correctly, but public exact/heuristic solve paths currently fail fast for this edge domain.

Likewise, a **non-unit Final-stage route coefficient** is currently guarded at public solve entry. Intermediate non-unit coefficients such as existing BHLVX ratios remain part of normal route generation.

### Step 4 — load material/readiness state

Use:

- `release_by_compound_sec` for material/weighing readiness;
- `blocked_compounds` for hard unavailability;
- direct requirements/rework fields where applicable.

### Step 5 — load mixer capacity

Enter nominal `shifts` and current `machine_downtime`.

If the plant permits 440/460/480-minute extensions, enable `shift_extension_policy` only with approved policy/cost values. If costs are not calibrated, keep the feature disabled or explicitly label them as relative placeholders.

### Step 6 — load current schedule for replanning

For a fresh daily plan, baseline/freeze may be empty.

For replanning:

- set `baseline_schedule` to the last released schedule;
- set `freeze_until_sec` to the committed horizon;
- add explicit `fixed_jobs` for in-progress/non-movable priorities where needed.

### Step 7 — select objective/engine

Recommended operational default:

```yaml
objective_mode: hierarchical_v3
engine: auto
```

This uses service shortage → shortage fairness → route-safe production utility → tardiness → extension/policy/stability/setup/makespan ordering.

Use `legacy_weighted` only for frozen historical benchmark reproduction or explicit legacy analysis.

### Step 8 — decide due-date contract

By default due dates are soft and contribute tardiness.

If:

```yaml
hard_due_dates: true
```

then due dates become hard feasibility constraints. Current operational contract is exact-only:

- `engine: auto` forces exact MILP;
- explicit heuristic/hybrid/local hard-due runs fail fast;
- do not force heuristic mode for hard-due production planning.

### Step 9 — solve

```bash
python optimizer.py \
  --plant plant.yaml \
  --scenario scenarios/2026-09-22.yaml \
  --out outputs/2026-09-22
```

### Step 10 — inspect solver status and validation

Inspect both solver status and `validation.json` / `kpis.validation`.

Release conditions:

```text
result.success == true
AND
validation.valid == true
```

A solver-success candidate rejected by validation becomes `VALIDATION_FAILED` and must not be released.

If the solver itself returns infeasible/error/limit without a successful incumbent, that original solver status is preserved; validation is diagnostic and should not be interpreted as the root cause.

### Step 11 — review operational KPIs

Review at least:

- total customer-facing shortage;
- maximum normalized product shortage;
- production utility/surplus if enabled;
- tardiness;
- unscheduled rows as diagnostics;
- emergency assignments;
- C-contamination metric;
- shift-extension tier/cost;
- current implementation's Heavy/Master-2 metrics, with the machine-scope caveat below;
- setup/cleaning time;
- baseline machine changes/start deviation during replanning;
- utilization by mixer;
- solver engine/status/proof ledger;
- whole-portfolio solve time and budget overrun diagnostics.

### Step 12 — planner approval

Any manual override should be captured with a reason code. Retain both original model output and approved/edited plan.

---

## 2. Output interpretation

### `schedule.csv`

Executable scheduled priorities with machine, shift, start/end, quantity, due/aging and fixed status.

### `unscheduled.csv`

Generated work not placed. Do **not** equate raw unscheduled batches with customer shortage: upstream work and optional surplus may appear there. Customer-facing service is reported by `policy_objective.total_service_shortage_batches` for a successful supported hierarchical run.

### `summary.json`

Solver status, KPI diagnostics, engine selection, policy objective, proof/search metadata and validation summary.

### `validation.json`

Independent release audit.

---

## 3. Status interpretation

### Legacy exact

`OPTIMAL` from MILP v4 proves only the frozen `legacy_weighted` scalar formulation.

### Hierarchical exact v5

- `OPTIMAL_LEXICOGRAPHIC` — every lexicographic stage actually satisfies the exact proof criterion.
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` — all stages closed under an explicitly permitted approximate criterion; exact optimality is not claimed.
- `LEXICOGRAPHIC_LIMIT_REACHED` — feasible partial-proof incumbent; lower stages after the unclosed one were not optimized.

Always inspect `kpis.lexicographic_stages` and the proof contract.

### Heuristic/hybrid

Statuses such as `HEURISTIC_FEASIBLE` / improved heuristic statuses mean a feasible incumbent under the search method, not global optimality.

### `VALIDATION_FAILED`

The solver claimed a successful candidate, but independent validation rejected it. Never release it.

### Solver failure/infeasibility

Keep the original status/root cause. A failed solver result is not a schedule candidate and is not assigned a fabricated hierarchical policy key.

---

## 4. Hierarchical runtime budget

`solver_time_limit_sec` has backend-specific semantics.

### Exact v5

Shared across all lexicographic stages.

### Hierarchical hybrid

Shared as a **phase-admission budget** across multi-start candidates and optional Local / Pair Swap / LNS phases.

- candidate zero is always attempted;
- after the budget expires, no new phase is started;
- an already-started phase completes atomically;
- that last phase may overrun the configured budget and the overrun is reported;
- `solve_seconds` reports total portfolio wall time.

Therefore the current hybrid limit is not a preemptive hard deadline. If operations requires a strict SLA, allow margin until deadline-aware inner loops are implemented and benchmarked.

---

## 5. Replanning workflow

When a disruption occurs:

1. snapshot actual current state;
2. mark completed/in-progress work correctly;
3. load the last released schedule as baseline;
4. freeze near-term commitments;
5. inject new downtime/material release information;
6. rerun `hierarchical_v3` through normal `engine:auto` unless a reviewed profile is required;
7. verify frozen jobs are preserved exactly;
8. verify no operation overlaps new downtime;
9. review only changed/flexible work and service impact;
10. archive before/after schedules and disruption reason.

The goal is not merely another feasible plan; it is a valid plan with protected service and controlled churn.

---

## 6. Failure diagnosis

### High/uneven shortage

Check:

- demand spike;
- missing/incorrect usable inventory;
- shared intermediate allocation order;
- due/product priority;
- blocked/late material;
- insufficient mixer capacity;
- eligibility restrictions;
- aging horizon;
- optional shift-extension policy.

Do not weaken a confirmed hard rule merely to remove shortage.

### Excessive tardiness

Check whether due times are physically compatible with processing + aging + release + calendar constraints.

If due dates must truly be hard, use `hard_due_dates:true` and respect the current exact-only solver contract.

### Excessive overtime/extension

Review whether tier costs are calibrated and whether higher capacity is genuinely required to protect earlier policy levels.

### Excessive emergency routing

Review downtime/eligibility and emergency authorization. Emergency use should remain visible and auditable.

### Exact solver is slow

For ordinary soft-due large scenarios, `engine:auto` can route to hierarchical hybrid. Do not describe a hybrid result as exact proof.

For hard-due scenarios, current auto routing intentionally forces exact; if that is too slow, the solution is not to silently switch to a soft-due heuristic. Native hard-due heuristic support would need to be implemented/tested first.

### Validator fails

Treat the candidate as invalid. Fix code/input/root cause before release.

### Public solve fails on service-accounting guard

If the error reports shared positive Final inventory or a non-unit Final-stage coefficient, do not bypass the guard. That domain remains P0 native exact/heuristic parity work in `AUDIT_PROGRESS_2026_09_22_FA.md`.

---

## 7. Production utility / surplus

Use `production_utility_policy`, not the old deferred `coverage_policy` wording.

Route-safe surplus is implemented through the standard full route. When enabled:

- customer demand remains in `_service_demand_by_product`;
- production target expands only to a finite cap;
- upstream Masters/Aging/Precedence remain required;
- `allow_unmet:true` is required so extra capacity-fill work stays optional;
- shortage and fairness remain ahead of surplus utility lexicographically.

Targets and marginal utility values are still plant-calibration items. Do not interpret template values as validated economic value.

---

## 8. Heavy/Master-2 review caveat

The current v3 implementation reports stateful Heavy/Master-2 and immediate heavy-adjacency metrics. However supplied traceability describes the original consecutive heavy/semi-heavy preference as **mixer A specific**, while parts of current exact/audit implementation apply a broader path state.

Until plant owners confirm machine scope and semi-heavy semantics:

- keep this issue visible in planner review;
- do not claim the broader implementation is a confirmed factory rule;
- do not calibrate production decisions around that metric as if the scope were settled.

See `DATA_ISSUES.md` and `SOURCE_TRACEABILITY.md`.

---

## 9. Benchmark/research runs

Frozen historical fixtures may remain `legacy_weighted` for reproducibility. Do not compare their scalar objective numbers directly with `hierarchical_v3` policy tuples.

Use `scripts/run_solver_benchmark.py` profiles for current portfolio comparisons.

The benchmark runner reuses the independent validation already performed inside `solve_auto`; it does not execute the full validator a second time and inflate timing.

Synthetic runs are development evidence only and must not be communicated as real factory savings.

---

## 10. CI / regression evidence

Do not report a test pass unless pytest actually ran on the referenced commit.

During the 2026-09-22 audit, observed GitHub Actions jobs failed before runner/step allocation (`steps=[]`, `runner_id=0`) and produced no pytest log. That is infrastructure failure, not pytest failure, but it is also not a pass.

A trusted full regression run remains a P0 release/merge gate.

---

## 11. Audit trail

For every reviewed/released plan retain:

- scenario input;
- plant/config version;
- model commit SHA;
- solver output directory;
- solver engine/status/proof ledger;
- embedded/serialized validation result;
- planner override diff/reason;
- disruption/downtime notes;
- approval timestamp;
- environment/runtime metadata for benchmark or incident analysis.

---

## 12. Recommended current operating pattern

- `hierarchical_v3` for operational planning/replanning;
- `engine:auto` unless a reviewed benchmark/debug profile is needed;
- exact path for hard due dates and tractable proof cases;
- hierarchical hybrid for ordinary larger soft-due cases;
- fast valid incumbent first, then policy-safe improvement while budget admits phases;
- independent validation always;
- no bypass of temporary service-accounting guards;
- planner approval while P0 audit items remain;
- real historical replay before automated release.
