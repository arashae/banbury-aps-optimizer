# بنچمارک زمان حل و ظرفیت پردازشی Banbury APS

این سند روش استاندارد اندازه‌گیری **زمان حل، مصرف CPU، مصرف RAM، اندازه مدل و وضعیت proof** را برای Banbury APS تعریف می‌کند. هدف این است که پاسخ سؤال‌های زیر عددی، تکرارپذیر و وابسته به همان commit باشد:

- برای یک ورودی کوچک، متوسط یا سنگین حل چقدر طول می‌کشد؟
- Exact MILP v5 در چه اندازه‌ای هنوز عملی است؟
- Hybrid/LNS چه هزینه پردازشی اضافه‌ای دارد؟
- Downtime، Hard Due، تعداد Job، تعداد Batch و تعداد Arc چه اثری روی زمان دارند؟
- برای یک Planner workstation یا server چند Core و چقدر RAM لازم است؟
- آیا جواب فقط feasible است یا optimality proof هم دارد؟

> هیچ عدد runtime بدون ثبت commit، سخت‌افزار، scenario، profile، proof contract و validation معتبر نیست. زمان‌های قدیمی فقط historical anchor هستند و نباید به branch فعلی نسبت داده شوند.

---

## 1. ابزارهای جدید benchmark

### Matrix استاندارد

```text
benchmarks/runtime_matrix.yaml
```

این matrix چند کلاس ورودی را روی یک commit یکسان اجرا می‌کند.

### Resource runner

```text
scripts/run_runtime_capacity_benchmark.py
```

برای هر solve ثبت می‌کند:

- wall-clock زمان یک `solve_auto(...)` کامل؛
- CPU seconds همان process؛
- average effective CPU cores = `CPU seconds / wall seconds`؛
- sampled peak RSS؛
- CPU/RAM و مشخصات ماشین؛
- Python / NumPy / SciPy / PyYAML / psutil version؛
- تعداد Job و Batch؛
- workload shape؛
- model size برای Exact در صورت وجود؛
- solver engine/status؛
- lexicographic proof ledger؛
- service shortage / tardiness / setup / makespan؛
- independent validation و release eligibility.

### Process-isolated matrix runner — مسیر پیشنهادی

```text
scripts/run_runtime_capacity_matrix.py
```

هر Case/Repetition را در یک Python process تازه اجرا می‌کند. بنابراین memory retention از Case قبلی Peak RSS Case بعدی را آلوده نمی‌کند.

اجرای استاندارد:

```bash
python scripts/run_runtime_capacity_matrix.py \
  --matrix benchmarks/runtime_matrix.yaml \
  --output-dir artifacts/runtime-capacity
```

خروجی:

```text
artifacts/runtime-capacity/
├── capacity_benchmark.json
└── CAPACITY_REPORT.md
```

برای smoke benchmark سریع:

```bash
python scripts/run_runtime_capacity_matrix.py \
  --matrix benchmarks/runtime_matrix.yaml \
  --repetitions 1 \
  --output-dir artifacts/runtime-smoke
```

برای capacity sizing جدی، 3 repetition کافی نیست. حداقل 10 repetition و ترجیحاً چند اجرای مجزا در ساعات مختلف روی همان host توصیه می‌شود.

---

## 2. Matrix فعلی ورودی‌ها

| Case | ورودی | Profile | هدف |
|---|---|---|---|
| `small_legacy_exact` | Small: 14 Job / 238 requested batch در fixture تاریخی | `legacy_exact` | baseline exact v4 |
| `small_hierarchical_exact_v5` | همان Small workload | `hierarchical_exact` | هزینه 13-stage exact v5 و proof کامل |
| `small_hierarchical_auto` | همان Small workload | `hierarchical_auto` | هزینه و تصمیم auto-router |
| `small_hard_due_exact` | Small + `hard_due_dates=true` | `hierarchical_auto` | exact feasibility با Hard Due |
| `small_downtime_auto` | Small + fragmentation تقویم B/C | `hierarchical_auto` | حساسیت به downtime/windows |
| `stress_hierarchical_base` | Stress: 52 Job / 1739 requested batch fixture تاریخی | `hierarchical_base` | large-instance hybrid بدون LNS |
| `stress_hierarchical_lns` | همان Stress workload | `hierarchical_lns` | هزینه/فایده LNS |
| `stress_hierarchical_auto` | همان Stress workload | `hierarchical_auto` | رفتار production-style routing |

