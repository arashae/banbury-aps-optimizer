# مشخصات مدل و روش حل Banbury APS — نسخه v2.4

این سند مرجع فارسی مدل فعلی است. در نسخه جدید، تفاوت مهم این است که تابع هدف عملیاتی `hierarchical_v3` دیگر فقط در لایه انتخاب heuristic استفاده نمی‌شود: برای نمونه‌های قابل‌حل، **MILP v5 دقیقِ چندمرحله‌ای** همان ترتیب سلسله‌مراتبی را به‌صورت exact حل می‌کند؛ برای نمونه‌های بزرگ نیز Local Search و Pair Swap مستقیماً با همان کلید v3 حرکت را انتخاب می‌کنند.

MILP v4 فقط برای بازتولید benchmark قدیمی `legacy_weighted` نگه داشته شده است.

---

## 1. مسئله برنامه‌ریزی

در هر Planning Event، سیستم باید تقاضا، موجودی قابل‌استفاده و وضعیت جاری کارخانه را به یک برنامه اجرایی روی Banburyهای `A/B/C` تبدیل کند.

تصمیم‌های اصلی:

- کدام lot/priority تولید شود؛
- روی کدام mixer؛
- در کدام availability window؛
- زمان شروع و پایان؛
- ترتیب jobها روی هر ماشین؛
- رعایت Route، Aging، Release، Setup، Downtime و Freeze؛
- در صورت کمبود ظرفیت، نحوه توزیع کمبود؛
- استفاده یا عدم استفاده از ظرفیت اضافه و مسیرهای اضطراری.

واحد مدل یک Job/Lot اجرایی است، نه الزاماً کل تقاضای یک محصول.

---

## 2. آماده‌سازی Scenario

تمام Solverها از یک preprocessing مشترک استفاده می‌کنند.

### 2.1 تولید اضافه Route-safe

اگر `production_utility_policy.enabled=false` باشد، Production Target همان Demand است.

اگر فعال باشد:

- Demand واقعی مشتری در `_service_demand_by_product` نگه داشته می‌شود؛
- Target تولید تا یک سقف محدود افزایش پیدا می‌کند؛
- سپس Job Generation عادی انجام می‌شود؛
- بنابراین تولید اضافه Final بدون Master/Aging/Precedence لازم ایجاد نمی‌شود.

در پیاده‌سازی فعلی، برای فعال‌کردن این policy باید `allow_unmet: true` باشد. اگر `allow_unmet:false` همراه Production Utility داده شود، سیستم **Fail Fast** می‌کند؛ چون در Generator فعلی، در غیر این صورت lotهای surplus هم اشتباهاً Mandatory می‌شدند. این Guard عمداً اضافه شده تا Target نرم به Demand سخت تبدیل نشود.

### 2.2 موجودی مشترک

اگر چند Product از یک Intermediate مشترک استفاده کنند، ترتیب مصرف Inventory به‌شکل deterministic است:

1. `product_priority` بیشتر؛
2. Due زودتر؛
3. ترتیب اصلی ورودی.

این یک Policy صریح است، نه ادعای Joint Global Optimization موجودی.

### 2.3 Shift Extension و Downtime

در صورت فعال بودن Tierها، Shift nominal تا بیشترین Tier مجاز expand می‌شود، سپس Downtime از آن کم می‌شود. ممکن است یک Shift nominal به چند Window مؤثر تقسیم شود.

تعریف Tierها validate می‌شود:

- Tier پایه باید `extra_sec=0` و `cost=0` داشته باشد؛
- `extra_sec`ها یکتا و صعودی باشند؛
- Costها منفی نباشند و با Tier بزرگ‌تر کاهش پیدا نکنند.

این باعث می‌شود Exact v5 و KPI audit یک تعریف واحد از 420/440/460/480 داشته باشند.

---

## 3. ساخت Jobها از Route

برای Route محصول `p`:

```text
c1 -> c2 -> ... -> cK
```

نیاز Final به عقب در Route propagate می‌شود.

