# Validation Strategy and Acceptance Gates — stable v2.5 and reviewed v4/v6 lines

Validation is separate from optimization. Solver success alone never releases a schedule.

Current layers:

1. input/preflight validation؛
2. automated regression tests؛
3. independent post-solve validator؛
4. objective/service audit؛
5. historical/shadow operational validation.

## 1. Input/preflight

Public solve entry rejects malformed/non-finite/inconsistent inputs before model construction where possible.

Important checks include:

- unknown product/compound/machine references؛
- invalid route/coefficient references؛
- malformed or overlapping nominal windows؛
- invalid downtime/fixed/frozen rows؛
- non-integer batch quantities where required؛
- invalid solver-control values؛
- invalid policy ranges/combinations؛
- impossible or malformed shift-extension tiers.

### Known preflight gap

`lot_sizing_policy` جدید در generator خودش bounds را validate می‌کند، ولی structural/domain preflight آن هنوز به اندازه policyهای قدیمی کامل نیست. این مورد با ID `M12` در backlog ثبت شده است.

## 2. Regression suite

Regression coverage شامل:

- exact/hybrid dispatch؛
- objective/proof semantics؛
- hard due؛
- replanning/freeze؛
- shared inventory allocation؛
- final-equivalent service accounting؛
- malformed output mutation؛
- time bounds؛
- local/pair/LNS؛
- continuous windows؛
- bounded adaptive lot sizing؛
- benchmark/reporting؛
- explicit hierarchical heuristic restart selection.

اجرای مورد انتظار:

```bash
python -m pip install -r requirements-dev.txt
pytest -q
```

### CI caveat

Runهای اخیر private GitHub Actions قبل از تخصیص runner/step fail شده‌اند (`steps=[]`, `runner_id=0`). این وضعیت نه pytest pass است نه code-test failure. تا اجرای واقعی روی trusted runner، هیچ `N/N passed` فعلی ادعا نشود.

## 3. Independent schedule validator

`validate_result(...)` canonical generated job universe را دوباره می‌سازد و candidate را مستقل از search logic audit می‌کند.

### Identity / coverage

بررسی می‌شود:

- scheduled/unscheduled row structure؛
- non-empty IDs؛
- duplicate IDs؛
- no scheduled+unscheduled duplicate coverage؛
- every generated job accounted for؛
- no unknown output job؛
- canonical product/compound/stage/quantity identity؛
- optional type/source identity اگر output آن را emit کند.

### Numeric integrity

- finite start/end؛
- duration consistency؛
- ready-after-aging؛
- due/tardiness accounting؛
- integer-like quantities؛
- shift index consistency.

`NaN`/`Inf` نباید از مقایسه‌ها عبور کنند.

### Machine/calendar

- eligibility؛
- canonical machine duration؛
- current max lot limit؛
- effective availability containment؛
- downtime exclusion؛
- sequence-dependent setup؛
- no overlap implied by timing/setup order.

### Technology

- generated predecessor presence؛
- precedence؛
- aging/special spacing.

### Due dates

در `hard_due_dates:true`:

```text
end + age_after <= due
```

مستقلاً بررسی می‌شود.

### Frozen work

- frozen ID exists؛
- remains scheduled؛
- machine/start preserved؛
- configured identity/quantity/end/duration fields consistent.

## 4. Exact-v6 validation boundary

خروجی exact-v6 از job universe تولیدشدهٔ v3 استفاده نمی‌کند؛ زیرا lot و quantity آن endogenously از `Q[r,k,m]` می‌آیند. بنابراین `validate_result(...)` validator مستقل مسیر stable v2.5 است و نباید به‌عنوان audit کامل v6 گزارش شود.

برای exact-v6، این موارد در مدل و regressionهای آن پوشش دارند: quantity/assignment/timing، availability، setup/sequence، material conservation/provenance، aging، Final inventory shared allocation، checkpoint service، extension، stability و fixed slots. پیش از release، یک validator مستقل schedule-level برای v6 باید علاوه بر builder constraints، همین موارد و KPIهای service/recovery را از خروجی بازسازی کند. این مورد `ENG-03` در `MODEL_FINALIZATION_WORKPLAN_FA.md` است.

## 5. Current validator gaps that matter for the redesign

Validator باید همراه مدل جدید توسعه یابد، نه بعد از آن.

Backlog current:

- `V01`: rule مستقل برای min/max lot sizing جدید؛
- `V02`: material-flow/orphan-upstream conservation؛
- resource capacities جدید مثل weighing/pallet/operator/QC؛
- future persistent WIP/lot identity؛
- time-phased service checkpoint consistency.

