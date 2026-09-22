# مشخصات مدل و روش حل Banbury APS — نسخه v2.4.1-dev

این سند مرجع فارسی مدل فعلی است و باید با `MODEL.md` هم‌معنا باشد. وضعیت ممیزی و کارهای باز branch در `AUDIT_PROGRESS_2026_09_22_FA.md` ثبت می‌شود.

مدل فعلی چهار لایه اصلی دارد:

1. **Policy عملیاتی `hierarchical_v3`** با ترتیب Lexicographic سخت؛
2. **Exact MILP v5** برای نمونه‌های قابل‌حل و domainهای پشتیبانی‌شده؛
3. **Hierarchical Hybrid** شامل Multi-start، Local Search، Pair Swap و LNS برای نمونه‌های بزرگ پشتیبانی‌شده؛
4. **MILP v4 / legacy hybrid** فقط برای بازتولید `legacy_weighted` قدیمی.

هیچ Solver Status به‌تنهایی مجوز انتشار برنامه نیست؛ هر Candidate موفق باید از `validate_result(...)` مستقل عبور کند.

---

## 1. مسئله برنامه‌ریزی

در هر Planning Event، سیستم Demand، Inventory قابل‌استفاده و State جاری کارخانه را به مجموعه‌ای از Priority/Lotهای اجرایی روی Banburyهای `A/B/C` تبدیل می‌کند.

تصمیم‌های اصلی:

- کدام Job اختیاری تولید شود؛
- روی کدام Mixer؛
- داخل کدام Effective Window؛
- Start/End؛
- ترتیب Jobها روی ماشین؛
- رعایت Route، Precedence، Aging و Release؛
- Setup/Cleaning و فاصله‌های خاص؛
- Downtime و Shift Extension؛
- Emergency Routing و Soft Policyها؛
- حفظ Frozen Commitments هنگام Replanning.

واحد مدل یک Job/Lot اجرایی است، نه الزاماً کل Demand روزانه یک Product.

---

## 2. لایه‌های ورودی

### 2.1 `plant.yaml`

اطلاعات کم‌تغییر کارخانه:

- Mixerها؛
- Compound Typeها؛
- Processing Time روی هر Mixer؛
- Aging؛
- Routeها؛
- `route_stage_coefficients`؛
- Lot Limitها؛
- Eligibility و Overrideها؛
- Setup/Cleaning Ruleها؛
- Rework Mapping/Cap؛
- Heavy/Semi-heavy Classification؛
- Legacy objective weights.

### 2.2 Scenario

State هر Run:

- Horizon و Due؛
- Customer Demand؛
- Usable Inventory؛
- Product Priority؛
- Release/Block مواد؛
- Shift، Extension Tier و Downtime؛
- Baseline/Freeze/Fixed Jobs؛
- Emergency Switchها؛
- Production Utility Policy؛
- Solver/Proof/Search Budget Controls.

### 2.3 Input Integrity

Preflight/Scenario Preparation قبل از ساخت Solver موارد malformed را Fail Fast می‌کند؛ از جمله:

- Product/Compound/Machine ناشناخته؛
- Calendar نامعتبر؛
- Reference اشتباه؛
- Batch Fractional جایی که Batch باید integer باشد؛
- مقدار `NaN` یا `Inf`؛
- Coefficient/Limit/Policy Range نامعتبر.

---

## 3. آماده‌سازی Scenario

### 3.1 Route-safe Surplus

اگر `production_utility_policy.enabled=false` باشد، Production Target همان Demand است.

اگر فعال باشد:

- Demand اصلی مشتری در `_service_demand_by_product` نگه داشته می‌شود؛
- `demand_by_product` فقط تا یک Production Cap محدود expand می‌شود؛
- سپس Route Generation عادی اجرا می‌شود؛
- بنابراین Surplus Final بدون Master/Aging/Precedence لازم ساخته نمی‌شود.

در پیاده‌سازی فعلی باید `allow_unmet: true` باشد؛ در غیر این صورت lotهای surplus به‌اشتباه Hard Mandatory می‌شدند و سیستم عمداً Fail Fast می‌کند.

### 3.2 Shared Inventory

