# پروتکل اعتبارسنجی یک‌روز واقعی و مقایسه حل‌کننده‌ها — v2.5 draft

> این سند وضعیت فعلی `hierarchical_v3`، exact MILP v5 و portfolio هیبرید را توصیف می‌کند. اعداد تاریخی v2/v4 فقط benchmark legacy هستند و نباید به‌عنوان وضعیت solver فعلی خوانده شوند.

## 1. قرارداد فعلی مدل و solver

مسیر عملیاتی پیش‌فرض:

```yaml
objective_mode: hierarchical_v3
engine: auto
```

`engine:auto` بر اساس اندازه مسئله و قرارداد hard-due بین دو مسیر انتخاب می‌کند:

- **Exact staged MILP v5** برای نمونه‌های کوچک/متوسط داخل threshold و همه حالت‌های `hard_due_dates:true`؛
- **Hierarchical hybrid** برای حالت‌های بزرگ ordinary soft-due.

Exact v5 همان objective سلسله‌مراتبی عملیاتی را stage-by-stage حل می‌کند. در نتیجه:

- `OPTIMAL_LEXICOGRAPHIC` یعنی تمام stageها با معیار exact بسته شده‌اند؛
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` یعنی closure تقریبی صریحاً مجاز بوده؛
- `LEXICOGRAPHIC_LIMIT_REACHED` یعنی incumbent معتبر داریم ولی proof hierarchy کامل نشده؛
- heuristic/hybrid فقط feasible/search incumbent است و ادعای global optimality ندارد.

MILP v4 فقط برای `legacy_weighted` و reproducibility تاریخی باقی مانده است.

## 2. محدودیت مهم مدل فعلی در آزمون واقعی

قبل از تفسیر نتیجه واقعی، این شکاف‌های معماری باید در گزارش ذکر شوند:

1. lot sizing فعلی bounded/adaptive است ولی هنوز joint variable-lot-size داخل scheduling MILP نیست؛
2. shared inventory allocation فعلاً deterministic preprocessing است، نه joint allocation؛
3. demand اصلی daily/end-of-day است و هنوز checkpointهای صریح داخل روز ندارد؛
4. WIP/in-progress state کامل با `qty_done/qty_remaining/remaining_time` مدل نشده؛
5. ظرفیت weighing/pallet/QC/operator هنوز explicit resource نیست؛
6. Heavy/Master-2 scope هنوز plant-confirmed نیست.

پس موفقیت روی یک snapshot واقعی به معنی «مدل همه فیزیک کارخانه را پوشش داده» نیست؛ فقط نشان می‌دهد snapshot تحت قرارداد فعلی model/validator حل شده است.

## 3. ورودی لازم برای یک روز واقعی

هر اجرای واقعی باید snapshot زمان‌دار و immutable داشته باشد:

| ورودی | حداقل قرارداد |
|---|---|
| Demand | محصول، مقدار، due واقعی؛ اگر checkpoint داخل روز داریم جدا ثبت شود |
| Usable inventory | فقط aged/QC-released/not-reserved/not-expired |
| WIP | lot/compound/quantity/age-ready/status؛ حتی اگر فعلاً بخشی از آن به ورودی aggregate تبدیل شود |
| Material readiness | release time / blocked state |
| Calendar | shift/availability + downtime واقعی A/B/C |
| Baseline | آخرین plan منتشرشده |
| Freeze/fixed | کار committed/running که نباید جابه‌جا شود |
| Plant master | routes, coefficients, eligibility, times, lot limits, setup |
| Policy | emergency flags، extension tiers/costs، product priority در صورت تأیید |

### Aging و افق یک‌روزه

اگر stage بالادست چند ساعت aging دارد، نبود WIP آماده در ابتدای روز می‌تواند delivery همان روز را از نظر فیزیکی ناممکن کند. این نباید به اشتباه «شکست solver» تفسیر شود.

## 4. Profileهای پیشنهادی

تمام profileها باید روی **همان snapshot** اجرا شوند.

| Profile | Engine/objective | کاربرد | ادعای مجاز |
|---|---|---|---|
| H1 | `auto / hierarchical_v3` | مسیر production-style | feasible + policy KPIs + proof/search status |
| H2 | `hybrid / hierarchical_v3` | large-instance search comparison | کیفیت search، نه global optimum |
| E1 | `milp / hierarchical_v3` | exact comparator اگر tractable | exact/partial lexicographic proof مطابق status |
| L1 | `milp / legacy_weighted` | historical reproducibility فقط | optimum/gap فقط برای scalar legacy |

مقایسه H/E با L نباید بر اساس عدد scalar objective انجام شود. مقایسه operational با full hierarchical policy key است.

## 5. معیارهای پذیرش فنی

یک candidate فقط وقتی برای shadow review قابل‌قبول است که:

```text
result.success == true
AND
validation.valid == true
```

حداقل این موارد نیز ثبت شوند:

- total customer-facing shortage؛
- shortage by product و max normalized shortage؛
- production utility/surplus؛
- tardiness؛
- shift extension usage/cost؛
- emergency/C-contamination؛
- Heavy/Master-2 metrics با caveat scope؛
- setup و makespan؛
- baseline machine/start deviation؛
- frozen-job preservation؛
- solve wall time؛
- solver engine/status؛
- exact proof ledger یا hybrid candidate/phase log؛
- validation error/warning counts.

## 6. معیارهای پذیرش عملیاتی

علاوه بر validator:

1. planner باید تفاوت با plan دستی/baseline را review کند؛
2. هر override باید reason داشته باشد؛
3. هیچ data fallback مهم نباید بدون اطلاع planner استفاده شود؛
4. plant-rule ambiguityهای P0 باید برای همان دامنه ورودی یا resolve شده یا خارج از scope باشند؛
5. اگر SLA سخت داریم، wall time واقعی end-to-end باید زیر SLA باشد.

## 7. Runtime contract

### Exact v5

`solver_time_limit_sec` بین stageهای lexicographic مشترک است. تمام‌شدن budget می‌تواند proof را قبل از stageهای پایین‌تر متوقف کند.

### Hierarchical hybrid

budget فعلی **phase-admission** است، نه preemptive hard deadline. فازی که شروع شده می‌تواند از limit عبور کند و overrun باید از KPI خوانده شود.

### Explicit hierarchical heuristic

از v2.5، restartهای explicit `engine: heuristic` در hierarchical mode جداگانه با policy key v3 رتبه‌بندی می‌شوند؛ low-level weighted scalar دیگر بین restartها winner نهایی را تعیین نمی‌کند.

## 8. Current correctness caveats to test explicitly

هر real-day suite باید حداقل این scenarioهای adversarial را داشته باشد:

- shared intermediate inventory بین چند product؛
- production utility/surplus روشن با shared inventory؛
- min/max lot غیرtrivial؛
- downtime که availability را fragment می‌کند؛
- touching windows با `continuous_capacity_windows:true`؛
- extension tiers روشن؛
- tight due و hard due؛
- frozen baseline؛
- تغییر demand بین initial plan و replan؛
- route coefficients غیرواحد؛
- direct + line rework همزمان.

## 9. شواهدی که هنوز نداریم

تا زمان ثبت شواهد زیر، نباید SLA یا production-readiness ادعا شود:

- full pytest روی trusted runner برای commit جاری؛
- benchmark فعلی v5 روی hardware ثبت‌شده؛
- حداقل 4–8 هفته historical replay واقعی؛
- WIP/downtime replanning واقعی؛
- planner sign-off؛
- plant sign-off روی policy/data ambiguityهای P0.

GitHub Actions فعلی در auditهای اخیر قبل از اجرای step و بدون runner واقعی fail شده است (`steps=[]`, `runner_id=0`). چنین runی نه test pass است نه test failure کد.

## 10. قالب گزارش هر snapshot

| فیلد | مقدار |
|---|---|
| snapshot id / date | |
| commit SHA | |
| plant/config version | |
| hardware / OS / Python / SciPy | |
| profile / engine / objective | |
| job count / requested batches / estimated arcs | |
| wall time / CPU / peak RSS | |
| solver status | |
| lexicographic proof/search metadata | |
| validation valid/errors | |
| shortage total/by-product | |
| max shortage ratio | |
| tardiness | |
| overtime/emergency/setup/makespan | |
| baseline changes | |
| planner override | |

## 11. زبان درست ادعا

مجاز:

- «برای snapshot X، commit Y یک candidate معتبر با validator pass پیدا کرد.»
- «Exact v5 تمام 13 stage را با status `OPTIMAL_LEXICOGRAPHIC` بست.»
- «Hybrid در budget مشخص policy key بهتری نسبت به baseline پیدا کرد.»

نامجاز بدون شواهد:

- «مدل برای کارخانه optimal است.»
- «همیشه در N ثانیه حل می‌شود.»
- «بهبود synthetic همان صرفه‌جویی واقعی کارخانه است.»

## 12. ارتباط با redesign بعدی

تعریف پیشنهادی Sets/Indices/Parameters/Decision Variables برای نسخه joint در:

`docs/MODEL_FOUNDATION_DRAFT_FA.md`

و backlog کامل مشکلات در:

`docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`

ثبت شده است.
