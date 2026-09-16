# داده‌های موردنیاز برای نهایی‌سازی و استقرار مدل Banbury APS

این سند دقیقاً مشخص می‌کند برای تبدیل نسخه فعلی از prototype به مدل قابل استفاده روزانه در کارخانه چه داده‌هایی باید دریافت، تأیید و به‌صورت دوره‌ای به‌روزرسانی شوند.

> اصل مهم: **نبود داده نباید با حدس مخفیانه جایگزین شود.** هر مقدار باید یکی از وضعیت‌های `CONFIRMED`، `PROVISIONAL`، `FALLBACK` یا `UNAVAILABLE` داشته باشد.

## 1. اولویت دریافت داده‌ها

- **P0 — الزامی قبل از pilot واقعی:** بدون این داده‌ها برنامه ممکن است از نظر عملیاتی غلط باشد.
- **P1 — لازم برای کیفیت و پایداری برنامه:** مدل بدون آن کار می‌کند، ولی برنامه ممکن است ضعیف‌تر از برنامه‌ریز انسانی باشد.
- **P2 — توسعه پیشرفته:** برای APS کامل، هزینه‌محور، robust و predictive.

---

## 2. Master Data ثابت/نیمه‌ثابت — P0

| داده | فیلد پیشنهادی | واحد/نوع | منبع پیشنهادی | تناوب | محل استفاده در مدل |
|---|---|---|---|---|---|
| کد کامپاند | `compound_code` | string | ERP / مهندسی فرایند | هنگام تغییر | `plant.yaml.compounds` |
| نوع کامپاند | `compound_type` | Final/Master/Rework/... | مهندسی فرایند | هنگام تغییر | eligibility / policy |
| زمان میکس هر batch روی هر Mixer | `mix_sec_A/B/C` | second/batch | PLC/MES + استاندارد مهندسی | بازبینی ماهانه | `mix_sec` |
| ماشین‌های مجاز | `eligible_A/B/C` | boolean | تولید/فرایند | هنگام تغییر | `eligible_machines()` |
| زمان Aging بعد از مرحله | `age_after_sec` | second | QC/فرایند | هنگام تغییر | precedence lag |
| حداقل/حداکثر batch هر Priority | `min/max_priority_batches` | batch | برنامه‌ریزی/تولید | هنگام تغییر | lot generation |
| فاصله بین batchها | `inter_batch_gap_sec` | second | PLC/MES | هنگام تغییر | job duration |
| فاصله پایه بین Priorityها | `between_priority_sec` | second | PLC/MES | هنگام تغییر | transition setup |
| cleaning وابسته به sequence | `from_type/from_compound -> to...` | second / recipe | تولید | هنگام تغییر | `transition_setup()` |
| Cleaning اجباری مستقل از sequence | `embedded_cleaning_sec` | second | تولید | هنگام تغییر | `machine_duration()` |
| Route محصول | `product -> ordered compounds` | ordered list | مهندسی محصول | هنگام تغییر | `routes` |
| ضریب مصرف هر مرحله | `stage_coeff` | batch/batch-final | BOM/فرایند | هنگام تغییر | `route_stage_coefficients` |
| mapping Rework به Main | `rework_code -> main_code` | code | QC/تولید | هنگام تغییر | rework cap |
| محدودیت درصد Rework | `max_rework_fraction` | fraction | QC/فرایند | هنگام تغییر | rework policy |

### مواردی که حتماً باید کتبی تأیید شوند

1. سقف `CIKUX/DIKUX`: **20 یا 30 batch؟**
2. آیا B می‌تواند همه Masterها را عادی تولید کند یا فقط موارد مشخص؟
3. زمان واقعی AHSUW/AHTUW/ZJKUW/ZJKVW روی C چیست؟
4. تفسیر دقیق ضرایب BHLVX برای HTU/IRU/ILU چیست؟
5. محدودیت Rework دقیقاً 30% است یا قاعده دیگری دارد؟
6. parent اصلی `ZITVW` چیست؟
7. فاصله واقعی داخل Priority بین دو batch چقدر است؟
8. cleaning matrix کامل برای تغییر recipeها چیست؟

این موارد در `DATA_ISSUES.md` هم version-controlled هستند.

---

## 3. داده‌های روزانه برنامه‌ریزی — P0

### 3.1 تقاضا و موعد تحویل

برای هر محصول/route:

| فیلد | توضیح | واحد |
|---|---|---|
| `planning_date` | تاریخ روز برنامه | datetime |
| `product_code` | HRU, JKU, ... | string |
| `required_batches` | نیاز نهایی | batch |
| `due_datetime` | زمان واقعی نیاز پایین‌دست | datetime |
| `priority_class` | اضطراری/عادی/کم‌اولویت | categorical |
| `order/source_id` | ردیابی به سفارش/برنامه | string |

نگاشت فعلی: `demand_by_product` و `due_by_product_sec`.