اگر چند Product یک Intermediate مشترک داشته باشند، ترتیب مصرف Inventory deterministic است:

1. `product_priority` بالاتر؛
2. Due زودتر؛
3. ترتیب ورودی.

این Policy Allocation صریح است، نه Joint Global Inventory Optimization.

### 3.3 Shift Extension + Downtime

ابتدا Nominal Shift در صورت فعال بودن Policy تا بیشترین Tier مجاز expand می‌شود؛ سپس Downtime کم می‌شود و ممکن است یک Shift به چند Effective Window تقسیم شود.

Tierها باید:

- Base Tier با `extra_sec=0,cost=0` داشته باشند؛
- finite و nonnegative باشند؛
- `extra_sec` یکتا و صعودی باشد؛
- Cost با Tier بزرگ‌تر کاهش پیدا نکند.

### 3.4 Freeze

`fixed_jobs` صریح با Jobهای Baseline که قبل از `freeze_until_sec` شروع می‌شوند merge می‌شود. Job Frozen باید Identity، Machine و Start خود را حفظ کند.

---

## 4. Route-aware Job Generation

برای Route محصول `p`:

```text
c1 -> c2 -> ... -> cK
```

ضریب `gamma_pk` تعداد Batch Compound مرحله `k` به‌ازای یک Final-equivalent Product Batch است.

در هر Stage از پایین به بالا:

```text
gross_k = ceil(downstream_final_equivalent * gamma_pk)
inv_k   = min(inventory_remaining_ck, gross_k)
net_k   = gross_k - inv_k
next_equivalent = net_k / gamma_pk
```

سپس:

1. Inventory کسر می‌شود؛
2. Residual Requirement upstream می‌رود؛
3. Quantity با Lot Limit تقسیم می‌شود؛
4. بین Lotهای Stageهای مجاور بر اساس overlap در Final-equivalent range، Precedence Arc ساخته می‌شود.

این کار در Routeهای non-1:1 از match ساده `L1 -> L1` صحیح‌تر است.

---

## 5. Lot Limit و Duration

Lot Limit اجرایی حداقلِ:

- Technical Priority Cap؛
- بیشترین مقدار قابل‌جاگیری در حداقل یک Effective Window واجدشرایط

است.

برای Job `j` روی Mixer `m`:

```text
d_jm = q_j * t_cm
       + max(0,q_j-1) * inter_batch_gap_c
       + embedded_cleaning_jm
```

Job عمداً بین دو Availability Window شکسته نمی‌شود.

---

## 6. Machine Eligibility

Eligibility بیرون Solver و به‌صورت Policy مرکزی تعریف می‌شود.

نمونه Ruleهای فعلی:

- A: Final ندارد؛
- Process Rework فقط A؛
- BHLVX فقط A؛
- B: Finals/Special Types و Masterهای مجاز؛
- C: Compoundهای تعریف‌شده؛
- BINVX روی C فقط با Emergency Switch؛
- Line Rework روی B فقط با Emergency Switch؛
- `eligibility_overrides` در صورت تعریف، Policy پیش‌فرض را override می‌کند.

`feasible_machines(...)` علاوه بر Eligibility فنی، fit شدن داخل Effective Window را هم در نظر می‌گیرد.

---

## 7. Precedence، Aging و Special Spacing

برای Arc `(i,j)`:

```text
p_j <= p_i
S_j >= E_i + l_ij - M_ij(1-p_j)
```

`l_ij` معمولاً Aging upstream است و در موارد خاص فاصله ویژه Final نیز وارد می‌شود.

قبل از ساخت Exact Model، Earliest/Latest Boundها روی DAG propagate می‌شوند تا Window/Assignment/Sequence Arc غیرممکن حذف و Big-Mها tighter شوند.

---

# بخش A — Hard Feasibility

## 8. متغیرهای اصلی Exact

- `p_j`: Presence؛
- `u_j`: Missing Optional Job؛
- `x_jm`: Machine Assignment؛
- `z_jmw`: Window Choice؛
- `S_j,E_j`: Start/End؛
- `T_j`: Tardiness؛
- `y_ijm`: Immediate Sequence Arc؛
- Source/Sink؛
- `Cmax`: Makespan.

