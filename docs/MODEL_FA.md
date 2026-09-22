# مشخصات مدل و روش حل Banbury APS — نسخه v2.4.2-dev

این سند مرجع فارسی مدل فعلی است و از نظر معنایی با `MODEL.md` هم‌راستاست.

## 1. معماری فعلی

مدل چهار بخش اصلی دارد:

1. Policy عملیاتی `hierarchical_v3` با ترتیب Lexicographic سخت؛
2. Exact MILP v5 با حل مرحله‌ای 13 سطح تابع هدف؛
3. Hierarchical Hybrid برای نمونه‌های بزرگ شامل Gap Insertion، Local/Cross-machine، Pair Swap و LNS؛
4. MILP v4 / Legacy Hybrid فقط برای بازتولید benchmarkهای `legacy_weighted`.

## 2. آماده‌سازی سناریو

ورودی اصلی شامل Demand، موجودی قابل‌استفاده، Due، Release مواد، Shift، Downtime، Baseline/Freeze و تنظیمات Solver است.

اگر Production Utility فعال باشد، Demand واقعی مشتری در `_service_demand_by_product` نگه داشته می‌شود و `demand_by_product` فقط به یک Production Target محدود و Route-safe گسترش پیدا می‌کند. برای این حالت `allow_unmet: true` لازم است تا lotهای مازاد اختیاری باقی بمانند.

موجودی مشترک با ترتیب قطعی زیر تخصیص داده می‌شود:

1. `product_priority` بیشتر؛
2. Due زودتر؛
3. ترتیب اصلی ورودی.

Downtime قبل از Job Generation/Solve از تقویم کم می‌شود تا همه Solverها یک Job Universe و یک Calendar یکسان ببینند.

## 3. ساخت Jobها از Route

برای Route محصول:

```text
c1 -> c2 -> ... -> cK
```

ضریب `gamma_pk` یعنی تعداد batch فیزیکی Stage `k` برای یک batch معادل محصول نهایی.

نیاز از پایین Route به بالا propagate می‌شود:

```text
gross_k = ceil(downstream_equivalent * gamma_pk)
inv_k   = min(inventory_remaining_ck, gross_k)
net_k   = gross_k - inv_k
next_downstream_equivalent = net_k / gamma_pk
```

سپس مقدار باقیمانده با Lot Limit شکسته می‌شود و Precedence بین Lotها بر اساس overlap بازه‌های Final-equivalent ساخته می‌شود.

## 4. Duration و ظرفیت Lot

برای Job `j` روی Mixer `m`:

```text
d_jm = q_j * t_jm
       + max(0,q_j-1) * inter_batch_gap_j
       + embedded_cleaning_jm
```

Lot Limit هم محدودیت فنی و هم قابلیت جا شدن در حداقل یک Availability Window را رعایت می‌کند.

## 5. Eligibility

Eligibility از Solver جدا و متمرکز نگهداری می‌شود. از جمله:

- A به‌صورت عادی Final نمی‌سازد؛
- Process Rework فقط A؛
- BHLVX فقط A؛
- B برای Finalها/گروه‌های خاص و Masterهای مجاز؛
- C برای Compoundهای صریحاً تعریف‌شده؛
- BINVX روی C و Line Rework روی B فقط با Emergency Switch؛
- `eligibility_overrides` بر ruleهای پیش‌فرض مقدم است.

## 6. قیود اصلی MILP

برای هر Job:

```text
p_j + u_j = 1
sum_m x_jm = p_j
sum_w z_jmw = x_jm
E_j - S_j = sum_m d_jm * x_jm
S_j >= release_j * p_j
```

Job انتخاب‌شده باید کامل داخل یک Window مؤثر باشد.

### Sequence و Setup

برای Arc ترتیب مستقیم `(i,j,m)`:

```text
S_j >= E_i + setup_ijm - M_ijm(1-y_ijm)
```

Source/Sink و Arcها مسیر زمانی معتبر هر Mixer را می‌سازند.

### Route/Aging

```text
p_j <= p_i
S_j >= E_i + lag_ij - M_ij(1-p_j)
```

`lag` معمولاً Aging است و برای Finalهای خاص می‌تواند فاصله ویژه را اعمال کند.

### Hard Due

اگر Due نرم باشد Tardiness محاسبه می‌شود. اگر:

```yaml
hard_due_dates: true
```

آنگاه:

```text
E_j + age_j <= due_j + M_j(1-p_j)
```

یک قید Feasibility است. قرارداد فعلی Hard Due = Exact-only است؛ `auto` به Exact می‌رود و مسیرهای Heuristic/Hybrid صریح fail-fast می‌شوند.

## 7. تعریف درست Customer Service

Customer Service برای Routeها در **واحد Final-equivalent محصول** اندازه‌گیری می‌شود.

برای محصول `p`:

- `d_p`: Demand واقعی مشتری؛
- `I_p`: موجودی Final که واقعاً در Job Generation به آن محصول تخصیص داده شده و به واحد معادل محصول تبدیل شده؛
- `Q_p`: خروجی Final زمان‌بندی‌شده با تبدیل ضریب Stage نهایی.

```text
short_p   = max(0, d_p - I_p - Q_p)
surplus_p = max(0, I_p + Q_p - d_p)
```

Total Shortage:

