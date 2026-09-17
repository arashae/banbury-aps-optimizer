# Operations Runbook

This runbook describes how to prepare, solve, validate, replan and archive a Banbury APS schedule. It assumes the model is still used in **shadow/pilot mode** until the deployment gates are passed.

---

## 1. Daily planning workflow

### Step 1 — freeze the input snapshot

Create a dated scenario file from `scenario_template.yaml` and archive the exact plant/config revision used for the run.

Record at minimum:

- scenario date/time;
- planner/operator;
- Git commit/tag;
- plant master-data version;
- source timestamps for demand/inventory/downtime feeds.

### Step 2 — load demand

Enter daily/end-of-day demand in `demand_by_product` and any product-specific due times in `due_by_product_sec`.

The current production scope is **daily demand**, not per-shift demand checkpoints.

### Step 3 — load usable inventory

Only include inventory that is genuinely usable:

- aged;
- QC released;
- not isolated/rejected;
- not reserved elsewhere;
- not expired.

Shared intermediate inventory is allocated using `product_priority`, then due time, then original demand order.

### Step 4 — load material/readiness state

Use:

- `release_by_compound_sec` for material/weighing readiness;
- `blocked_compounds` for hard unavailability;
- direct requirements/rework fields where applicable.

### Step 5 — load mixer capacity

Enter nominal `shifts` and current `machine_downtime`.

If the plant intends to permit 440/460/480-minute extensions, enable `shift_extension_policy` and provide approved tier costs. If costs are not calibrated, keep the feature disabled or clearly label them as relative policy weights.

### Step 6 — load current schedule for replanning

For a fresh daily plan, baseline/freeze may be empty.

For replanning:

- set `baseline_schedule` to the last released schedule;
- set `freeze_until_sec` to the committed horizon;
- add explicit `fixed_jobs` for in-progress/non-movable priorities when required.

### Step 7 — select objective mode

Recommended operational default:

```yaml
objective_mode: hierarchical_v2
engine: auto
```

This prioritizes demand service and shortage balance before secondary KPIs.

Use `legacy_weighted` only for frozen benchmark reproduction or explicit exact-MILP analysis.

### Step 8 — solve

```bash
python optimizer.py --plant plant.yaml --scenario scenarios/2026-09-18.yaml --out outputs/2026-09-18
```

### Step 9 — validate

Inspect `validation.json` first.

If `valid: false`, **do not release the schedule**.

### Step 10 — review operational KPIs

Review at least:

- total demand-facing shortage;
- max normalized product shortage;
- tardiness;
- unscheduled rows;
- emergency assignments;
- shift-extension tier/cost;
- heavy/semi-heavy adjacency;
- setup/cleaning time;
- baseline machine changes/start deviation during replanning;
- utilization by mixer;
- solve time.

### Step 11 — planner approval

Any manual override should be captured with a reason code. The original model output and the approved/edited plan should both be retained.

---

## 2. Output interpretation

### `schedule.csv`
Executable priorities with machine, shift, start/end, quantity, due/aging information and fixed status.

### `unscheduled.csv`
Work not placed inside the planning horizon. Under hierarchical_v2, interpret demand-facing Final shortage separately from missing upstream priorities.

### `summary.json`
Solver status, objective/KPI diagnostics, engine selection, machine utilization and policy objective information.

### `validation.json`
Independent feasibility audit. This is the primary release gate.

---

## 3. Status interpretation

### `OPTIMAL`
Exact HiGHS proof for the **legacy-weighted MILP formulation**. It is not a proof for the hierarchical_v2 operational policy.

### `LIMIT_REACHED`
Exact search stopped before proof. Inspect incumbent and gap.

### `HEURISTIC_FEASIBLE`
Validated feasible operational schedule. No global-optimality claim.

### `HEURISTIC_LOCAL_IMPROVED`
Validated heuristic schedule improved by local search. No global-optimality claim.

### `HEURISTIC_INFEASIBLE`
The operational construction path could not place mandatory/fixed work. Diagnose capacity, fixed state, eligibility and material readiness.

---

## 4. Replanning workflow

When a disruption occurs:

1. snapshot current real state;
2. mark completed/in-progress work correctly;
3. load the last released schedule as baseline;
4. freeze near-term committed work;
5. inject new downtime/material release information;
6. rerun hierarchical_v2;
7. verify frozen jobs are preserved;
8. review only changed/flexible work;
9. archive before/after schedules and disruption reason.

The operational goal is not simply to produce another feasible plan; it is to produce a feasible plan **without unnecessary schedule churn**.

---

## 5. Failure diagnosis

### High/uneven shortage
Check:

- demand spike;
- missing usable inventory;
- shared intermediate allocation;
- due-time/product priority;
- blocked/late material;
- insufficient mixer capacity;
- eligibility restrictions;
- aging horizon.

Do not lower a hard constraint merely to remove shortage.

### Excessive tardiness
Check whether due times are physically compatible with processing + aging + release constraints.

### Excessive overtime/shift extension
Review whether 420/440/460/480 tier costs are calibrated and whether the higher tier is genuinely required for a better service level.

### Excessive emergency routing
Review machine downtime/eligibility. Emergency use should remain visibly penalized and auditable.

### Exact solver is slow
Use `auto`/hierarchical hybrid for the operational answer. Exact MILP is primarily a benchmark/small-instance tool until staged lexicographic MILP v5 exists.

### Validator fails
Treat the output as invalid. Fix the underlying issue before operational release.

---

## 6. Coverage / surplus policy

Do not enable `coverage_policy` in production yet. The repository intentionally fails fast because route-safe surplus generation is not implemented.

When implemented, surplus production must create its full upstream route and respect aging/material/storage/expiry constraints.

---

## 7. Benchmark/research runs

For reproducibility, the included small/stress examples remain frozen to `objective_mode: legacy_weighted`.

Do not compare a hierarchical_v2 objective tuple directly with old scalar benchmark objective numbers.

Synthetic runs are development evidence only; they must not be communicated as real factory savings.

---

## 8. Audit trail

For every released or reviewed plan, retain:

- scenario input;
- plant/config version;
- solver output directory;
- validation output;
- planner override diff;
- override reason;
- disruption/downtime notes;
- model commit SHA;
- approval timestamp.

This makes historical replay and root-cause analysis possible.

---

## 9. Recommended production pattern

- `hierarchical_v2` for operational planning/replanning;
- fast feasible solution first;
- local improvement within agreed time budget;
- independent validation always;
- periodic exact benchmark on smaller/decomposed cases;
- real historical replay before automated release;
- human planner approval until deployment gates are passed.