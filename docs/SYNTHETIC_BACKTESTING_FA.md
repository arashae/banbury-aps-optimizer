# مستند تست و بک‌تست داده‌های مصنوعی Banbury APS

## هدف این بخش چیست؟

تا زمانی که داده‌ی تاریخی کامل کارخانه در اختیار مدل قرار نگرفته، نمی‌توان کیفیت واقعی APS را فقط با یک سناریوی نمونه قضاوت کرد. برای همین در نسخه v2 یک چارچوب **تولید داده‌ی مصنوعی، Stress Test و Backtest چندروزه** اضافه شده است.

این داده‌ها برای سه هدف ساخته شده‌اند:

1. پیدا کردن باگ‌های مدل و Solver قبل از ورود داده‌ی واقعی؛
2. مقایسه‌ی نسخه‌های مختلف الگوریتم روی ورودی دقیقاً یکسان؛
3. بررسی رفتار مدل در شرایطی مثل پیک تولید، خرابی میکسر، کمبود موجودی، موعد تحویل فشرده و تأخیر مواد.

> نکته مهم: نتیجه‌ی Synthetic Backtest به معنی صرفه‌جویی واقعی کارخانه نیست. برای ادعای صنعتی باید ۴ تا ۸ هفته داده‌ی واقعی کارخانه replay شود.

---

## مجموعه مرجع

مجموعه‌ی مرجع با مشخصات زیر تعریف شده است:

- Seed ثابت: `1405`
- تعداد روزهای برنامه‌ریزی: `42`
- افق هر سناریو: `72 ساعت`
- سه Mixer: `A / B / C`
- ۹ بازه‌ی کاری برای هر Mixer در سه روز
- تمام خانواده‌های محصول موجود در `plant.yaml`
- ۶ وضعیت مختلف، هر کدام دقیقاً ۷ بار

به دلیل Seed ثابت، اجرای دوباره‌ی Generator باید دقیقاً همان داده را بسازد. بنابراین تغییر کیفیت Solver را می‌توان بدون تغییر ورودی اندازه گرفت.

---

## شش حالت آزمایشی

### 1. Normal

بار عادی تولید با تغییرات محدود در Demand.

هدف:
- بررسی رفتار عادی Routing
- Aging
- Sequencing
- Setup
- تقسیم Priorityها

### 2. Peak

Demand نزدیک یا بالاتر از ظرفیت مرجع تولید می‌شود و کمک موجودی نیز کمتر است.

هدف:
- شناسایی Bottleneck
- بررسی Unscheduled Batch
- ارزیابی Service Level
- نحوه‌ی تخصیص ظرفیت محدود

### 3. Downtime

برای یکی از Mixerهای A/B/C یک توقف ناگهانی داخل Shift ساخته می‌شود.

هدف:
- اطمینان از اینکه هیچ Job داخل Downtime قرار نمی‌گیرد
- بررسی Rerouting
- ارزیابی Recovery بعد از خرابی
- بررسی صحت Effective Calendar

### 4. Tight Due

Due Date محصولات عمداً فشرده‌تر می‌شود.

هدف:
- بررسی Tardiness
- تشخیص مسیرهای Critical
- ارزیابی اولویت‌بندی زمانی

### 5. Shared Inventory

محصولات `RT04 / RT06 / RT11` هم‌زمان فعال می‌شوند و مقدار محدودی `MS01` در موجودی قابل استفاده قرار می‌گیرد.

هدف:
- تست قانون تخصیص موجودی مشترک
- بررسی `product_priority`
- بررسی Due Date به‌عنوان Tie Breaker
- جلوگیری از تخصیص تصادفی بر اساس ترتیب YAML

قانون فعلی:

1. Priority عددی بزرگ‌تر
2. Due Date زودتر
3. ترتیب اولیه Demand در صورت تساوی کامل

### 6. Material Delay

دو Compound مهم با Release Time دیرتر از ابتدای افق تولید می‌شوند.

هدف:
- بررسی Material Readiness
- جلوگیری از شروع زودتر از آماده‌شدن مواد
- بررسی اثر تأخیر مرحله‌ی بالادست روی مراحل بعدی

---

## داده‌های تولیدشده در هر سناریو

هر فایل Synthetic همان Schema سناریوی واقعی را استفاده می‌کند و شامل این موارد است:

- `demand_by_product`
- `due_by_product_sec`
- `product_priority`
- `usable_inventory`
- `release_by_compound_sec`
- `machine_downtime`
- `shifts`
- تنظیمات Solver
- اطلاعات Replanning

یک بلوک اضافه به نام `synthetic_meta` نیز وجود دارد که فقط برای Traceability است:

```yaml
synthetic_meta:
  synthetic: true
  day_index: 4
  seed: 1405
  regime: shared_inventory
```

Optimizer نباید از این Metadata برای تصمیم‌گیری استفاده کند.

---

## روش مقایسه

برای هر روز دو برنامه ساخته می‌شود.

### Baseline محاسباتی

- Heuristic
- فقط یک Restart
- بدون Local Search
- بدون Pair Swap

این Baseline **نماینده Planner انسانی کارخانه نیست**. فقط یک مرجع محاسباتی ساده است تا ارزش Search بیشتر اندازه‌گیری شود.

### Optimized

مسیر استاندارد APS:

- `engine: auto`
- حداقل ۴۰ Restart برای کیس بزرگ
- Gap Insertion
- Local Search
- Pair Swap در نسخه v2
- Independent Validation

---

## KPIهای ثبت‌شده

برای هر روز حداقل این KPIها ثبت می‌شوند:

- Solver Status
- Validation Status
- Composite Objective
- Service Level
- Unscheduled Batches
- Total Tardiness
- Makespan
- Sequence Setup
- Heavy Adjacency
- Runtime

### نکته درباره Objective

وزن `unmet_batch` در تنظیمات فعلی بسیار بزرگ است؛ بنابراین Composite Objective در روزهای Capacity Shortage می‌تواند تحت تأثیر شدید حتی یک Batch تولیدنشده قرار بگیرد.

به همین دلیل هرگز نباید فقط درصد تغییر Objective گزارش شود. Service Level، Tardiness، Makespan و Setup نیز باید کنار آن نمایش داده شوند.

---

## نتیجه Reference Run توسعه‌ای

یک اجرای ۴۲روزه روی Runner آرشیوی v1 با Compatibility Layer انجام شده است.

این Run فقط برای داشتن یک **Reference قابل بازتولید** نگهداری می‌شود و با نام `legacy_compat` مشخص شده است.

### نتایج کل

| KPI | Baseline | Deeper Search |
|---|---:|---:|
| برنامه معتبر | 42/42 | 42/42 |
| روزهای بهتر از Baseline | — | 41/42 |
| Mean Objective | 10,910,210 | 2,686,811 |
| Mean Objective Improvement | — | 30.50% |
| Total Unscheduled Batches | 32 | 2 |
| Mean Service Level | 99.9577% | 99.9976% |
| Mean Tardiness | 148,557 sec | 95,807 sec |
| Mean Makespan | 197,102 sec | 189,427 sec |
| Mean Sequence Setup | 5,890 sec | 5,934 sec |

در ۴۱ روز Search عمیق‌تر Objective پایین‌تری داشت، یک روز مساوی بود و هیچ روزی بدتر نشد.

اما Setup میانگین کمی بیشتر شد. این مورد عمداً در گزارش نگه داشته شده است تا Benchmark فقط نتایج مثبت را نمایش ندهد.

---

## نتیجه بر اساس Regime

| Regime | میانگین بهبود Objective | Tardiness Baseline | Tardiness Optimized |
|---|---:|---:|---:|
| Normal | 20.97% | 4,801 s | 0 s |
| Peak | 40.12% | 301,362 s | 215,702 s |
| Downtime | 29.76% | 13,320 s | 4,880 s |
| Tight Due | 33.93% | 491,958 s | 307,269 s |
| Shared Inventory | 32.61% | 37,046 s | 15,887 s |
| Material Delay | 25.63% | 42,857 s | 31,103 s |

این جدول برای مقایسه الگوریتمی است، نه برای تخمین درصد سود کارخانه.

---

## تست Replanning

هر هفتمین روز یک تست Disruption انجام می‌شود:

1. برنامه اولیه حل می‌شود.
2. Jobهای ابتدای برنامه Freeze می‌شوند.
3. یک خرابی سه‌ساعته بعد از Freeze Window روی Mixer پرترافیک تزریق می‌شود.
4. مدل دوباره برنامه‌ریزی می‌کند.
5. حفظ Jobهای Frozen بررسی می‌شود.

### نتیجه Negative Control روی v1

Runner قدیمی در هر ۶ کیس یک Schedule معتبر ساخت، اما فقط در **۱ مورد از ۶ مورد** تمام Jobهای Frozen را دقیقاً حفظ کرد.

این نتیجه شکست محسوب می‌شود و عمداً در Repository باقی مانده است، چون همان مشکلی است که منطق جدید v2 برای رفع آن طراحی شده است.

### Acceptance Gate نسخه v2

برای قبولی Replanning باید:

- Validator بدون خطا باشد؛
- 100% Jobهای Frozen دقیقاً روی همان Machine و Start Time باقی بمانند؛
- هیچ Job روی Downtime قرار نگیرد؛
- Mandatory Work بی‌صدا حذف نشود؛
- اگر برنامه Feasible نیست، Solver صریحاً آن را گزارش کند.

