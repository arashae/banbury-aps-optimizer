# مشخصات کامل مدل برنامه‌ریزی بنبوری — نسخه v2.2

این سند، مرجع فارسی مدل است و توضیح می‌دهد مسئله دقیقاً چیست، ورودی‌ها چه هستند، تصمیم‌ها چه هستند، محدودیت‌ها چگونه اعمال می‌شوند، تابع هدف چه معنایی دارد، تفاوت Solverهای مختلف چیست و کدام بخش‌ها هنوز نیاز به داده واقعی کارخانه دارند.

---

## 1. تعریف مسئله

هدف سیستم این است که تقاضای روزانه محصولات/کامپاندها را با استفاده از سه میکسر A، B و C به یک برنامه اجرایی تبدیل کند.

برنامه باید مشخص کند:

- چه کامپاندی تولید شود؛
- روی کدام میکسر؛
- با چند batch در هر priority؛
- چه زمانی شروع و تمام شود؛
- چه زمانی بعد از Aging قابل مصرف downstream باشد؛
- چه بخش‌هایی از برنامه در Replan ثابت بمانند؛
- در کمبود ظرفیت کدام تقاضاها اولویت بیشتری دارند؛
- چگونه setup، cleaning، overtime و استفاده اضطراری از ماشین‌ها کنترل شوند.

---

## 2. افق برنامه‌ریزی

در وضعیت فعلی تقاضا **روزانه/پایان روز** در نظر گرفته می‌شود.

یعنی مثلاً اگر JKU=194 باشد، هدف این است که نیاز مربوط به JKU تا due تعریف‌شده در افق تأمین شود؛ مدل فعلاً الزام مستقلی برای «تا پایان شیفت اول X batch و تا پایان شیفت دوم Y batch» ندارد.

اگر در آینده Demand per Shift لازم شود، باید due checkpointهای جداگانه تعریف شوند؛ این تغییر با معماری فعلی قابل انجام است و نیاز به بازنویسی کل مدل ندارد.

---

## 3. ساختار مسیر تولید

برای هر محصول یک Route تعریف شده است. مثال:

`CJKUX -> DJKUW -> GJKUW`

هر مرحله می‌تواند:

- زمان پردازش متفاوت روی ماشین‌ها داشته باشد؛
- Aging داشته باشد؛
- محدودیت اندازه priority داشته باشد؛
- eligibility متفاوت داشته باشد.

تقاضای Final به عقب در Route پخش می‌شود و با inventory هر مرحله net می‌شود.

---

## 4. موجودی قابل استفاده

فقط inventory واقعاً قابل مصرف باید وارد `usable_inventory` شود.

نباید موارد زیر به‌عنوان usable در نظر گرفته شوند:

- unaged؛
- Hold؛
- Rejected؛
- Isolated؛
- Reserved؛
- Expired.

برای intermediate مشترک مثل BHLVX که HTU/ILU/IRU همگی مصرف می‌کنند، allocation به این ترتیب انجام می‌شود:

1. `product_priority` بیشتر؛
2. due زودتر؛
3. ترتیب اصلی ورودی.

این تصمیم برای جلوگیری از مصرف تصادفی inventory بر اساس ترتیب YAML است.

---

## 5. Batch و Priority

واحد اصلی برنامه‌ریزی job/priority است، نه لزوماً کل تقاضای روزانه.

اگر یک تقاضا از سقف Priority بزرگ‌تر باشد، مدل آن را به چند Priority تقسیم می‌کند.

نمونه محدودیت‌های فعلی:

- Final معمولی: حداکثر 60 batch؛
- GIKUW/GILUW/GJKVW: حداکثر 8؛
- BHLVX: حداکثر 11؛
- CIKUX/DIKUX: فعلاً 20؛
- Line Rework: حداکثر 30.

علاوه بر Rule، اندازه Priority باید در حدی باشد که داخل یک availability window قابل اجرا باشد.

---

## 6. زمان پردازش

برای job `j` روی mixer `m`:

`duration = qty * mix_time + inter_batch_gap + embedded_cleaning`

Cleaningهایی که به‌طور قطعی همراه job هستند می‌توانند داخل duration منظور شوند.

Setupهای وابسته به sequence بین دو job جداگانه محاسبه می‌شوند.

---

## 7. Eligibility ماشین‌ها

قواعد eligibility در یک لایه مستقل از Solver نگهداری می‌شوند.

نمونه policy فعلی:

- A: Final تولید نمی‌کند؛
- Process Rework روی A؛
- BHLVX فقط A؛
- B: Final/CQR/900/MSL/White و Masterهای تأییدشده؛
- C: مجموعه محدود کامپاندهای عادی و Line Rework؛
- BINVX روی C فقط حالت emergency؛
- Line Rework روی B فقط با emergency switch.

هر conflict داده‌ای در `DATA_ISSUES.md` ثبت شده است.

---

