# مشخصات مدل و روش حل Banbury APS — نسخه v2.5.0-dev

این سند مرجع فارسی **مدل اجراشده فعلی** است و از نظر معنایی با `MODEL.md` هم‌راستاست.

> فرمول‌بندی پیشنهادی آینده با متغیر مقدار `Q[r,k,m]` در `MODEL_FOUNDATION_DRAFT_FA.md` و بسته جلسه ثبت شده است. آن سند طرح تصمیم‌گیری جلسه است و هنوز نباید با مدل Runtime فعلی یکی فرض شود.

## 1. معماری فعلی

مدل فعلی چهار لایه اصلی دارد:

1. Job Generation و آماده‌سازی State؛
2. Adaptive bounded lot sizing قبل از Scheduling؛
3. Scheduling/Sequencing با Exact MILP v5 یا Hierarchical Search؛
4. Independent Validation و Audit سیاست.

Policy عملیاتی فعلی `hierarchical_v3` است. MILP v4 فقط برای بازتولید `legacy_weighted` حفظ شده است.

نکته مهم: در نسخه فعلی، **تعداد batch هر Job قبل از Solver زمان‌بندی تعیین می‌شود**. Solver درباره انتخاب/عدم انتخاب Job اختیاری، Mixer، Start/End، Window و Sequence تصمیم می‌گیرد؛ اما خود `q_j` هنوز متغیر تصمیم مشترک با Scheduling نیست.

## 2. ورودی‌ها و آماده‌سازی سناریو

ورودی‌ها شامل موارد زیرند:

- Demand و Due؛
- Inventory قابل استفاده؛
- Release/Block مواد؛
- Shift و Downtime؛
- Baseline/Freeze/Fixed work؛
- Rework و Direct requirements؛
- Production Utility؛
- `continuous_capacity_windows`؛
- `lot_sizing_policy`؛
- تنظیمات Solver/Proof/Search.

Public preflight قبل از ساخت مدل، داده‌های malformed، non-finite، referenceهای اشتباه و policyهای ناسازگار را رد می‌کند.

## 3. Demand مشتری در برابر Production Target

Demand واقعی مشتری در `_service_demand_by_product` نگه داشته می‌شود. اگر Production Utility فعال باشد، `demand_by_product` فقط به یک سقف محدود و Route-safe برای تولید بیشتر گسترش پیدا می‌کند.

برای این حالت `allow_unmet: true` لازم است تا lotهای Surplus اختیاری بمانند.

## 4. Inventory مشترک

موجودی مشترک فعلاً در preprocessing با ترتیب deterministic زیر مصرف می‌شود:

1. `product_priority` بیشتر؛
2. Due زودتر؛
3. ترتیب اصلی ورودی.

این یک policy قطعی است، **نه joint inventory optimization**.

### Guard مربوط به Surplus + Shared Intermediate

اگر Surplus فعال باشد و یک Intermediate مثبت بین چند Product دارای Demand مشترک باشد، preflight سناریو را fail-fast می‌کند. دلیلش این است که allocation preprocessing ممکن است در غیر این صورت موجودی کمیاب را به تولید مازاد اختصاص دهد و Service واقعی را خراب کند.

این Guard فقط رفتار unsafe را می‌بندد؛ راه‌حل نهایی، allocation/flow درون خود مدل است.

## 5. Calendar پیوسته در v2.5

Downtime از Availability کم می‌شود. سپس اگر:

```yaml
continuous_capacity_windows: true
```

و Shift Extension قیمت‌دار خاموش باشد، intervalهای available که touch یا overlap دارند به یک Capacity Block پیوسته merge می‌شوند.

مثلاً:

```text
[0,1000] + [1000,2000] -> [0,2000]
```

اما:

```text
[0,1000] + [1200,2000]
```

جدا می‌مانند و Downtime نیز هرگز bridge نمی‌شود.