اعداد `14/238` و `52/1739` اندازه fixtureهای موجودند، نه تعریف عمومی Small/Large.

---

## 3. چه چیزی اندازه مسئله را تعیین می‌کند؟

تعداد Batch به‌تنهایی معیار خوبی برای سختی مسئله نیست. مهم‌ترین driverها:

### 3.1 تعداد Job/Lot اجرایی (`J`)

Demand بعد از route expansion، inventory netting و lot splitting به Job تبدیل می‌شود. افزایش Demand ممکن است تعداد Batch را زیاد کند بدون اینکه Job به همان نسبت رشد کند؛ و برعکس، priority-size limit کوچک می‌تواند Job count را شدیداً زیاد کند.

### 3.2 تعداد assignment/window option

برای هر Job، تعداد Mixerهای eligible و availability windowهای قابل‌استفاده مهم است. Downtime می‌تواند یک Shift را به چند window بشکند و تعداد optionها را زیاد کند.

### 3.3 تعداد sequencing arc

در مدل Exact، naive pairwise sequence space تقریباً با مربع تعداد Job روی ماشین رشد می‌کند. v5 با precedence/time/fixed-order pruning تعداد زیادی arc را حذف می‌کند، ولی driver اصلی سختی همچنان `kept_directed_arcs` است.

برای Exact حتماً این‌ها گزارش شوند:

```text
model_size.variables
model_size.binary_variables
model_size.constraints
model_size.nonzeros
model_size.naive_directed_arcs
model_size.kept_directed_arcs
model_size.pruned_arcs_*
```

### 3.4 تعداد Stageهای Lexicographic

`hierarchical_v3` تا 13 MILP stage دارد. Stage بعدی فقط بعد از closure stage قبلی باز می‌شود. بنابراین Exact-v5 یک MILP منفرد نیست؛ sequenceای از solveها با budget مشترک است.

### 3.5 Search-budget در Hybrid

هزینه Hybrid به این پارامترها حساس است:

- `hierarchical_candidate_runs`؛
- `hierarchical_restarts_per_candidate`؛
- local-search passes/radius؛
- pair-swap passes/distance؛
- `lns_iterations` و destroy fraction.

افزایش این‌ها معمولاً کیفیت search را بالا می‌برد اما زمان را نیز بالا می‌برد. مقایسه باید با policy key انجام شود، نه فقط زمان.

---

## 4. مسیر Solver بر اساس شرایط ورودی

Template فعلی به‌صورت پیش‌فرض این thresholdها را دارد:

```yaml
exact_job_threshold: 40
exact_arc_threshold: 1800
```

این‌ها policy/config هستند و می‌توانند تغییر کنند؛ hard-coded guarantee نیستند.

### Small/Medium hierarchical

اگر Job/Arc count داخل exact thresholds باشد، `auto` می‌تواند Exact MILP v5 را انتخاب کند.

### Large hierarchical

اگر مسئله از threshold عبور کند، `auto` به hierarchical hybrid می‌رود.

### Hard Due

در قرارداد فعلی `hard_due_dates=true` مسیر operational را Exact-only می‌کند. بنابراین یک workload بزرگ با Hard Due می‌تواند از نظر runtime بسیار سخت‌تر از همان workload با due نرم باشد. این Case باید جدا benchmark شود؛ وزن tardiness جای Hard Due را نمی‌گیرد.

### LNS

LNS عمداً deeper-search است. برای interactive replanning نباید بدون benchmark SLA فعال شود.

---

## 5. تعریف دقیق زمان‌ها

### `wall_seconds_including_validation`

زمان یک `solve_auto(...)` کامل، شامل:

- preparation داخل solve path؛
- solver/search؛
- policy audit؛
- independent release validation.

این metric اصلی برای latency برنامه‌ریزی است.

### `worker_wall_seconds_including_spawn`

فقط در process-isolated runner ثبت می‌شود و علاوه بر solve شامل موارد زیر هم هست:

- شروع Python process؛
- importها؛
- خواندن ورودی benchmark worker؛
- solve؛
- نوشتن output؛
- خروج process.

اگر سرویس production برای هر solve process جدید spawn کند، این metric به end-to-end latency نزدیک‌تر است. اگر worker دائمی باشد، metric اول مهم‌تر است.

---

## 6. CPU چه معنایی دارد؟

Runner دو عدد اصلی می‌دهد:

```text
cpu_seconds_process
effective_cpu_cores = cpu_seconds_process / wall_seconds
```

مثال مفهومی:

- wall = 10 s
- CPU = 10 s
- effective cores ≈ 1

یا:

- wall = 10 s
- CPU = 28 s
- effective cores ≈ 2.8

این عدد **مشاهده مصرف واقعی** است، نه تعداد thread تنظیم‌شده. SciPy/HiGHS و کتابخانه‌های native ممکن است از رفتار threading وابسته به build/environment استفاده کنند.

برای گزارش benchmark همیشه physical/logical core count و CPU model را کنار این عدد نگه دارید.

---

## 7. RAM چه معنایی دارد؟

```text
peak_rss_mib
```

Peak RSS شامل process Python، SciPy/HiGHS، model arrays/matrices، search state و validation است.

Process-isolated runner باعث می‌شود memory retained از solve قبلی benchmark Case جدید را خراب نکند.

برای production sizing فقط median کافی نیست؛ **بیشترین Peak RSS و p95/p99 در بارهای نماینده** مهم است.

---

## 8. طبقه‌بندی latency

این طبقه‌بندی فقط برای خوانایی report است و SLA کارخانه محسوب نمی‌شود:

| Class | Median wall time |
|---|---:|
| `interactive` | `<= 2 s` |
| `near-interactive` | `>2 تا <=10 s` |
| `planning` | `>10 تا <=60 s` |
| `heavy-planning` | `>60 تا <=300 s` |
| `batch/offline` | `>300 s` |

SLA واقعی باید با Planner/Production تعریف شود.

---

## 9. تفاوت Time Limit در Exact و Hybrid

### Exact v5

`solver_time_limit_sec` بین stageهای lexicographic مشترک است. اگر یک stage قبل از proof کامل budget را مصرف کند، lower stageها optimize نمی‌شوند و result می‌تواند:

```text
LEXICOGRAPHIC_LIMIT_REACHED
```

باشد.

بنابراین زمان کمتر ممکن است feasible incumbent بدهد ولی proof کامل ندهد.

### Hierarchical Hybrid

Budget فعلی **phase-admission** است، نه hard preemptive deadline داخل neighborhood.

یعنی:

- بعد از تمام‌شدن budget فاز جدید شروع نمی‌شود؛
- فازی که شروع شده atomic تمام می‌شود؛
- wall time نهایی ممکن است از `solver_time_limit_sec` بیشتر شود.

برای SLA سخت باید `worker_wall_seconds` و overrun diagnostics نیز بررسی شوند.

---

## 10. شرایط ورودی که باید جدا Benchmark شوند

قبل از release واقعی، matrix باید حداقل این workloadها را شامل شود:

1. Normal day؛
2. Peak demand؛
3. 1 mixer downtime کوتاه؛
4. downtime طولانی/fragmented؛
5. tight soft due؛
6. hard due feasible؛
7. hard due infeasible؛
8. shared intermediate inventory؛
9. material release delay؛
10. shift extension enabled؛
11. emergency routing enabled/disabled؛
12. replanning با baseline؛
13. replanning با freeze/fixed jobs؛
14. LNS off/on؛
15. route-safe production utility off/on؛
16. نزدیک exact threshold؛
17. کمی بالاتر از exact threshold؛
18. large peak scenario؛
19. disruption بعد از machine failure؛
20. 4–8 هفته historical replay واقعی.

Matrix فعلی موردهای پایه را فراهم می‌کند؛ Caseهای plant-specific باید بعد از دریافت داده authoritative اضافه شوند.

---

## 11. روش سایز کردن سخت‌افزار Production

هیچ CPU/RAM ثابت قبل از benchmark واقعی نباید به‌عنوان requirement اعلام شود. از اندازه‌گیری همان workload استفاده کنید.

### RAM تک Solver

اگر `R95` برابر p95 Peak RSS باشد، یک rule محافظه‌کارانه برای برنامه‌ریزی ظرفیت:

```text
RAM_solver_budget >= headroom_factor * R95
```

مثلاً `headroom_factor` را تیم زیرساخت با توجه به concurrency و OS تعیین می‌کند. 1.3 تا 1.5 یک starting policy رایج برای headroom است، نه نتیجه ریاضی مدل.

### چند Solve همزمان

برای `K` worker مستقل:

```text
RAM_total >= OS_reserve + K * RAM_solver_budget
```

### CPU

