# گزارش Review مدل و تست — 2026-09-25

این سند نتیجه‌ی review بازخورد استاد، فایل «مدلسازی»، foundation جدید و کد runtime فعلی است. هدف آن تفکیک سه چیز است:

1. **تصمیم معماری مدل** که می‌توان همین حالا قطعی کرد؛
2. **policy پیش‌فرض نرم‌افزار** که قابل تغییر است؛
3. **واقعیت کارخانه** که بدون داده/تأیید process owner نباید حدس زده شود.

---

## 1. تصمیم‌های معماری که تثبیت شدند

### 1.1 هویت عملیات

واحد پایه مدل:

```text
r = (product, stage)
```

است، نه compound به‌تنهایی. compound همچنان برای processing/setup/inventory mapping وجود دارد.

متغیر مقدار مقصد:

```text
Q[r,k,m]
```

است و activation/time/window/sequence متغیرهای جدا اما لینک‌شده‌اند.

### 1.2 route و predecessor

رابطه پیش‌نیازی صریح است:

```text
A^R subset of R x R
```

و ضریب روی هر arc با convention واحد تعریف می‌شود:

```text
a_uv = upstream physical batches / downstream physical batch
```

در داده فعلی repository که `gamma_r` برابر batches-of-stage per final-equivalent است:

```text
a_uv = gamma_u / gamma_v
```

### 1.3 تقاضا

Customer demand فقط برای Final است. برای Master1/Master2 تقاضای مصنوعی مستقل ساخته نمی‌شود؛ نیاز upstream از Final demand + material-flow ناشی می‌شود.

### 1.4 افق سرویس و برنامه‌ریزی

دو مفهوم جدا هستند:

```text
H_service <= H_plan
```

- `H_service`: زمان سنجش تعهد امروز؛
- `H_plan`: look-ahead واقعی schedule.

برای سازگاری عقب‌رو، اگر فقط `horizon_sec` موجود باشد هر دو برابر همان مقدار هستند. **هیچ 32h پیش‌فرض اجباری در کد اختراع نشده است.** اگر کارخانه 32h، 36h یا 48h بخواهد باید صریح config شود.

### 1.5 late recovery

Objective پیشنهادی جدید با نام `hierarchical_v4` تعریف می‌شود و ترتیب بخش سرویس آن:

```text
EOD/service shortage
-> shortage fairness
-> recovery area
-> production utility
-> tardiness
-> remaining operational/stability criteria
```

است.

`hierarchical_v3` برای reproducibility تغییر معنا نمی‌دهد.

### 1.6 setup

setup مقصد حداقل transition-dependent است:

```text
setup[c_prev,c_next,m]
```

کد helper جدید schema اختیاری `rules.setup_sec_by_transition` را می‌پذیرد و فقط وقتی داده transition موجود نیست به `between_priority_sec[m]` فعلی fallback می‌کند.

### 1.7 weighing در replanning

قاعده مدل‌شده:

```text
heavy + Master1 + weighing_not_done -> release >= replan_time + 7200
```

Master2 همان 2h را دوباره دریافت نمی‌کند.

### 1.8 Shift

`Q` shift-indexed نمی‌شود. سهم یک job از هر شیفت از overlap بازه `[S,E]` با intervalهای شیفت محاسبه می‌شود. اگر کارخانه بخواهد APS خودش mode شیفت normal/overlap/cooperation را انتخاب کند، آن تصمیم باید binary جداگانه داشته باشد.

### 1.9 Big-M

`M=inf` یا یک M سراسری بزرگ رد می‌شود. برای sequence:

```text
M_ij = max(0, UB(E_i) + setup_ij - LB(S_j))
```

و برای precedence همان فرم با lag استفاده می‌شود.

---

## 2. policyهای محافظه‌کارانه تا زمان تأیید کارخانه

### 2.1 partial upstream consumption

چون از منابع فعلی معلوم نیست downstream می‌تواند قبل از تکمیل کل priority بالادست مصرف را شروع کند یا نه، software contract پایه باید محافظه‌کار باشد:

```text
material_transfer_mode = complete_lot_after_age
```

یعنی downstream پس از completion + aging upstream مجاز است. اگر process owner مصرف تدریجی را تأیید کند، formulation به cumulative/sub-lot flow ارتقا می‌یابد. این یک **default محافظه‌کارانه نرم‌افزاری** است، نه ادعای واقعیت کارخانه.

### 2.2 recovery checkpoints

cadence دلخواه مثل «هر دو ساعت» به‌صورت پیش‌فرض hard-code نمی‌شود. checkpointها صریح config می‌شوند. هرچه checkpointها ریزتر باشند `RECOVERY_AREA` تقریب دقیق‌تری از زمان جبران می‌دهد.

### 2.3 shift mode

تا وقتی تعریف دقیق normal/overlap/cooperation، boundary و cost ارائه نشده، مدل فقط schedule را به shift report می‌کند و shift mode را decision variable نمی‌کند.

---

## 3. Review کد runtime فعلی

### 3.1 نکته درست موجود