در صورت فعال بودن tierهای قیمت‌دار 420/440/460/480، boundaryهای nominal فعلاً حفظ می‌شوند تا accounting هر tier مبهم نشود. Continuous capacity کامل با usage-based overtime هنوز redesign آینده است.

## 6. ساخت Job از Route

برای Product با Route:

```text
c1 -> c2 -> ... -> cK
```

`gamma_pk` تعداد batch فیزیکی Stage `k` برای یک batch Final-equivalent محصول است.

نیاز به‌صورت backward propagate می‌شود:

```text
gross_k = ceil(downstream_equivalent * gamma_pk)
inv_k   = min(inventory_remaining_ck, gross_k)
net_k   = gross_k - inv_k
next_downstream_equivalent = net_k / gamma_pk
```

سپس مقدار باقی‌مانده به Priority/Job تبدیل می‌شود. Precedence بین lotهای route بر اساس overlap بازه‌های Final-equivalent ساخته می‌شود.

## 7. Adaptive bounded lot sizing — v2.5

برای مقدار موردنیاز `Q`، حداقل `L` و حداکثر `U`:

```text
sum_j q_j = Q
L <= q_j <= U
q_j integer
```

قانون اصلی این است که **کمترین تعداد Job ممکن** ساخته شود. tie-break قطعی، lotهای ابتدایی را تا حد ممکن بزرگ می‌کند ولی برای lotهای بعدی حداقل `L` را reserve می‌کند.

مثال:

```text
Q=22, L=5, U=10 -> [10,7,5]
Q=27, L=4, U=10 -> [10,10,7]
```

Technical/type/calendar max همیشه hard upper bound باقی می‌ماند. Policy فقط می‌تواند سقف را سخت‌تر کند، نه شل‌تر.

اگر partition دقیق ممکن نباشد، model construction صریحاً fail می‌شود و undersized remainder ساخته نمی‌شود.

### محدودیت معماری فعلی

`q_j` قبل از Scheduling ثابت می‌شود. بنابراین ممکن است partition تولیدشده در یک Calendar خاص feasible نباشد، در حالی که partition دیگری در همان bounds feasible باشد. این یکی از دلایل اصلی پیشنهاد فرمول‌بندی joint با `Q[r,k,m]` است.

## 8. Duration

برای Job فعلی `j` روی Mixer `m`:

```text
d_jm = q_j * t_jm
       + max(0,q_j-1) * inter_batch_gap_j
       + embedded_cleaning_jm
```

چون `q_j` در Runtime فعلی ثابت است، `d_jm` یک پارامتر شناخته‌شده برای Assignment است.

## 9. Eligibility

Eligibility متمرکز است. نمونه ruleهای فعلی:

- A به‌صورت عادی Final نمی‌سازد؛
- Process Rework فقط A؛
- BHLVX فقط A؛
- B برای Finalها/گروه‌های خاص و Masterهای مجاز؛
- C برای Compoundهای تعریف‌شده؛
- BINVX روی C و Line Rework روی B فقط با Emergency Switch؛
- `eligibility_overrides` بر default ruleها مقدم است.

Machine فقط وقتی candidate می‌ماند که Job در حداقل یک Availability Block واقعی جا شود.

## 10. متغیرها و قیود MILP فعلی

برای هر generated Job `j`:

- `p_j`: Job تولید می‌شود یا نه؛
- `u_j`: Job اختیاری miss می‌شود؛
- `x_jm`: Assignment به Mixer؛
- `z_jmw`: انتخاب Availability Window/Block؛
- `S_j,E_j`: زمان شروع/پایان؛
- `T_j`: Tardiness؛
- `y_ijm`: Arc ترتیب مستقیم روی Mixer؛
- Source/Sink path variables؛
- `Cmax`: Makespan.

روابط پایه:

```text
p_j + u_j = 1
sum_m x_jm = p_j
sum_w z_jmw = x_jm
E_j - S_j = sum_m d_jm * x_jm
S_j >= release_j * p_j
```