در هر Stage:

```text
gross_k = ceil(downstream_equivalent * gamma_pk)
net_k   = max(0, gross_k - usable_inventory_ck)
```

سپس:

1. Inventory قابل‌استفاده کسر می‌شود؛
2. نیاز باقیمانده upstream محاسبه می‌شود؛
3. مقدار با Lot Limit تقسیم می‌شود؛
4. بین Lotهای دو Stage، بر اساس overlap در Final-equivalent range، Precedence Arc ساخته می‌شود.

این روش برای Routeهایی که نسبت Stageها 1:1 نیستند از matchکردن ساده L1 با L1 دقیق‌تر است.

---

## 4. Lot Size و Duration

Lot Limit نهایی از حداقل این دو به دست می‌آید:

- محدودیت فنی تعریف‌شده؛
- بیشترین مقداری که واقعاً داخل یک Window قابل‌اجرا جا می‌شود.

زمان Job `j` روی ماشین `m`:

```text
d_jm = q_j * t_cm
       + max(0,q_j-1) * inter_batch_gap_c
       + embedded_cleaning_jm
```

Job عمداً بین دو Window شکسته نمی‌شود.

---

## 5. Eligibility ماشین

Eligibility جدا از Solver نگهداری می‌شود.

نمونه Rules فعلی:

- A: Final تولید نمی‌کند؛
- Process Rework روی A؛
- BHLVX فقط A؛
- B: Finals و گروه‌های مجاز؛
- C: Compounds مشخص‌شده؛
- BINVX روی C فقط با Emergency Switch؛
- Line Rework روی B فقط با Emergency Switch؛
- `eligibility_overrides` در صورت تعریف، Policy پیش‌فرض را override می‌کند.

بعد از Eligibility فنی، `feasible_machines` ماشین‌هایی را که Job در هیچ Windowشان جا نمی‌شود حذف می‌کند.

---

## 6. Precedence، Aging و فاصله ویژه

برای Arc فرایندی `(i,j)`:

```text
p_j <= p_i
S_j >= E_i + l_ij - M_ij(1-p_j)
```

`l_ij` معمولاً Aging upstream است. برای بعضی Finalها فاصله ویژه می‌تواند جایگزین شود.

قبل از ساخت MILP، Earliest/Latest Boundهای امن در DAG propagate می‌شوند تا Assignment و Arcهای غیرممکن حذف و Big-Mها کوچک‌تر شوند.

---

# بخش A — قیود سخت MILP

## 7. متغیرهای اصلی

- `p_j`: Job تولید می‌شود یا نه؛
- `u_j`: Job اختیاری تولید نمی‌شود؛
- `x_jm`: Assignment به Mixer؛
- `z_jmw`: انتخاب Window؛
- `S_j`, `E_j`: Start/End؛
- `T_j`: Tardiness؛
- `y_ijm`: Arc ترتیب مستقیم روی Mixer؛
- Source/Sink variables؛
- `Cmax`: Makespan.

در v5 متغیرهای Shortage، Surplus، Fairness، Tier، Weighing State، Stability و ... نیز اضافه شده‌اند.

## 8. Presence و Assignment

```text
p_j + u_j = 1
sum_m x_jm = p_j
sum_w z_jmw = x_jm
```

Job Mandatory یا Frozen با `p_j=1` تحمیل می‌شود.

## 9. Duration و Release

```text
E_j - S_j = sum_m d_jm x_jm
S_j >= r_j p_j
```

## 10. Window Containment

اگر `z_jmw=1` باشد، Job باید کامل داخل همان Window شروع و تمام شود. مدل از Boundهای job-specific استفاده می‌کند و Big-M عمومی و خیلی بزرگ ندارد.

## 11. Sequence و Setup

برای هر ماشین، Arcهای Immediate Predecessor به همراه Source/Sink یک مسیر زمانی معتبر می‌سازند.

اگر `y_ijm=1`:

```text
S_j >= E_i + delta_ijm
```