MILP v5 علاوه بر این‌ها Shortage/Surplus/Fairness/Tier/Weighing/Stability variables دارد.

## 9. Presence، Assignment و Window

```text
p_j + u_j = 1
sum_m x_jm = p_j
sum_w z_jmw = x_jm
```

Mandatory/Frozen Job با `p_j=1` مجبور می‌شود.

## 10. Duration و Release

```text
E_j - S_j = sum_m d_jm x_jm
S_j >= r_j p_j
```

## 11. Window Containment

اگر `z_jmw=1` باشد Job باید کامل داخل همان Effective Window جا شود. Boundهای Job-specific برای کاهش Big-M استفاده می‌شوند.

## 12. Sequence و Setup

برای Arc انتخاب‌شده `(i,j,m)`:

```text
S_j >= E_i + delta_ijm - M_ijm(1-y_ijm)
```

بنابراین Overlap حذف و Setup/Cleaning Capacity رزرو می‌شود.

## 13. Tardiness و Hard Due

Soft Due:

```text
T_j >= E_j + age_j - D_j - M_j(1-p_j)
T_j >= 0
```

Hard Due:

```text
E_j + age_j <= D_j + M_j(1-p_j)
```

### قرارداد فعلی Backend برای Hard Due

`hard_due_dates=true` یک Feasibility Contract است، نه Weight بزرگ‌تر برای Tardiness.

- Exact MILP این Bound را native enforce می‌کند؛
- `heuristic/hybrid/matheuristic/local` فعلاً Hard Due را Fail Fast رد می‌کنند چون همه insertion/rebuild moveها این Upper Bound را native ندارند؛
- `engine:auto` برای Hard Due، حتی بالاتر از Exact Thresholdها، Exact را force می‌کند.

تا زمانی که Native Heuristic Support اضافه نشود، این Exact-only Contract رفتار ایمن و رسمی است.

## 14. Fixed/Frozen

برای Job ثابت:

```text
p_j = 1
x_j,m(j) = 1
S_j = s_fix_j
```

Replanning مدل جدا ندارد؛ همان مدل با State جدید اجرا می‌شود.

---

# بخش B — `hierarchical_v3`

## 15. Customer Service در واحد Final-equivalent

برای Product `p`:

- `d_p`: Customer Demand؛
- `I_p^F`: Inventory Final که **واقعاً در Canonical Job Generation به Product p تخصیص یافته** و به Final-equivalent تبدیل شده؛
- `Q_p^F`: Scheduled Final Output که با Final-stage coefficient به Product-equivalent تبدیل شده است.

```text
short_p   = max(0, d_p - I_p^F - Q_p^F)
surplus_p = max(0, I_p^F + Q_p^F - d_p)
```

Total Service Shortage:

```text
sum_p short_p + direct_shortage + rework_shortage
```

Masterهای upstream دوباره به‌عنوان Customer Shortage شمرده نمی‌شوند.

### چرا Raw Final Inventory کافی نیست؟

اگر دو Product یک Final Compound مشترک داشته باشند، نمی‌توان `usable_inventory[final]` را برای هر دو مستقل credit کرد. Generator آن Inventory را به ترتیب deterministic مصرف کرده است؛ Audit باید Allocation واقعی را از Canonical Job Universe بازسازی کند.

همچنین اگر Final-stage coefficient برابر 1 نباشد، Raw Final Batch Quantity برابر Customer-equivalent Output نیست.

`banbury_aps/service_accounting.py` این تبدیل‌ها را برای Independent Audit مرکزی کرده است.

### Guard موقت Solver

Independent Audit دو حالت زیر را درست حساب می‌کند، اما Native Exact/Heuristic هنوز در این دو edge domain parity کامل ندارند:

1. Positive Final Inventory مشترک بین چند Product دارای Demand؛
2. Final-stage coefficient غیر از `1.0`.

Public solve path فعلاً این دو حالت را **Fail Fast** می‌کند تا Solver یک Service Definition و Validator/Audit تعریف دیگری نداشته باشند. این Guard محدودیت تجاری نیست؛ Technical Debt ثبت‌شده است.

## 16. Fairness

```text
r_p = short_p / max(1,d_p)
Fairness = max_p r_p
```

