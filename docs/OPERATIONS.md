# Operations Runbook — current v2.5 line

این runbook مسیر prepare → solve → validate → planner review را برای Banbury APS تعریف می‌کند. سیستم تا بسته‌شدن gateهای P0 همچنان **decision-support / shadow planning** است، نه autonomous production control.

## 1. Daily planning workflow

### 1) Snapshot را freeze کنید

برای هر run ثبت شود:

- snapshot date/time؛
- commit SHA؛
- plant/config version؛
- demand/inventory/downtime source timestamps؛
- planner/operator؛
- hardware/runtime profile در benchmarkهای رسمی.

### 2) Demand و due را وارد کنید

ورودی فعلی عمدتاً daily/end-of-day است:

- `demand_by_product`
- `due_by_product_sec`
- `default_due_sec`

اگر نیاز واقعی shift-level/checkpoint-level است، آن را با end-of-day demand یکی نگیرید؛ model فعلی هنوز time-phased demand checkpoints را به‌صورت native ندارد.

### 3) Usable inventory را وارد کنید

فقط موجودی واقعاً usable:

- aged؛
- QC released؛
- not isolated/rejected؛
- not reserved elsewhere؛
- not expired.

Shared inventory فعلاً قبل از solve با policy deterministic تخصیص می‌یابد:

1. `product_priority` بالاتر؛
2. due زودتر؛
3. input order.

این **joint stock-allocation optimization نیست**.

### وضعیت current service accounting

دو edge domain که قبلاً guard می‌شدند اکنون native شده‌اند:

- positive shared Final inventory بین چند demanded product؛
- non-unit Final-stage coefficient.

Exact v5، heuristic service-priority logic و independent policy audit از final-equivalent accounting مشترک استفاده می‌کنند. پس runbook قدیمی که می‌گفت این caseها را اجرا نکنید دیگر معتبر نیست.

### 4) Material/readiness state

فعلاً:

- `release_by_compound_sec`
- `blocked_compounds`

استفاده می‌شود. این abstraction ظرفیت واقعی weighing/operator/QC/pallet را جایگزین نمی‌کند.

### 5) Calendar و downtime

- nominal `shifts`؛
- `machine_downtime`؛
- `continuous_capacity_windows:true` برای merge کردن touching capacity وقتی extension pricing خاموش است.

اگر `shift_extension_policy.enabled:true` باشد، nominal boundaries فعلاً برای tier accounting حفظ می‌شوند. بنابراین continuous calendar + priced overtime هنوز redesign کامل نشده است.

### 6) Lot sizing

`lot_sizing_policy` می‌تواند min/max batches per job تعریف کند.

این partition **قبل از scheduling** و به‌صورت exact integer partition انجام می‌شود؛ هنوز variable lot size داخل joint scheduling MILP نیست.

### 7) Replanning state

برای replan:

- آخرین plan منتشرشده را `baseline_schedule` قرار دهید؛
- `freeze_until_sec` را تعیین کنید؛
- `fixed_jobs` را برای کارهای non-movable اضافه کنید؛
- downtime/material/demand remaining را به‌روزرسانی کنید.

Current limitation: running/in-progress work هنوز state کامل `qty_done/qty_remaining/remaining_time` ندارد. برای production incident واقعی این داده باید جداگانه audit شود.

### 8) Objective/engine

پیش‌فرض پیشنهادی:

```yaml
objective_mode: hierarchical_v3
engine: auto
```

`legacy_weighted` فقط برای historical reproduction.

### 9) Hard due contract

`hard_due_dates:true` یعنی feasibility constraint، نه tardiness weight بزرگ‌تر.

Current contract:

- exact v5 آن را enforce می‌کند؛
- heuristic/hybrid/local explicit hard-due fail-fast می‌کنند؛
- `engine:auto` برای hard due exact را force می‌کند.

### 10) Solve

```bash
python optimizer.py \
  --plant plant.yaml \
  --scenario scenarios/current.yaml \
  --out outputs/current
```

### 11) Release validation

حداقل شرط candidate قابل review:

```text
result.success == true
AND
validation.valid == true
```

`VALIDATION_FAILED` هرگز release نشود.

## 2. Status interpretation

### Exact v5

- `OPTIMAL_LEXICOGRAPHIC`: تمام stageها exact بسته شده‌اند؛
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: closure تقریبی صریحاً مجاز بوده؛
- `LEXICOGRAPHIC_LIMIT_REACHED`: incumbent معتبر ولی proof hierarchy ناقص.

حتماً `kpis.lexicographic_stages` بررسی شود.

### Hierarchical hybrid / heuristic

Global optimality claim ندارد. Candidateها با full v3 key مقایسه می‌شوند.

از v2.5، explicit hierarchical `engine: heuristic` نیز restartها را یکی‌یکی با full v3 key رتبه‌بندی می‌کند و دیگر legacy weighted scalar winner نهایی را انتخاب نمی‌کند.

### Legacy v4

`OPTIMAL` فقط optimum مدل `legacy_weighted` را ثابت می‌کند.

## 3. Runtime semantics

### Exact v5

`solver_time_limit_sec` بین stageهای lexicographic مشترک است.