runtime فعلی route stage coefficient را در final-equivalent نگه می‌دارد. برای مثال coefficient خاص BHLVX در HTU/ILU/IRU در generator فعلی با backward propagation استفاده می‌شود؛ تعریف arc جدید `gamma_u/gamma_v` با همین convention سازگار است.

### 3.2 شکاف مهم service accounting

`hierarchical_v3` فعلی همه Final jobهای schedule‌شده را در service availability حساب می‌کند، بدون اینکه برای shortage اصلی بپرسد job دقیقاً تا EOD آماده شده یا بعد از آن. بنابراین صرفاً بزرگ‌کردن `horizon_sec` به 32h و نگه‌داشتن v3 می‌تواند Final دیررس را اشتباهاً on-time credit کند.

برای رفع این شکاف، تابع جدید:

```text
scheduled_final_equivalents_by_checkpoint(...)
```

اضافه شد که service را با `ready_after_age_sec` یا `end + age` تا timestamp مشخص محاسبه می‌کند.

### 3.3 objective v4 audit

ماژول:

```text
banbury_aps/objective_policy_v4.py
```

EOD shortage، fairness و late-recovery را با checkpoint accounting محاسبه می‌کند و surplus utility را پایین‌تر از recovery قرار می‌دهد.

### 3.4 مرز صداقت implementation

Exact MILP v5 و heuristic dispatch قدیمی هنوز به‌صورت پیش‌فرض روی `hierarchical_v3` هستند. ماژول v4 در این PR **contract/audit implementation** است و نباید تا زمان wiring کامل exact/search dispatch به‌عنوان «solver v4 production-ready» معرفی شود.

همچنین formulation مقصد `Q[r,k,m]` هنوز جایگزین generated fixed `q_j` runtime نشده است. این PR ابتدا semantics و تست‌های قابل‌اعتماد را تثبیت می‌کند تا migration solver روی قرارداد ناپایدار ساخته نشود.

---

## 4. تست‌هایی که اضافه شدند

فایل:

```text
tests/test_model_vnext_contract.py
```

موارد زیر را پوشش می‌دهد:

- backward compatibility افق قدیمی؛
- `H_service < H_plan` و recovery checkpoints؛
- رد checkpoint خارج از planning horizon؛
- ساخت route-operation و sparse arcs؛
- convention دقیق conversion coefficient؛
- transition-specific setup + fallback؛
- 2h weighing فقط برای heavy Master1؛
- shift overlap reporting برای job عبوری از مرز شیفت؛
- pair-specific Big-M؛
- کاهش recovery metric با تحویل زودتر بعد از EOD.

فایل:

```text
tests/test_objective_policy_v4.py
```

دو schedule با shortage یکسان در EOD می‌سازد ولی completion متفاوت بعد از EOD دارد و بررسی می‌کند schedule با recovery زودتر lexicographically بهتر رتبه بگیرد.

---

## 5. شواهد اجرای تست

در محیط کاری مستقل، contract helper با import واقعی package layout اجرا شد:

```text
9 passed
python -m compileall banbury_aps -> success
```

یک smoke test مستقل برای منطق objective v4 نیز اجرا شد و سناریوی «shortage برابر در EOD، recovery متفاوت» پاس شد.

### GitHub Actions

PR #28 یک CI run ساخته است، اما job قبل از اجرای steps fail شده و `steps=null` گزارش شده است. بنابراین این run **نه pytest failure است و نه pytest pass**. تا زمانی که runner واقعاً stepها را اجرا نکند، full repository regression claim ثبت نمی‌شود.

---

## 6. مواردی که هنوز داده کارخانه می‌خواهند، نه حدس مدل‌ساز

این‌ها unresolved باقی می‌مانند چون منبع فعلی جواب قطعی نمی‌دهد:

- آیا material transfer داخل یک priority تدریجی است یا فقط بعد از completion؟
- ماتریس واقعی transition setup/cleaning؛
- تعریف دقیق normal/overlap/cooperation shift modes و هزینه/ظرفیت هرکدام؛
- مقدار operational `H_plan`؛
- Heavy/Master-2 machine scope نهایی؛
- resource capacity واقعی weighing/QC/pallet/operator اگر bottleneck هستند؛
- WIP lot-level state واقعی (`qty_done`, `qty_remaining`, QC/age/provenance).

این موارد باید configurable/Needs data بمانند؛ جایگزین‌کردنشان با عدد حدسی مدل را ظاهراً کامل ولی از نظر صنعتی غلط می‌کند.

---

## 7. قدم بعدی implementation

پس از تأیید contract بالا، migration اصلی runtime باید به این ترتیب انجام شود:

```text
joint Q/X lot sizing
-> endogenous inventory/material flow
-> exact time-phased service + recovery inside MILP
-> WIP/replanning state
-> resource capacities
-> independent validator parity
-> benchmark + historical replay
```

تا آن زمان v3 baseline برای reproducibility حفظ می‌شود و v4 به‌صورت صریح از آن تفکیک می‌شود.