## 11. Sequence و Setup

برای Arc مستقیم `(i,j,m)`:

```text
S_j >= E_i + setup_ijm - M_ijm(1-y_ijm)
```

Source/Sink و Arcهای معتبر یک path زمانی سازگار برای Jobهای انتخاب‌شده روی هر Mixer می‌سازند.

## 12. Route / Aging / Precedence

برای arc upstream `i` به downstream `j`:

```text
p_j <= p_i
S_j >= E_i + lag_ij - M_ij(1-p_j)
```

`lag` معمولاً Aging upstream است و می‌تواند spacing خاص Final را هم لحاظ کند.

Precedence فعلی بر overlap lotهای generated ساخته می‌شود. اگر کارخانه اجازه مصرف تدریجی از Priority نیمه‌تمام upstream را بدهد، این مدل کافی نیست و باید Material Flow/Cumulative Precedence طراحی شود.

## 13. Hard Due

اگر Due نرم باشد Tardiness محاسبه می‌شود. با:

```yaml
hard_due_dates: true
```

قید زیر Feasibility است:

```text
E_j + age_j <= due_j + M_j(1-p_j)
```

قرارداد فعلی Hard Due = Exact-only است. `auto` Exact را انتخاب می‌کند و explicit heuristic/hybrid/local fail-fast می‌شوند.

## 14. Customer Service در واحد Final-equivalent

برای Product `p`:

```text
short_p   = max(0, d_p - I_p - Q_p)
surplus_p = max(0, I_p + Q_p - d_p)
```

که در آن:

- `d_p`: Demand واقعی مشتری؛
- `I_p`: Final Inventory تخصیص‌یافته در واحد product-equivalent؛
- `Q_p`: Final Output زمان‌بندی‌شده در واحد product-equivalent.

Total service shortage:

```text
sum_p short_p + direct_shortage + line_rework_shortage
```

Missing upstream دوباره به‌عنوان کمبود مشتری double-count نمی‌شود.

Shared positive Final inventory و Final-stage coefficient غیر 1 در Exact v5، Heuristic service logic و Audit مستقل با تعریف یکسان پشتیبانی می‌شوند.

## 15. Fairness و Demand Time Scope

Demand فعلی عمدتاً daily/end-of-day است؛ checkpointهای cumulative داخل روز هنوز native نیستند.

Fairness فعلی:

```text
ratio_p = short_p / max(1,d_p)
fairness = max_p ratio_p
```

این تعریف contract نرم‌افزاری فعلی است و هنوز plant-approved نهایی نیست.

## 16. Production Utility

برای Surplus `s_p` و Target `k_p`:

```text
U_p = alpha * min(s_p,k_p)
      + beta * max(0,s_p-k_p)
0 <= beta <= alpha
```

Utility بعد از Service Shortage و Fairness قرار دارد. Targetها و coefficientها هنوز calibration کارخانه می‌خواهند. Zero-demand stock-building در contract فعلی پشتیبانی نمی‌شود.

## 17. ترتیب فعلی `hierarchical_v3`

```text
(
  total_service_shortage,
  max_shortage_ratio,
  -production_utility,
  total_tardiness,
  extension_cost,
  emergency_batches,
  c_contamination_batches,
  weighing_relief_violations,
  heavy_adjacencies,
  baseline_machine_changes,
  baseline_start_deviation,
  sequence_setup,
  makespan
)
```

هیچ Level پایین‌تر نمی‌تواند Level بالاتر را جبران کند.

این ترتیب **پیاده‌سازی فعلی** است، نه تصمیم نهایی جلسه آینده درباره Objective.

## 18. Exact MILP v5

MILP v5 Stageهای Lexicographic را پشت‌سرهم حل می‌کند. هر Stage فقط وقتی به Stage بعدی اجازه می‌دهد که طبق Proof Contract بسته شده باشد.