پس هم Overlap حذف می‌شود و هم Setup لازم رزرو می‌شود.

## 12. Due و Tardiness

برای Job دارای Due:

```text
T_j >= E_j + age_j - D_j - M_j(1-p_j)
T_j >= 0
```

اگر Due Hard باشد:

```text
E_j + age_j <= D_j + M_j(1-p_j)
```

## 13. Fixed/Frozen Jobs

برای Job ثابت:

```text
p_j = 1
x_j,m(j) = 1
S_j = s_fix_j
```

Replanning مدل جدا ندارد؛ فقط State عوض می‌شود.

---

# بخش B — تابع هدف عملیاتی hierarchical_v3

## 14. تعریف صحیح Customer Shortage

برای Product `p`:

```text
short_p   = max(0, d_p - I_p^F - Q_p^F)
surplus_p = max(0, I_p^F + Q_p^F - d_p)
```

`I_p^F` موجودی Final قابل‌استفاده و `Q_p^F` خروجی Final زمان‌بندی‌شده است.

Total Shortage:

```text
sum_p short_p + direct_shortage + rework_shortage
```

Masterهای upstream دوباره به‌عنوان Customer Shortage شمرده نمی‌شوند.

## 15. Fairness کمبود

```text
r_p = short_p / max(1,d_p)
Fairness = max_p r_p
```

بعد از کمینه‌شدن Total Shortage، بدترین نسبت کمبود کمینه می‌شود.

## 16. Production Utility

اگر `s_p` Surplus و `k_p` Target باشد:

```text
U_p = alpha * min(s_p,k_p)
      + beta * max(0,s_p-k_p)
U = sum_p U_p
```

که باید:

```text
0 <= beta <= alpha
```

باشد.

این Utility فقط برای **Surplus** است؛ Demand Service در Levelهای قبل کنترل شده است.

## 17. ترتیب کامل v3

برای Schedule معتبر، Tuple زیر Lexicographically مقایسه می‌شود:

```text
(
  total_service_shortage,
  max_shortage_ratio,
  -production_utility,
  total_tardiness,
  extension_cost,
  emergency_batches,
  C_contamination_batches,
  weighing_relief_violations,
  heavy_adjacencies,
  baseline_machine_changes,
  baseline_start_deviation,
  sequence_setup,
  makespan
)
```

هر Level پایین‌تر فقط وقتی بررسی می‌شود که Levelهای قبل مساوی/فیکس باشند.

مثال: برنامه با Shortage صفر و Setup زیاد، از برنامه با یک Batch Shortage و Setup صفر بهتر است؛ Setup نمی‌تواند Customer Service را «بخرد».

---

## 18. Tier Cost 420/440/460/480

هر Shift nominal یک Tier انتخاب می‌کند. حتی اگر Downtime آن Shift را به چند Window تقسیم کند، همه آن Windowها به همان Shift nominal map می‌شوند.

در Exact v5، End Jobهای آن Shift باید داخل End Point Tier انتخاب‌شده باشند و Level 5 مجموع Cost Tierها را کمینه می‌کند.

در Hybrid نیز همان تابع Accounting بعد از Schedule استفاده می‌شود.

---

## 19. Emergency و Contamination

طبق Config فعلی، مواردی مانند BINVX روی C یا بعضی Line Reworkها در مسیر اضطراری، به‌صورت Soft Metric ثبت می‌شوند؛ اگر Emergency Switch خاموش باشد اصلاً Eligible نیستند.

C-contamination نیز جدا از Emergency شمرده می‌شود.

---

## 20. Heavy / Master-2 Relief

Rule واقعی فقط Heavy-Heavy مستقیم نیست.

v5 روی Sequence هر Mixer یک State باینری نگه می‌دارد:

```text
heavy_seen_since_last_Master2
```

- شروع Sequence: صفر؛
- Heavy: State=1؛
- Master 2: Reset به صفر؛
- Semi-heavy و Jobهای دیگر: State را حفظ می‌کنند؛
- Heavy جدید وقتی State قبلاً 1 است → یک `weighing_relief_violation`.