بعد از کمینه‌کردن Total Shortage، بدترین نسبت کمبود کمینه می‌شود.

## 17. Production Utility

برای `s_p = surplus_p` و Target `k_p`:

```text
U_p = alpha * min(s_p,k_p)
      + beta * max(0,s_p-k_p)
U = sum_p U_p
```

با:

```text
0 <= beta <= alpha
```

Model در Level سوم `-U` را minimize می‌کند. Demand Service در Levelهای قبل محافظت شده است.

## 18. Shift Extension Cost

هر Nominal Shift یک Tier دارد. Windowهای حاصل از Downtime دوباره به همان Nominal Shift map می‌شوند. Cost Tier در Level 5 قرار دارد.

## 19. Emergency / C Contamination

Metricهای فعلی شامل موارد مجاز/فعال‌شده‌ای مثل:

- BINVX روی C؛
- Line Rework روی B؛
- Compoundهای contamination-sensitive روی C

هستند.

این‌ها در صورت فعال بودن Emergency Switch Soft Objective هستند، نه Hard Infeasibility.

## 20. Heavy / Master-2 — تفاوت Implementation و Plant Fact

Implementation جدید یک State به شکل زیر دارد:

```text
heavy_seen_since_last_Master2
```

رفتار فعلی در بخش‌هایی از v5/audit:

- شروع Path: clear؛
- Heavy: set؛
- Master 2: reset؛
- Other/Semi-heavy: carry؛
- ورود Heavy جدید وقتی State set است: یک violation.

Immediate Heavy-to-Heavy نیز جداگانه شمرده می‌شود.

### ابهام Scope

Source Traceability اولیه صریحاً Rule تاریخی را «پشت‌سرهم نیامدن Heavy/Semi-heavy **روی A**» ثبت کرده است. بنابراین Global شدن State در بخش‌هایی از v5/audit هنوز Plant Fact تأییدشده نیست.

دو موضوع باید با Plant Owner resolve شوند:

1. Rule فقط A است یا هر Mixer مجاز؟
2. Semi-heavy خودش Violation ایجاد می‌کند، State را carry می‌کند یا فقط در Legacy Penalty بوده؟

تا آن زمان باید این اختلاف در `DATA_ISSUES.md` باز بماند و رفتار کد به‌عنوان Implementation Interpretation گزارش شود، نه حقیقت قطعی کارخانه.

## 21. Stability

برای Baseline Schedule:

- تعداد Machine Change؛
- مجموع Absolute Start Deviation

محاسبه می‌شود. Frozen Job Hard Fixed باقی می‌ماند.

## 22. ترتیب کامل Policy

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

کوچک‌تر بهتر است و Level پایین‌تر نمی‌تواند بدترشدن Level بالاتر را جبران کند.

Failed Solver Result اصلاً Candidate Policy محسوب نمی‌شود و Fake Policy Key نمی‌گیرد.

---

# بخش C — Exact MILP v5

## 23. Staged Lexicographic Solve

v5 Hard Model را می‌سازد و Objectiveها را مرحله‌ای حل می‌کند.

برای هر Stage nontrivial:

1. Objective Stage تنظیم می‌شود؛
2. HiGHS با Remaining Shared Wall Budget اجرا می‌شود؛
3. Value/Status/Gap/Time ثبت می‌شود؛
4. اگر Stage تحت Contract مربوطه بسته شد، یک Fixing Band اضافه می‌شود؛
5. Stage بعدی اجرا می‌شود؛
6. اگر Stage بسته نشود، Solver همان‌جا متوقف می‌شود و Lower Stageها اجرا نمی‌شوند.

## 24. Proof Controls

```yaml
solver_time_limit_sec: 120
lexicographic_mip_rel_gap: 0.0
lexicographic_proof_gap: 1.0e-9
lexicographic_fix_tolerance: 1.0e-7
allow_approximate_lexicographic_proof: false
```

Strict Mode nonzero MIP Gap را بدون Opt-in رد می‌کند.

Approximate Opt-in فقط **اجازه** است؛ اگر همه Stageها واقعاً با Exact Criterion بسته شوند، Result همچنان Exact گزارش می‌شود.