## 8. Aging و Precedence

اگر مرحله `i` قبل از `j` باشد:

`start(j) >= end(i) + aging(i)`

بنابراین downstream نمی‌تواند قبل از تمام‌شدن Aging از upstream استفاده کند.

برای بعضی Finalها نیز فاصله ویژه بین Priorityهای متوالی وجود دارد، مثلاً 120 دقیقه برای موارد تنظیم‌شده.

---

## 9. Calendar و Downtime

Shiftهای nominal از Scenario خوانده می‌شوند.

سپس:

- downtime حذف می‌شود؛
- در صورت فعال بودن policy، ظرفیت Shift می‌تواند تا tier بالاتر expand شود؛
- Solver فقط availability windowهای مؤثر را می‌بیند.

---

## 10. ظرفیت 420/440/460/480 دقیقه

چهار سطح ظرفیت بر اساس مستند پروژه در نظر گرفته شده است:

- 420 دقیقه: Regular؛
- 440 دقیقه: Overlap؛
- 460 دقیقه: Cooperation؛
- 480 دقیقه: Overlap + Cooperation.

این موضوع به معنی Demand per Shift نیست.

معنایش این است که مدل می‌تواند برای تأمین تقاضا capacity بیشتری از یک Shift استفاده کند، ولی Tier بالاتر باید هزینه/جریمه بیشتری داشته باشد.

هزینه‌های عددی فعلی باید با کارخانه calibrate شوند.

---

## 11. Replanning

برای Replan از همان مدل استفاده می‌شود.

ورودی‌های اصلی:

- `baseline_schedule`؛
- `freeze_until_sec`؛
- `fixed_jobs`؛
- downtime جدید؛
- material release جدید؛
- inventory/WIP جدید.

Jobهای Freezeشده نباید ماشین یا زمان شروعشان تغییر کند.

هدف Replanning علاوه بر feasibility این است که تغییرات غیرضروری برنامه کم شود.

---

# تابع هدف عملیاتی

## 12. مشکل Weighted Sum ساده

اگر همه KPIها را با یک جمع وزن‌دار ترکیب کنیم ممکن است مثلاً:

- تولید اضافه A؛
- setup کمتر؛
- makespan بهتر؛

بتواند جریمه کمبود B را جبران کند.

این از نظر عملیاتی قابل قبول نیست.

به همین دلیل objective عملیاتی v2.2 به‌صورت Lexicographic تعریف شده است.

---

## 13. ترتیب اولویت‌های objective

ترتیب مقایسه دو برنامه:

1. feasibility سخت؛
2. مجموع کمبود demand-facing؛
3. بدترین نسبت کمبود یک محصول؛
4. tardiness؛
5. هزینه افزایش زمان Shift؛
6. استفاده اضطراری از ماشین؛
7. Heavy/Semi-heavy adjacency نامطلوب؛
8. تغییر ماشین نسبت به baseline؛
9. انحراف زمان شروع نسبت به baseline؛
10. setup/cleaning؛
11. makespan.

اگر یک برنامه در Level 2 بدتر باشد، هیچ بهبود بزرگی در Level 10 یا 11 نمی‌تواند آن را بهتر کند.

---

## 14. تعریف کمبود صحیح

برای Routeهای چندمرحله‌ای، کمبود تقاضا فقط در Final حساب می‌شود.

یعنی اگر یک Final به‌اندازه 10 batch کم باشد، قرار نیست Master1 و Master2 همان Route هم جداگانه 10+10 کمبود و در نتیجه 30 batch shortage شمرده شوند.

این اصلاح برای معنی‌داربودن KPI بسیار مهم است.

---

## 15. متوازن‌سازی کمبودها

برای هر محصول:

`shortage_ratio = missing / demand`

سپس:

`max_shortage_ratio`

به‌عنوان معیار fairness استفاده می‌شود.

مثلاً کمبود 10 batch روی تقاضای 20 بسیار شدیدتر از کمبود 10 روی تقاضای 200 است.

---

## 16. Tardiness

بعد از service/fairness، lateness کمینه می‌شود.

برای Final دارای due، ready time باید Aging نهایی را هم در نظر بگیرد.

---

## 17. Soft Constraints

محدودیت‌ها سه نوع دارند:

### Hard
نقض غیرمجاز است.

مثال:

- machine eligibility قطعی؛
- Aging؛
- Fixed job؛
- عدم overlap.

### Soft High
فقط در شرایط اضطراری قابل قبول است و penalty بالا دارد.

مثال:

- emergency routing.

### Soft Preference
ترجیح عملیاتی است و در صورت نیاز می‌تواند نقض شود.

مثال:

- عدم پشت‌سرهم آمدن بعضی کامپاندهای سنگین روی A.

---

## 18. Coverage و تولید بالاتر از Demand

بحث پروژه درباره این بود که پس از پاسخ به Demand، تولید اضافه تا Coverage هدف (مثلاً 2 دوره) کمی مطلوبیت داشته باشد.