### Hierarchical hybrid / constructive search

solver_time_limit_sec یک deadline مشترک مبتنی بر time.perf_counter() است، نه kill اجباری process.

- بعد از deadline، هیچ restart سازنده، candidate repair در LNS یا evaluation جدید در relocation/pair-swap شروع نمی‌شود؛ check دوباره درست پیش از initial audit نیز انجام می‌شود؛
- restart/candidate/evaluationی که **قبل** از deadline شروع شده atomic تمام می‌شود؛ بنابراین ممکن است wall time حداکثر به اندازه همان واحد atomic از budget عبور کند؛
- اگر deadline پیش از اولین candidate یا neighborhood برسد، incumbent معتبر بدون تغییر حفظ می‌شود؛ و اگر هنوز incumbentی ساخته نشده باشد status برابر TIME_LIMIT_NO_INCUMBENT است؛
- hierarchical_candidate_search و KPI هر neighborhood، exhaustion و atomic_overrun_seconds را گزارش می‌کنند.

این cooperative deadline به معنی hard process kill یا SLA تضمین‌شده نیست. برای آن هنوز process isolation / cancellation boundary و benchmark واقعی لازم است.

## 4. KPIs که planner باید ببیند

حداقل:

- total service shortage؛
- shortage by product؛
- max shortage ratio؛
- production utility/surplus؛
- tardiness؛
- shift extension usage/cost؛
- emergency batches؛
- C contamination؛
- Heavy/Master-2 metrics با caveat policy؛
- setup؛
- makespan؛
- baseline machine changes؛
- baseline start deviation؛
- utilization؛
- solver status/engine/proof/search metadata؛
- validation result؛
- wall time / budget overrun.

## 5. Replanning checklist

در disruption:

1. actual state snapshot؛
2. completed work جدا شود؛
3. running/committed work مشخص شود؛
4. baseline/freeze/fixed update؛
5. downtime/material updates؛
6. remaining demand/inventory update؛
7. solve؛
8. frozen preservation check؛
9. no downtime overlap؛
10. service impact + churn review؛
11. planner override reason archive.

تا وقتی in-progress state کامل نشده، replanning واقعی باید manual state reconciliation داشته باشد.

## 6. Failure diagnosis

### High shortage

بررسی کنید:

- demand spike؛
- inventory classification؛
- deterministic shared inventory allocation order؛
- material release/block؛
- lot-size partition؛
- mixer capacity/downtime؛
- eligibility؛
- aging؛
- due feasibility؛
- extension policy.

### Excessive tardiness

ابتدا بررسی کنید due از نظر processing + aging + release + calendar فیزیکی ممکن هست یا نه.

### Exact solver slow

- ordinary soft-due large case: auto می‌تواند hybrid را انتخاب کند؛
- hard due: auto عمداً exact را force می‌کند؛
- اگر SLA نمی‌رسد، hard rule را silently نرم نکنید؛ باید hard-feasible heuristic/repair توسعه یابد.

### Validator fail

Candidate نامعتبر است، حتی اگر solver success داده باشد.

## 7. Production utility / surplus caveat

`production_utility_policy` route-safe است، اما هنوز چند caveat مهم دارد:

- lot universe pre-generated است؛
- lot sizing joint نیست؛
- shared inventory allocation joint نیست؛
- target/valueها plant-calibrated نیستند؛
- zero-demand stock-building پشتیبانی کامل ندارد.

همچنین backlog یک risk مهم را ثبت کرده: expanded surplus target نباید باعث شود shared inventory قبل از محافظت service products به optional surplus تخصیص یابد. این مورد باید در redesign inventory/flow بسته شود.

## 8. Heavy/Master-2 caveat

Current implementation stateful metrics دارد، ولی source تاریخی rule را mixer-A-specific توصیف می‌کند و semi-heavy scope نیز کاملاً قطعی نیست.

تا plant sign-off:

- metric را review کنید؛
- آن را plant-confirmed global rule معرفی نکنید؛
- calibration production را روی آن قفل نکنید.

## 9. Audit trail

برای هر plan نگه دارید:

- scenario input؛
- plant/config version؛
- commit SHA؛
- solver outputs؛
- status/proof/search metadata؛
- validation result؛
- planner override diff/reason؛
- incident/downtime notes؛
- approval timestamp.

## 10. Current release gates

قبل از production claim:

- trusted executed full regression suite؛
- authoritative plant data؛
- P0 policy ambiguity resolution؛
- 4–8 weeks historical replay؛
- real WIP/replanning tests؛
- runtime/CPU/RAM benchmark روی current commit؛
- planner/process sign-off.

GitHub Actions failure با `steps=[]` و `runner_id=0` test execution محسوب نمی‌شود.

## 11. Canonical current references

- `docs/MODEL_FOUNDATION_DRAFT_FA.md` — proposal جلسه برای sets/indices/parameters/variables؛
- `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` — backlog جامع؛
- `docs/CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md` — semantics تغییرات v2.5؛
- `docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` — validation protocol؛
- `docs/SOURCE_TRACEABILITY.md` — source-to-model traceability.