---

## تست‌های خودکار

Branch فعلی ۲۲ Regression Test دارد:

- ۱۲ تست اصلی Optimizer / Replanning / Preflight
- ۲ تست Shared Inventory
- ۱ تست Pair Swap
- ۲ تست Time Bounds
- ۵ تست Synthetic

پنج تست Synthetic شامل موارد زیر است:

1. Reproducibility با Seed ثابت
2. پوشش هر شش Regime
3. صحت Rangeهای Demand/Time
4. فعال‌بودن رقابت واقعی MS01
5. حل و Validation چند سناریوی Generated

تست‌های Synthetic در Snapshot محلی آرشیوی اجرا شده‌اند و پاس شده‌اند. به دلیل مشکل فعلی تخصیص Runner در GitHub Actions، تا اجرای کامل Branch فعلی نباید عبارت `22/22 CI passed` نوشته شود.

---

## روش اجرا

### ساخت ۴۲ روز داده

```bash
python scripts/generate_synthetic_suite.py \
  --out synthetic/generated \
  --days 42 \
  --seed 1405
```

### اجرای Backtest

```bash
python scripts/run_synthetic_backtest.py \
  --plant plant.yaml \
  --suite synthetic/generated \
  --out synthetic/results \
  --replan-every 7
```

### اجرای تست‌ها

```bash
pytest -q
```

یا فقط بخش Synthetic:

```bash
pytest -q tests/test_synthetic.py
```

---

## فایل‌های مرجع

- `synthetic/reference_manifest_42d.json`
- `synthetic/reference_scenarios/normal.yaml`
- `synthetic/reference_scenarios/peak.yaml`
- `synthetic/reference_scenarios/downtime.yaml`
- `synthetic/reference_scenarios/tight_due.yaml`
- `synthetic/reference_scenarios/shared_inventory.yaml`
- `synthetic/reference_scenarios/material_delay.yaml`
- `synthetic/reference_results_legacy_compat.json`
- `synthetic/reference_daily_results_legacy_compat.csv`
- `synthetic/reference_replan_results_legacy_compat.csv`

تمام ۴۲ سناریو لازم نیست داخل Git Commit شوند؛ با Generator و Manifest دقیقاً دوباره تولید می‌شوند.

---

## محدودیت‌های Synthetic Data

نسخه فعلی عمداً این موارد را به‌صورت کامل مدل نمی‌کند:

- توزیع آماری واقعی Demand کارخانه
- MTBF / MTTR واقعی خرابی‌ها
- Aging lot-by-lot موجودی
- QC Hold و Release واقعی
- Expiry موجودی
- Scrap/Yield تصادفی
- محدودیت نیروی انسانی
- رفتار واقعی Planner
- Downstream Plant Simulation کامل
- هزینه اقتصادی واقعی Delay/Setup/Shortage

بنابراین Synthetic Backtest برای **آزمون نرم‌افزار و الگوریتم** مناسب است، نه برای Business Case نهایی.

---

## داده‌ای که برای Backtest واقعی باید بگیریم

برای جایگزین‌کردن Synthetic Data حداقل ۴ تا ۸ هفته از این اطلاعات لازم است:

- Demand واقعی روزانه
- Due Time واقعی
- Priority مشتری/محصول
- موجودی قابل استفاده با Age و QC Status
- WIP واقعی
- Material/Weighing Ready Time
- برنامه واقعی A/B/C
- Start/End واقعی Jobها
- Downtime و Maintenance واقعی
- مقدار تولید واقعی
- Scrap/Rework واقعی
- Overrideهای Planner

بعد باید برنامه APS و برنامه واقعی روی **همان ورودی و همان روز** مقایسه شوند.

---

## KPIهای Pilot واقعی

برای تصمیم‌گیری درباره استقرار، حداقل باید این KPIها اندازه‌گیری شوند:

- Service Level
- On-Time Production
- Total / Weighted Tardiness
- Unscheduled Batches
- Setup/Cleaning Time
- Mixer Utilization
- Makespan
- Number of Plan Changes
- Frozen Schedule Violations
- Planner Overrides
- Solver Runtime
- Validator Failures

---

## نتیجه

چارچوب Synthetic فعلی نشان می‌دهد پروژه دیگر وابسته به دو سناریوی دستی نیست و می‌توان تغییرات Solver را روی یک مجموعه‌ی چندروزه، چندشرایطی و قابل بازتولید بررسی کرد.

مرحله‌ی بعدی برای اثبات ارزش صنعتی، جایگزین‌کردن Generator مصنوعی با Historical Replay واقعی کارخانه است.