در current model، regeneration identity بعضی lot-size mismatchها را غیرمستقیم می‌گیرد، ولی این جای explicit semantic check را نمی‌گیرد.

## 6. Service/objective audit

Business service در final-equivalent units audit می‌شود، جدا از raw generated-job batch accounting.

Current canonical path پشتیبانی می‌کند:

- shared positive Final inventory across products؛
- non-unit Final-stage coefficients؛
- exact v5 service terms؛
- heuristic service-critical selection؛
- independent policy audit.

### مهم: guard قدیمی دیگر current نیست

نسخه‌های قدیمی این سند می‌گفتند shared Final inventory/non-unit Final coefficient در public solve fail-fast می‌شوند. این محدودیت **حل شده** و نباید در release checklist current باقی بماند.

آنچه هنوز open است **joint shared inventory allocation** است؛ یعنی stock pool درست یک‌بار credit می‌شود، اما تخصیص آن هنوز optimizer decision مشترک نیست.

## 7. Objective-policy validation

برای `hierarchical_v3` باید regressionها این semantics را قفل کنند:

- service shortage قبل از lower KPIs؛
- fairness طبق contract current؛
- production utility طبق contract current؛
- tardiness/overtime/emergency/etc. lower-order باشند؛
- candidate acceptance با full key انجام شود؛
- explicit hierarchical heuristic هر restart را جدا با v3 key بسنجد؛
- direct/rework shortage از canonical quantity بیاید؛
- final-equivalent conversion solver/audit parity داشته باشد.

ترتیب 13 stage current software contract است، نه لزوماً final plant policy. بعد از freeze sets/variables/constraints باید دوباره با planner review شود.

## 8. Exact proof validation

MILP v5 برای هر stage proof row ثبت می‌کند.

- `OPTIMAL_LEXICOGRAPHIC`: exact closure تمام stageها؛
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: approximate closure با permission صریح؛
- `LEXICOGRAPHIC_LIMIT_REACHED`: incumbent معتبر + partial proof.

Lower stage نباید بعد از unclosed higher stage به‌عنوان globally optimized گزارش شود.

## 9. Negative tests لازم

حداقل caseهای failure/adversarial:

- mandatory compound بدون eligible mixer؛
- fixed job داخل downtime؛
- release بعد از capacity؛
- horizon کوتاه نسبت به aging؛
- impossible hard due؛
- impossible frozen sequence؛
- malformed/non-finite inputs؛
- min/max lot partition غیرممکن؛
- shared inventory competition؛
- surplus + shared inventory؛
- touching windows + downtime؛
- extension-tier boundary cases؛
- demand change across replanning؛
- non-unit route coefficients.

## 10. Historical/shadow validation

قبل از production use حداقل 4–8 هفته frozen historical snapshots replay شوند.

برای هر روز:

- service shortage total/by-product؛
- fairness؛
- tardiness؛
- setup؛
- emergency/contamination؛
- shift extension؛
- utilization/makespan؛
- baseline churn؛
- runtime/time-to-first-valid؛
- planner overrides.

Global service درصد بالا نباید failure یک محصول را پنهان کند.

## 11. Replanning acceptance

در disruption replay:

- frozen work identical؛
- no downtime overlap؛
- route/aging valid؛
- mandatory/fixed work not silently removed؛
- change report موجود؛
- running WIP manually reconciled تا وقتی explicit in-progress state پیاده نشده.

## 12. Performance validation

روی target hardware ثبت شود:

- end-to-end wall time؛
- CPU seconds/effective cores؛
- peak RSS؛
- generated jobs/batches؛
- exact variables/binaries/constraints/arcs؛
- proof ledger؛
- hybrid candidate/phase counts؛
- budget overrun.

Hybrid time limit فعلاً hard preemptive deadline نیست.

## 13. Production release gates

Current release candidate فقط وقتی قابل بررسی production است که:

1. P0 data/policy conflicts resolve یا formally accepted باشند؛
2. full regression suite واقعاً روی release commit اجرا و pass شود؛
3. validator errors روی released candidates صفر باشد؛
4. historical replay کامل شود؛
5. real disruption/WIP replanning review شود؛
6. objective policy planner-approved باشد؛
7. tier/soft costs calibrated یا صریحاً relative باشند؛
8. runtime SLA روی target hardware پاس شود؛
9. shadow planning و rollback/override process وجود داشته باشد؛
10. redesign backlogهای P0 مرتبط با operating domain بسته شوند.

مراجع:

- `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`
- `docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md`
- `docs/DEPLOYMENT_CHECKLIST.md`