```text
sum_p short_p + direct_shortage + line_rework_shortage
```

Masterهای upstream دوباره به‌عنوان کمبود مشتری شمرده نمی‌شوند.

### Final Inventory مشترک

اگر چند Product یک Final مشترک داشته باشند، یک موجودی فیزیکی فقط یک‌بار مصرف می‌شود. Exact v5، Heuristic و Audit مستقل همگی سهم واقعی تخصیص‌یافته را از Job Universe canonical بازسازی می‌کنند؛ بنابراین یک Stock بین چند Product double-count نمی‌شود.

### ضریب Final غیر 1

اگر ضریب Final برابر `gamma_pF` باشد، Lot فیزیکی با `q` batch معادل است با:

```text
q / gamma_pF
```

batch محصول نهایی. این تبدیل اکنون در Exact، Heuristic service-priority و Audit مستقل یکسان است.

## 8. Fairness

```text
ratio_p = short_p / max(1,d_p)
fairness = max_p ratio_p
```

بعد از کمینه‌شدن Total Shortage، بدترین نسبت کمبود کمینه می‌شود.

## 9. Production Utility

برای Surplus `s_p` و Target `k_p`:

```text
U_p = alpha * min(s_p,k_p)
      + beta * max(0,s_p-k_p)
0 <= beta <= alpha
```

Utility فقط بعد از Shortage و Fairness وارد تصمیم می‌شود و نمی‌تواند Service را قربانی کند.

## 10. ترتیب کامل `hierarchical_v3`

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

هیچ Level پایین‌تر نمی‌تواند بدتر شدن Level بالاتر را جبران کند.

## 11. Exact MILP v5

v5 مدل Feasibility را یک‌بار می‌سازد و 13 Stage را پشت‌سرهم حل می‌کند.

برای هر Stage:

1. Objective همان Level فعال می‌شود؛
2. HiGHS با بودجه زمانی باقی‌مانده حل می‌کند؛
3. Value/Gap/Status ثبت می‌شود؛
4. اگر Stage بسته شود، مقدار آن با **Absolute Fix Tolerance** فیکس می‌شود؛
5. سپس Stage بعدی باز می‌شود؛
6. اگر Stage بسته نشود، حل همان‌جا متوقف و Incumbent معتبر برگردانده می‌شود.

Statusها:

- `OPTIMAL_LEXICOGRAPHIC`: همه Stageها دقیق بسته شده‌اند؛
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: همه Stageها فقط تحت معیار تقریبیِ صریح بسته شده‌اند؛
- `LEXICOGRAPHIC_LIMIT_REACHED`: جواب معتبر/Proof ناقص؛ Levelهای پایین‌تر بعد از Stage باز حل نمی‌شوند.

MILP v4 فقط Legacy Scalar را دقیق حل می‌کند.

## 12. Hierarchical Hybrid

برای Caseهای بزرگ Soft-Due:

1. Multi-start Gap Insertion؛
2. اولویت دادن Route لازم برای Service نسبت به Surplus؛
3. انتخاب Candidateها با کل Key v3؛
4. Local/Cross-machine Search با همان Key؛
5. Pair Swap با همان Key؛
6. LNS اختیاری با Acceptance کامل v3.

`solver_time_limit_sec` در Hybrid بودجه مشترک **پذیرش Phase** است. Phase شروع‌شده وسط کار قطع نمی‌شود و Overrun گزارش می‌شود.

## 13. Replanning

Replanning مدل جدا نیست. State جدید شامل Demand/Inventory/Release/Downtime/Baseline/Freeze وارد همان Pipeline می‌شود. Frozen Jobها Hard Constraint هستند و Stability فقط برای بخش movable در Levelهای پایین‌تر لحاظ می‌شود.

## 14. Validator مستقل

Validator مستقل موارد زیر را دوباره کنترل می‌کند:

- Accounting کامل Scheduled/Unscheduled؛
- Duplicate و Unknown Job؛
- Identity/Quantity/Timing؛
- Eligibility و Lot Limit؛
- Duration و Calendar/Downtime؛
- Overlap و Setup؛
- Release؛
- Precedence/Aging/Spacing؛
- Fixed/Frozen Preservation.

فقط Solver Success + Validation Valid یک Candidate قابل Release می‌دهد.

## 15. ابهام واقعی باقی‌مانده کارخانه

دامنه Rule مربوط به Heavy/Master-2 هنوز Plant Fact قطعی نیست. Source قدیمی A-specific است، در حالی که بخشی از Implementation جدید State گسترده‌تری دارد. تا تأیید کارخانه، `weighing_policy_machines` محدودشده fail-fast می‌شود و نباید رفتار فعلی را حقیقت قطعی کارخانه اعلام کرد.

## 16. شرط Production Release

قبل از استفاده خودکار لازم است:

- Full Regression Suite روی Runner واقعی اجرا شود؛
- داده‌های رسمی Demand/Inventory/WIP/Downtime/Release متصل شوند؛
- Ruleهای مبهم کارخانه sign-off شوند؛
- حداقل 4–8 هفته Historical Replay انجام شود؛
- Shadow Planning و Override Review انجام شود؛
- SLA زمان حل و Rollback/Manual Ownership مشخص شود.

Synthetic feasibility یا Proof یک Case کوچک، Production Certificate نیست.