این ایده از نظر policy منطقی است، ولی هنوز فعال نشده است.

دلیل:

تولید اضافه Final باید کل upstream route را هم ایجاد کند و constraints زیر را رعایت کند:

- route coefficient؛
- Aging؛
- inventory؛
- material availability؛
- storage/pallet؛
- expiry.

بنابراین تا پیاده‌سازی Route-aware surplus، فعال‌کردن Coverage fail-fast می‌شود.

پیشنهاد objective آینده:

1. Demand shortage = اولویت اصلی؛
2. Fairness؛
3. Tardiness؛
4. سپس Coverage تا Target؛
5. بالاتر از Target بدون reward یا با penalty.

---

# Solverها

## 19. Exact MILP v4

Backend exact با SciPy/HiGHS اجرا می‌شود.

تصمیم‌ها شامل:

- حضور/عدم حضور job؛
- machine assignment؛
- shift selection؛
- start/end؛
- sequence arcs؛
- tardiness؛
- makespan.

v4 قبل از ساخت MILP، earliest/latest bounds را از precedence DAG propagate می‌کند و shift/arcهای غیرممکن را حذف می‌کند.

اما objective exact فعلی هنوز `legacy_weighted` است.

بنابراین:

`OPTIMAL` = optimum دقیق برای objective قدیمی weighted.

نه برای `hierarchical_v2`.

هدف آینده: MILP v5 با staged lexicographic solves.

---

## 20. Hybrid Operational Solver

برای مسائل بزرگ:

1. Multi-start gap insertion؛
2. Local relocation/insertion؛
3. Pair swap؛
4. Independent validation.

برای objective جدید، candidateها با lexicographic key مقایسه می‌شوند.

---

## 21. Validator مستقل

Validator جدا از Solver نوشته شده تا bug ساخت Schedule را بتواند شناسایی کند.

بررسی‌ها شامل:

- eligibility؛
- overlap؛
- duration؛
- calendar؛
- setup؛
- precedence؛
- aging؛
- lot limit؛
- special spacing؛
- fixed/frozen jobs؛
- accounting.

هر برنامه‌ای که `valid=false` باشد غیرقابل Release است.

---

## 22. وضعیت Benchmark

Small exact benchmark و Stress benchmark برای حفظ قابلیت مقایسه روی `legacy_weighted` فریز شده‌اند.

بنابراین اعداد قدیمی objective را نباید با hierarchical_v2 مقایسه کرد.

Synthetic suite شامل 42 روز و 6 regime است، اما نتایج `legacy_compat` فقط regression evidence هستند، نه factory performance.

---

## 23. محدودیت‌های فعلی مدل

مواردی که هنوز کامل مدل نشده‌اند:

- BOM مواد اولیه و consumption واقعی؛
- ظرفیت توزین؛
- pallet/aging floor؛
- QC capacity؛
- operator/skill؛
- انرژی؛
- setup matrix کامل؛
- stochastic breakdown model؛
- expiry dynamics؛
- Coverage route-aware؛
- Demand per Shift؛
- هزینه‌های مالی واقعی.

---

## 24. مسیر Simulator/Agent

معماری پیشنهادی آینده:

`State -> Feasible Actions -> Agent/Policy -> Transition -> Next Event`

State شامل:

- وضعیت A/B/C؛
- WIP؛
- Aging inventory؛
- Remaining shift time؛
- Demand؛
- Material readiness؛
- Downtime؛
- Frozen commitments.

Action به‌طور پایه:

`(mixer, compound/job, batch_count)`

Actionهای غیرمجاز باید Mask شوند و اصلاً به Agent داده نشوند.

Policyهای قابل مقایسه:

- Greedy KPI؛
- Look-ahead؛
- Beam Search؛
- MCTS؛
- RL؛
- Hybrid RL + Search.

MILP و Hybrid فعلی در این معماری Oracle/Benchmark خواهند بود، نه دورریختنی.

---

## 25. شرط Production-Ready شدن

قبل از استفاده عملیاتی خودکار باید:

- P0 data issues حل شوند؛
- تست‌ها روی runner معتبر پاس شوند؛
- 4–8 هفته Historical Replay انجام شود؛
- Replan روی breakdown/material delay تست شود؛
- objective policy با Planner تأیید شود؛
- هزینه‌های Shift Extension calibrate شوند؛
- Shadow Planning اجرا شود؛
- SLA زمان حل تعریف شود؛
- workflow override/rollback وجود داشته باشد.

برای جزئیات بیشتر:

- `MODEL.md`
- `OBJECTIVE_POLICY_V22.md`
- `DATA_REQUIREMENTS_FA.md`
- `DATA_ISSUES.md`
- `VALIDATION.md`
- `OPERATIONS.md`
- `DEPLOYMENT_CHECKLIST.md`