**بهتر است due date واقعی از برنامه Extrusion/Calendar پایین‌دست گرفته شود، نه اینکه همه نیازها due=end-of-day باشند.**

### 3.2 موجودی قابل استفاده کامپاند

برای هر lot موجودی:

| فیلد | توضیح |
|---|---|
| `compound_code` | کد کامپاند |
| `lot_id` | شناسه lot |
| `qty_batches` | تعداد batch معادل |
| `production_datetime` | زمان تولید |
| `age_ready_datetime` | پایان Aging |
| `qc_status` | Released / Hold / Rejected |
| `location` | محل/پالت/انبار |
| `expiry_datetime` | در صورت وجود |
| `reserved_qty` | مقدار رزروشده برای مصرف دیگر |

فقط مقدار

`Released AND aged AND not expired AND not reserved/isolated`

باید وارد `usable_inventory` شود. جمع کل موجودی ERP بدون وضعیت کیفیت/Aging برای APS کافی نیست.

### 3.3 آمادگی مواد و توزین

حداقل داده موردنیاز:

- کدام کامپاند اکنون مواد کامل و توزین‌شده دارد؛
- اگر ندارد، earliest-ready-time چه زمانی است؛
- مواد اولیه بحرانی و کمبودشان؛
- batchهای توزین‌شده‌ای که به recipe خاص قفل هستند.

نگاشت فعلی: `release_by_compound_sec` و `blocked_compounds`.

برای نسخه پیشرفته باید BOM و inventory مواد خام به‌صورت explicit وارد مدل شود.

### 3.4 تقویم واقعی Mixerها

برای A/B/C:

| فیلد | توضیح |
|---|---|
| `machine` | A/B/C |
| `available_from/to` | پنجره قابل تولید |
| `planned_downtime` | PM/تعمیر/شست‌وشو |
| `unplanned_down_until` | خرابی فعلی |
| `speed_derate` | کاهش ظرفیت در صورت وجود |
| `reason_code` | علت عدم دسترسی |

نگاشت فعلی: `shifts`. هر downtime باید با شکستن/حذف window اعمال شود.

### 3.5 WIP و برنامه در حال اجرا / Baseline

برای replanning واقعی باید آخرین برنامه و وضعیت اجرا دریافت شود:

| فیلد | توضیح |
|---|---|
| `job_id/priority_id` | شناسه برنامه |
| `compound` | recipe |
| `machine` | A/B/C |
| `planned_start/end` | برنامه قبلی |
| `actual_start` | اگر شروع شده |
| `qty_total/qty_done` | پیشرفت |
| `status` | queued/running/completed/cancelled |
| `frozen_until` | زمان ممنوعیت تغییر |

نگاشت فعلی: `fixed_jobs`.

برای پیاده‌سازی دقیق قاعده «تا دو ساعت آینده برنامه تغییر نکند» این feed ضروری است.

### 3.6 Rework روز

- مقدار rework موجود و قابل مصرف؛
- مقدار درخواست‌شده برای هر rework code؛
- parent اصلی؛
- سقف مجاز بر اساس موجودی/تولید main؛
- سن rework و محدودیت کیفیت؛
- خط/ماشین مجاز و emergency policy.

نگاشت فعلی: `line_rework_requested`, `main_compound_planned_batches`, `line_rework_to_main`.

---

## 4. داده‌های لازم برای Validation تاریخی — P0/P1

برای حداقل **4 تا 8 هفته** گذشته ترجیحاً این داده‌ها را بگیریم:

1. برنامه‌ای که planner در ابتدای شیفت/روز صادر کرده است.
2. sequence واقعی A/B/C.
3. `actual_start`, `actual_end`, `actual_batches` هر priority.
4. خرابی‌ها و توقف‌های واقعی.
5. cleaningهای واقعی و مدتشان.
6. کمبود مواد/توزین و زمان رفع کمبود.
7. موجودی کامپاند در شروع هر روز.
8. موعد واقعی مصرف کامپاند در پایین‌دست.
9. delay/tardiness واقعی و علت آن.
10. overrideهایی که planner روی برنامه انجام داده و **reason code** آن.
11. Rework تولید/مصرف‌شده.
12. Reject/Hold QC که برنامه را تغییر داده است.

با این دیتاست می‌توان مدل را روی هر روز replay و با عملکرد واقعی مقایسه کرد.

### KPIهای پیشنهادی برای backtest

- service level by batch/product;
- total/maximum tardiness;
- number of late product demands;
- mixer utilization;
- makespan;
- number and duration of setups/cleanings;
- emergency-machine usage;
- overtime;
- number of planner overrides;
- schedule stability after replanning;
- solver runtime / time-to-first-feasible;
- infeasibility frequency and reason.

---

## 5. داده‌های P1 برای بهتر شدن مدل

### 5.1 Setup/Cleaning matrix واقعی

به‌جای چند rule محدود، ماتریس زیر دریافت شود:

`from_compound(or family), to_compound(or family), machine, cleaning_recipe, duration_sec, hard/soft`