اگر `C95` برابر p95 effective CPU cores هر solve و `u` target host utilization باشد:

```text
logical_cores_required >= ceil(K * C95 / u)
```

`u` باید توسط تیم زیرساخت تعیین شود؛ مثلاً اگر headroom برای burst لازم است، target utilization پایین‌تر انتخاب می‌شود.

### Runtime SLA

برای SLA از median استفاده نکنید. حداقل:

```text
p50, p90, p95, max
```

برای Normal/Peak/Disruption جداگانه گزارش شود.

---

## 12. جدول نهایی که بعد از اجرای benchmark باید منتشر شود

| Workload | Jobs | Batches | Engine | Vars/Binaries/Constraints | Valid | Proof | p50 Wall | p95 Wall | CPU s | Eff. Cores | Peak RSS | SLA class |
|---|---:|---:|---|---|---|---|---:|---:|---:|---:|---:|---|
| Small legacy exact | auto | auto | measured | measured | measured | measured | measured | measured | measured | measured | measured | measured |
| Small exact v5 | auto | auto | measured | measured | measured | measured | measured | measured | measured | measured | measured | measured |
| Small hard due | auto | auto | measured | measured | measured | measured | measured | measured | measured | measured | measured | measured |
| Small + downtime | auto | auto | measured | measured | measured | measured | measured | measured | measured | measured | measured | measured |
| Stress hybrid | auto | auto | measured | n/a | measured | heuristic | measured | measured | measured | measured | measured | measured |
| Stress + LNS | auto | auto | measured | n/a | measured | heuristic | measured | measured | measured | measured | measured | measured |
| Stress auto | auto | auto | measured | depends | measured | depends | measured | measured | measured | measured | measured | measured |
| Real normal day | from data | from data | measured | measured | measured | measured | measured | measured | measured | measured | measured | measured |
| Real peak day | from data | from data | measured | measured | measured | measured | measured | measured | measured | measured | measured | measured |
| Real replan | from data | from data | measured | measured | measured | measured | measured | measured | measured | measured | measured | measured |

ستون‌های `measured` عمداً با حدس پر نشده‌اند. `CAPACITY_REPORT.md` آن‌ها را از اجرای واقعی همان commit پر می‌کند.

---

## 13. Historical evidence و مرز ادعا

Repository چند anchor توسعه قدیمی دارد؛ برای مثال stress fixture قدیمی با 52 Job / 1739 Batch در توسعه heuristic/local-search در حد چند ثانیه گزارش شده بود. همچنین benchmarkهای قدیمی small exact و synthetic suite وجود دارند.

این اعداد برای regression history مفیدند اما **current-v5 runtime claim نیستند**، چون:

- objective semantics عوض شده؛
- exact path اکنون staged v5 است؛
- validator و scenario preparation سخت‌تر شده‌اند؛
- hybrid budget semantics تغییر کرده؛
- branch و dependency version تغییر کرده‌اند.

بنابراین عدد نهایی runtime/compute فقط از runner جدید روی release candidate معتبر است.

---

## 14. پروتکل Benchmark نهایی قبل از Production

برای هر hardware candidate:

1. checkout یک commit SHA ثابت؛
2. `pip install -r requirements-dev.txt`؛
3. full regression suite؛
4. اجرای runtime matrix با حداقل 10 repetition؛
5. اجرای 4–8 هفته historical replay؛
6. جداکردن Normal / Peak / Disruption / Replan؛
7. ذخیره JSON خام و report؛
8. گزارش p50/p90/p95/max؛
9. ثبت Peak RSS و Effective CPU Cores؛
10. بررسی validator و proof status؛
11. انتخاب hardware با headroom؛
12. تکرار benchmark روی hardware نهایی production.

---

## 15. نتیجه

از این نقطه به بعد عبارت‌هایی مثل «این مدل روی ورودی واقعی حدود X ثانیه زمان می‌برد» فقط وقتی معتبرند که کنار آن حداقل این موارد وجود داشته باشد:

```text
commit SHA
scenario/workload
Jobs/Batches/Arc count
engine/profile
proof/status
hardware
Python/SciPy version
wall p50/p95
CPU seconds/effective cores
peak RSS
validator result
```

این benchmark framework عمداً زمان، کیفیت جواب و قدرت پردازشی را در یک گزارش واحد نگه می‌دارد تا انتخاب بین Exact، Hybrid و LNS بر اساس evidence باشد، نه حدس.