Immediate Heavy-Heavy جداگانه در Level بعدی شمرده می‌شود.

---

## 21. Stability در Replan

بعد از KPIهای مهم‌تر، مدل کمینه می‌کند:

1. تعداد تغییر Mixer نسبت به Baseline؛
2. مجموع انحراف Start Time.

Jobهای Frozen از ابتدا Hard هستند و اصلاً قابل‌تغییر نیستند.

---

# بخش C — Exact MILP v5

## 22. چرا Staged Solve؟

یک Weighted Sum نمی‌تواند تضمین کند که مثلاً Setup کمتر هرگز Shortage را جبران نکند. بنابراین v5 یک Solve بزرگ با Weightهای خیلی بزرگ نیست؛ 13 Solve سلسله‌مراتبی انجام می‌دهد.

در Stage `k`:

1. Objective همان Level تنظیم می‌شود؛
2. HiGHS Solve می‌شود؛
3. Status، Value، MIP Gap و Time ثبت می‌شود؛
4. فقط اگر Stage Proven باشد، مقدار Optimum با Tolerance عددی Fix می‌شود؛
5. سپس Stage بعدی Solve می‌شود.

اگر Stage فعلی Proven نشود، Solver **متوقف می‌شود** و به Stage پایین‌تر نمی‌رود.

## 23. Time Budget و Proof

کل 13 Stage یک `solver_time_limit_sec` مشترک دارند.

Configهای اصلی:

```yaml
lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

Default به‌صورت Proof-oriented است.

## 24. Statusهای Exact v5

### `OPTIMAL_LEXICOGRAPHIC`

یعنی همه 13 Stage تحت معیار Proof تنظیم‌شده Proven شده‌اند.

### `LEXICOGRAPHIC_LIMIT_REACHED`

یعنی یک Incumbent معتبر داریم، اما Stage فعلی قبل از Proof متوقف شده است. این **Global Lexicographic Optimum نیست**.

جزئیات هر Stage در:

```text
kpis.lexicographic_stages
```

ثبت می‌شود.

---

# بخش D — روش حل نمونه‌های بزرگ

## 25. Hierarchical Multi-start Gap Insertion

برای نمونه‌های بزرگ:

1. Fixed/Frozenها اول قرار می‌گیرند؛
2. فقط Jobهای predecessor-ready وارد Candidate Set می‌شوند؛
3. برای هر Job، Holeهای قبل/بین/بعد Jobهای موجود روی همه ماشین‌های Eligible بررسی می‌شوند؛
4. Release/Aging/Setup/Window/Frozen Successor کنترل می‌شود؛
5. با Seedهای کنترل‌شده Candidateهای مختلف ساخته می‌شود؛
6. **هر Candidate کامل** با v3 Tuple رتبه‌بندی می‌شود.

Constructor برای سرعت از Signalهای محلی استفاده می‌کند، ولی انتخاب نهایی Candidate با Scalar قدیمی انجام نمی‌شود.

## 26. Local Search و Cross-machine

در `hierarchical_search.py` هر Move با Feasibility Reconstruction کامل بررسی می‌شود.

تفاوت مهم نسخه جدید:

Candidate Move مستقیماً با `hierarchical_v3` انتخاب می‌شود. بنابراین اگر یک Move از نظر Policy بهتر باشد ولی Scalar تاریخی آن بدتر شود، Move از دست نمی‌رود.

## 27. Pair Swap

Pair Swap نیز دقیقاً همین Semantics را دارد: انتخاب Move بر اساس v3 Key، نه Weighted Scalar.

## 28. LNS

LNS بخشی مرتبط از Schedule را آزاد می‌کند و بقیه را در Mixer/Start فعلی Fix می‌کند؛ سپس همان Gap Insertion آن Neighborhood را Repair می‌کند.

Neighborhoodها شامل:

- Tardy/Latest jobs؛
- Setup-heavy boundary؛
- Product route؛
- Machine block.

Candidate فقط وقتی Accept می‌شود که Full v3 Key بدتر نشود.

---

# بخش E — انتخاب خودکار Solver

## 29. Auto Routing

`solve_auto` قبل از Solve، تعداد Jobها و تخمین Arcهای Sequence را می‌سنجد.

- Hierarchical و کوچک/متوسط → Exact v5؛
- Hierarchical و بزرگ → Hierarchical Hybrid؛
- Legacy Weighted و کوچک → v4؛
- Legacy Weighted و بزرگ → Legacy Hybrid.

Thresholdها در Scenario قابل تنظیم‌اند.

---

# بخش F — Legacy MILP v4

## 30. نقش v4

v4 حذف نشده چون برای Regression تاریخی لازم است.

`objective_mode: legacy_weighted` همان Weighted Scalar قدیمی را Exact حل می‌کند.

اگر v4 بگوید `OPTIMAL`، این فقط Proof همان Scalar است؛ هیچ ارتباطی با Proof تابع هدف v3 ندارد.

---

# بخش G — Validator مستقل

## 31. Validation Boundary

بعد از هر Solver، Validator جداگانه بررسی می‌کند:

- هر Job دقیقاً Scheduled یا Unscheduled باشد؛
- Eligibility؛
- Duration و Lot Limit؛
- Window/Downtime؛
- Overlap و Setup؛
- Release؛
- Route Precedence و Aging؛
- Special Spacing؛
- Fixed/Frozen Identity/Mixer/Start؛
- Rowهای malformed/unknown.

اگر Error سخت وجود داشته باشد، `solve_auto` نتیجه را `VALIDATION_FAILED` می‌کند.

---

## 32. Workflow Replanning

در خرابی/تغییر وضعیت:

1. وضعیت فعلی خوانده می‌شود؛
2. Jobهای انجام‌شده/متعهد در Baseline/Fixed ثبت می‌شوند؛
3. Freeze Boundary تعیین می‌شود؛
4. Demand/Inventory/Release/Downtime به‌روز می‌شوند؛
5. همان Pipeline عادی Solve می‌شود؛
6. فقط Plan معتبر Publish می‌شود.

مدل Replanning جداگانه‌ای وجود ندارد.

---

## 33. محدودیت‌های فعلی مدل

حتی با Exact v5، این موارد بدون Data معتبر کارخانه نباید Hard Constraint قطعی تلقی شوند:

- BOM و مصرف Real-time مواد؛
- ظرفیت اتاق توزین؛
- ظرفیت Aging/Pallet Floor؛
- QC/Lab release capacity؛
- محدودیت Crew/Skill؛
- Energy/Peak Power؛
- Setup Matrix کامل Recipe-to-Recipe؛
- Shelf-life/Expiry Dynamics؛
- Demand Checkpoint در هر Shift؛
- Costهای واقعی Overtime/Emergency؛
- Joint Optimization موجودی مشترک بین Routeها.

این‌ها Extension Point صریح هستند، نه فرض مخفی.

---

## 34. قبل از استفاده کارخانه‌ای

لازم است:

1. Master Data version/freeze شود؛
2. Data Issueهای P0 حل شوند؛
3. Heavy/Semi-heavy/Master-2 و Emergency-C تأیید شوند؛
4. Priority، Surplus Target و Tier Cost با Plannerها calibrate شوند؛
5. Test Suite روی Runner مطمئن اجرا شود؛
6. حداقل 4–8 هفته Historical Replay انجام شود؛
7. Replan برای Breakdown/Material Delay تست شود؛
8. Shadow Planning انجام و Override Reason ثبت شود؛
9. Runtime/Quality Target روی Hardware هدف مشخص شود؛
10. بعد از تأیید Data/Constraint Fidelity سیستم Release شود.

Exact بودن یک نمونه کوچک یا Feasible بودن داده Synthetic به‌تنهایی Production Certificate نیست.