این مورد می‌تواند به‌طور محسوسی sequence را بهتر کند.

### 5.2 ظرفیت فضای Aging / پالت

اگر فضای انتظار محدود است:

- تعداد pallet position؛
- ظرفیت بر حسب batch/ton;
- ورود/خروج هر lot؛
- محدودیت هم‌زمانی خانواده‌ها یا محل‌ها.

بدون این داده، Aging در v1 فقط یک **time lag** است، نه resource-capacity constraint.

### 5.3 ظرفیت توزین

- تعداد station/operator؛
- مدت توزین هر recipe/batch؛
- earliest start؛
- امکان parallel work؛
- محدودیت مواد خاص.

### 5.4 اپراتور و شیفت انسانی

اگر ماشین فقط با skill/crew خاص قابل کار است:

- employee/crew skill matrix؛
- حضور/مرخصی؛
- حداقل crew per mixer؛
- overtime limits.

### 5.5 محدودیت QC/Lab

اگر release آزمایشگاهی bottleneck است:

- sampling time;
- lab queue/capacity;
- test duration by family;
- probability/rule of retest;
- release timestamp.

---

## 6. داده‌های P2 برای نسخه APS پیشرفته

- predictive maintenance / failure probability by machine;
- energy tariffs and peak-power constraints;
- monetary cost of lateness, cleaning, overtime, scrap and emergency routing;
- stochastic processing-time distributions;
- uncertainty in material arrival;
- downstream line state and rolling demand forecast;
- robust/resilient replanning parameters;
- operator preference/soft constraints learned from override history.

---

## 7. فرمت پیشنهادی تحویل داده از کارخانه

برای pilot، ساده‌ترین گزینه یک workbook یا CSVهای جداست. پیشنهاد:

```text
input/
  demand.csv
  inventory_compound.csv
  machine_calendar.csv
  material_readiness.csv
  baseline_schedule.csv
  rework.csv
  compound_master.csv
  routes.csv
  setup_matrix.csv
```

بعد یک adapter این فایل‌ها را به `plant.yaml` و `scenario.yaml` تبدیل می‌کند. در production بهتر است feed مستقیم از ERP/MES/PLC یا database ایجاد شود.

### حداقل کلید یکتا

- `compound_code` برای recipe؛
- `product_code` برای route؛
- `priority_id` برای برنامه؛
- `lot_id` برای inventory/WIP؛
- timestampها با timezone و تاریخ کامل، نه فقط ساعت.

---

## 8. Data quality checks قبل از Solve

هر run باید قبل از Solver این کنترل‌ها را انجام دهد:

- negative/blank quantity ممنوع؛
- unknown compound/product ممنوع یا warning صریح؛
- processing time > 0 برای assignment مجاز؛
- window start < end؛
- inventory double-counting ممنوع؛
- due/release خارج از horizon با policy مشخص؛
- route cycle ممنوع؛
- coefficient > 0؛
- fixed job روی ماشین غیرمجاز reject شود؛
- overlapping machine calendar windows normalize یا reject شوند؛
- status موجودی Hold/Rejected وارد usable نشود.

---

## 9. Definition of Done برای داده‌های pilot

Pilot زمانی آماده است که:

- [ ] همه P0 Master Dataها owner مشخص و مقدار تأییدشده داشته باشند.
- [ ] تمام conflictهای `DATA_ISSUES.md` تعیین تکلیف شده باشند.
- [ ] حداقل 4 هفته historical data قابل replay داشته باشیم.
- [ ] demand/due/inventory/calendar روزانه خودکار یا با template استاندارد تولید شود.
- [ ] baseline schedule برای freeze/replanning قابل دریافت باشد.
- [ ] planner بتواند emergency switches را آگاهانه تعیین کند.
- [ ] هر ورودی timestamp و source مشخص داشته باشد.
- [ ] برنامه خروجی validator را با zero error پاس کند.
- [ ] اختلاف KPI با planner روی backtest تحلیل و sign-off شود.

---

## 10. وضعیت داده‌های فعلی پروژه

### موجود / پیاده‌سازی‌شده

- routeهای اصلی؛
- بخش قابل توجهی از processing timeها؛
- نوع کامپاندها؛
- بخشی از eligibility و محدودیت machine-specific؛
- Aging پایه؛
- priority limits اصلی؛
- تعدادی cleaning/setup rule؛
- ساختار rework؛
- سناریوی نمونه و stress test.

### هنوز نیازمند دریافت/تأیید کارخانه

- داده عملیاتی روز واقعی (demand/due/inventory/readiness/calendar);
- baseline/WIP واقعی؛
- inter-batch gaps واقعی؛
- setup matrix کامل؛
- C-line times برای reworkهای مشخص؛
- resolution همه conflictهای `DATA_ISSUES.md`؛
- raw-material/BOM data برای material-constrained APS؛
- pallet/aging capacity در صورت bottleneck بودن؛
- historical actual schedule برای backtesting.