Statusهای اصلی:

- `OPTIMAL_LEXICOGRAPHIC`: همه Stageها exact بسته شده‌اند؛
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: closure تقریبی صریحاً مجاز بوده و استفاده شده؛
- `LEXICOGRAPHIC_LIMIT_REACHED`: Incumbent معتبر ولی Proof کامل نیست.

MILP v4 فقط objective قدیمی `legacy_weighted` را دقیق حل می‌کند.

## 19. Hierarchical Heuristic / Hybrid

برای Caseهای بزرگ Soft-Due:

1. Service-first Gap Insertion؛
2. Multi-start candidates؛
3. مقایسه با کل Key `hierarchical_v3`؛
4. Local/Cross-machine؛
5. Pair Swap؛
6. LNS اختیاری.

در explicit `engine: heuristic` نیز restartهای constructive از v2.5 با **کل Key v3** مقایسه می‌شوند؛ scalar قدیمی دیگر winner نهایی hierarchical را تعیین نمی‌کند.

`solver_time_limit_sec` در Hybrid هنوز budget پذیرش Phase است، نه hard preemptive deadline داخل هر neighborhood. Phase شروع‌شده می‌تواند کمی overrun کند و این موضوع گزارش می‌شود.

## 20. Replanning و WIP

Replanning formulation جدا ندارد؛ State جدید وارد همان pipeline می‌شود و Frozen Jobها hard-fixed هستند.

محدودیت مهم: مدل هنوز state کامل Running WIP مثل موارد زیر را native ندارد:

- `qty_done`؛
- `qty_remaining`؛
- `remaining_time`؛
- QC/Age state؛
- persistent lot identity مستقل از generated job ID.

این‌ها از P0های redesign هستند.

## 21. Public Preflight و Validator مستقل

Lot policy جدید صریحاً validate می‌شود:

- `enabled` باید boolean واقعی باشد؛
- min/max باید integer مثبت یا `null` مجاز باشند؛
- Compound ناشناخته رد می‌شود؛
- bounds merged با hard max فنی/calendar reconcile می‌شوند؛
- `min > max` fail-fast می‌شود.

Package-level `solve(...)` Exact نیز همان preflight عمومی را استفاده می‌کند و دیگر bypass ندارد.

Validator مستقل علاوه بر Accounting/Identity/Timing/Eligibility/Setup/Precedence، violation صریح `lot_sizing_bounds` را هم گزارش می‌کند.

## 22. ابهام‌های اصلی باز

موارد مهمی که هنوز تصمیم/داده می‌خواهند:

- joint lot sizing + scheduling؛
- endogenous shared inventory/material flow؛
- time-phased demand/service؛
- running WIP و persistent lot identity؛
- finite weighing/pallet/QC/operator/raw-material resources؛
- usage-based overtime روی Calendar پیوسته؛
- scope دقیق Heavy/Master-2 و نقش semi-heavy؛
- calibration setup/gap/overtime/surplus parameters.

Backlog کامل در `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` و تصمیم‌های foundation در Issue #13 ثبت شده‌اند.

## 23. شرط Production Release

قبل از استفاده خودکار لازم است:

- Regression Suite واقعاً روی Runner معتبر اجرا شود؛
- P0 data/policyها تعیین تکلیف شوند؛
- 4–8 هفته Historical Replay انجام شود؛
- disruption/replanning تست شود؛
- Shadow Planning و Override Review انجام شود؛
- runtime/SLA روی سخت‌افزار هدف اندازه‌گیری شود؛
- rollback/manual ownership مشخص باشد.

GitHub Actions فعلی چند بار قبل از اجرای هیچ Step با `steps=[]` و `runner_id=0` fail شده است؛ بنابراین برای خط فعلی هیچ ادعای hosted full-suite pass نداریم.

Synthetic feasibility یا Proof یک نمونه کوچک، Production Certificate نیست.