## 25. Exact Status

- `OPTIMAL_LEXICOGRAPHIC`: همه Stageها واقعاً Exact Criterion را پاس کرده‌اند؛
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: همه Stageها فقط با Approximate Criterion مجاز بسته شده‌اند؛ Exact Claim نداریم؛
- `LEXICOGRAPHIC_LIMIT_REACHED`: Feasible Partial-proof Incumbent؛ Lower Stageهای بعدی اجرا نشده‌اند؛
- Failure/Infeasibility قبل از Incumbent موفق با Solver Status خودش حفظ می‌شود.

`kpis.lexicographic_stages` Proof Ledger است.

## 26. Auto Routing

حالت عادی:

- hierarchical + زیر Threshold → v5؛
- hierarchical + بالای Threshold → hierarchical hybrid؛
- legacy + زیر Threshold → v4؛
- legacy + بالای Threshold → legacy hybrid.

Contract Overrideها می‌توانند Threshold را کنار بزنند. فعلاً Hard Due، Exact را force می‌کند. Edge-domainهای unsupported Service Accounting قبل از Solver Fail Fast می‌شوند.

---

# بخش D — Large-instance Hybrid

## 27. Multi-start Gap Insertion

Hybrid ابتدا Fixed/Frozen Work را قرار می‌دهد و Jobهای Ready را در Gapهای feasible قبل/بین/بعد Jobهای موجود insert می‌کند.

Feasibility Check شامل:

- Effective Calendar/Downtime؛
- Release؛
- Precedence/Aging؛
- Successor Commitment؛
- Eligibility؛
- Duration؛
- Setup before/after؛
- Baseline/Emergency context.

Candidateهای Successful کامل با کلید v3 rank می‌شوند.

## 28. Policy-native Local Search / Pair Swap

Neighborhoodهای اصلی:

- Same-machine relocation؛
- Cross-machine relocation؛
- Same-machine Pair Swap.

در hierarchical mode، Candidate Move مستقیماً با v3 انتخاب می‌شود؛ Legacy Scalar نمی‌تواند یک حرکت بهتر از نظر Service/Fairness را فقط به‌خاطر Score قدیمی رد کند.

## 29. LNS

LNS یک Subset مرتبط از Jobهای movable را آزاد می‌کند، Complement را روی Machine/Start فعلی ثابت نگه می‌دارد و با همان Repair Constructor بازسازی می‌کند.

Destroy Familyها شامل Tardy/Latest، Setup-heavy Boundary، Product Route و Machine Block هستند. Candidate فقط با Non-worse Full Policy Key قبول می‌شود.

## 30. Shared Hybrid Wall Budget

`solver_time_limit_sec` برای hierarchical hybrid یک **Phase-admission Budget** مشترک است:

1. Candidate صفر همیشه Attempt می‌شود؛
2. قبل از Candidate/Phase بعدی elapsed time چک می‌شود؛
3. بعد از Exhaustion هیچ Phase جدید شروع نمی‌شود؛
4. Phase شروع‌شده atomic تمام می‌شود؛
5. Overrun آخرین Phase ثبت می‌شود؛
6. `solve_seconds` زمان کل Portfolio را گزارش می‌کند؛
7. `evaluated_candidates` ممکن است کمتر از requested maximum باشد.

این هنوز Preemptive Hard Deadline داخل Local/LNS نیست. برای SLA سخت باید Inner Loopها deadline-aware شوند.

---

# بخش E — Legacy Benchmark

## 31. MILP v4

`legacy_weighted` عمداً روی v4 باقی مانده است تا Benchmarkهای تاریخی قابل‌بازتولید بمانند.

`OPTIMAL` در v4 فقط همان Weighted Scalar قدیمی را ثابت می‌کند و به معنای `hierarchical_v3` optimality نیست.

---

# بخش F — Independent Validation و Release

## 32. Validator

Validator Canonical Job Universe را دوباره می‌سازد و مستقل بررسی می‌کند:

- Row Structure؛
- Missing/Duplicate Scheduled/Unscheduled ID؛
- Coverage Exactly Once؛
- Canonical Product/Compound/Stage/Quantity؛
- Type/Source در صورت output؛
- finite بودن Start/End/KPIها؛
- Duration؛
- Ready-after-age؛
- Due/Tardiness؛
- Shift Index؛
- Eligibility؛
- Lot Limit؛
- Effective Window و Downtime؛
- Sequence Setup/Non-overlap؛
- Release؛
- Precedence/Aging/Special Spacing؛
- Frozen Identity/Machine/Start؛
- Batch Accounting.

`NaN`/`Inf` یا Row malformed نباید Validator را crash کند؛ باید Error برگرداند.

## 33. Solver Status vs Validation Status

دو حالت جدا هستند:

### Solver Success ولی Validator Fail

- `success=false`؛
- Status = `VALIDATION_FAILED`؛
- Result قابل release نیست.

### Solver خودش Failure/Infeasible

- Solver Status اصلی حفظ می‌شود؛
- Validation فقط Diagnostic است؛
- `VALIDATION_FAILED` Root Cause را mask نمی‌کند؛
- Policy Key ساختگی تولید نمی‌شود.

`release_eligible` نیازمند Solver Success + Validator Valid است.

## 34. Replanning

در Event خرابی/تغییر:

1. Plant State مشاهده می‌شود؛
2. Completed/Committed Work در Baseline/Fixed نگه داشته می‌شود؛
3. Freeze Boundary تنظیم می‌شود؛
4. Remaining Demand/Inventory/Release/Downtime update می‌شود؛
5. همان Preparation + Solver Portfolio + Validator اجرا می‌شود؛
6. فقط Result release-eligible منتشر می‌شود؛
7. Service/Stability/Extension/Proof/Runtime KPIs نگه داشته می‌شوند.

Breakdown Model جداگانه‌ای وجود ندارد که از Base Model diverge شود.

---

## 35. مرزهای فعلی مدل و Production Gate

### Data/Resourceهایی که هنوز ورودی authoritative ندارند

- Raw-material BOM و Real-time Stock Consumption؛
- Weighing-room Capacity؛
- Pallet/Aging-floor Capacity؛
- QC/Lab Capacity؛
- Operator Skill؛
- Energy/Peak Power؛
- Setup Matrix کامل؛
- Stochastic Breakdown Distribution؛
- Shelf-life/Expiry؛
- Demand Checkpoint per Shift؛
- Cost Calibration واقعی؛
- Joint Global Shared-inventory Optimization.

### Implementation gapهای فعلی

- Native exact/heuristic parity برای Shared Positive Final Inventory؛
- Native exact/heuristic parity برای Final-stage coefficient غیر۱؛
- Native Hard-due feasibility داخل Heuristic/Local Search؛
- Scope تأییدشده Heavy/Master-2 و نقش Semi-heavy؛
- Preemptive Inner-loop Deadline برای Hybrid SLA سخت.

### قبل از Automatic Production Release

1. P0 ambiguityها resolve یا formally accepted شوند؛
2. Domain guardها بسته یا صریحاً در Deployment Scope پذیرفته شوند؛
3. Heavy/Master-2 Scope با کارخانه تأیید شود؛
4. Full Regression Suite روی Runner معتبر در Release Commit اجرا و پاس شود؛
5. 4–8 هفته Historical Replay انجام شود؛
6. Disruption/Replanning replay پاس شود؛
7. Planner Shadow Run و Override Reason ثبت شود؛
8. Runtime SLA روی Target Hardware سنجیده شود؛
9. Rollback/Manual Override تعریف شود.

در Snapshot ممیزی 22 سپتامبر 2026، GitHub Actions قبل از تخصیص Runner/Step Fail شده (`steps=[]`, `runner_id=0`)، بنابراین هیچ ادعای Full-suite Pass فعلی وجود ندارد.

Synthetic Result و Small-instance Exact Proof فقط Development Evidence هستند، نه Production Certificate.

برای جزئیات بیشتر ببینید:

- `MODEL.md`
- `OBJECTIVE_POLICY_V22.md`
- `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`
- `CONFIGURATION.md`
- `VALIDATION.md`
- `DATA_ISSUES.md`
- `DEPLOYMENT_CHECKLIST.md`
- `AUDIT_PROGRESS_2026_09_22_FA.md`
