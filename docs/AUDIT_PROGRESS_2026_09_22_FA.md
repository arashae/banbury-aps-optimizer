# وضعیت نهایی ممیزی — ۲۲ سپتامبر ۲۰۲۶

این فایل وضعیت مهندسی فعلی Banbury APS را بعد از پیاده‌سازی Exact MILP v5، hardening و native final-equivalent service accounting ثبت می‌کند.

## اصلاحات بسته‌شده

### Solver / Objective

- `hierarchical_v3` در Exact MILP v5 به‌صورت staged lexicographic پیاده شده است.
- Local/Cross-machine/Pair Swap در مسیر Hierarchical مستقیماً با کلید v3 انتخاب می‌شوند.
- LNS فقط Candidate کامل و non-worsening نسبت به کل Key را قبول می‌کند.
- Stage بعدی Exact فقط بعد از بسته‌شدن Stage بالاتر باز می‌شود.
- Fix tolerance مرحله‌ها absolute است.
- Exact / approximate closure / partial proof سه Status جدا دارند.

### Customer service

- Shortage فقط در سطح customer-facing Final محاسبه می‌شود؛ upstream دوباره شمرده نمی‌شود.
- Shared positive Final inventory از Job Universe canonical یک‌بار تخصیص داده می‌شود و double-count نمی‌شود.
- Final-stage coefficient غیر `1.0` در واحد Final-equivalent تبدیل می‌شود.
- Exact v5، Heuristic service-priority و Independent Audit اکنون همین تعریف واحد را استفاده می‌کنند.
- Guard موقت مربوط به shared Final / non-unit Final coefficient حذف شده است.
- Regression مستقل برای Exact و Heuristic هر دو edge-case اضافه شده است.

### Input / validator

- `NaN/Inf`، batch اعشاری، reference ناشناخته و calendar/config malformed در preflight رد می‌شوند.
- Scenario preparation idempotent و fail-fast شده است.
- Shift-extension tier contract متمرکز و validate می‌شود.
- Validator duplicate/missing/unknown job، identity، quantity، duration، timing، shift, downtime, setup, precedence/aging و frozen commitments را مستقل بررسی می‌کند.

### Solver status / timing

- Solver failure با `VALIDATION_FAILED` mask نمی‌شود.
- Benchmark validation دوباره اجرا نمی‌شود و wall time inflate نمی‌شود.
- Hierarchical Hybrid یک shared phase-admission wall budget دارد و overrun Phase شروع‌شده را گزارش می‌کند.
- `hard_due_dates=true` در release line فعلی Exact-only است؛ `auto` Exact را force می‌کند و explicit heuristic/hybrid/local fail-fast می‌شوند.

### Lot/calendar correctness

- Downtime normalization قبل از Job Generation انجام می‌شود.
- ترتیب Lotهای شماره‌دار دیگر با string sort (`L10` قبل `L2`) خراب نمی‌شود.
- Special Final precedence/spacing روی ترتیب واقعی generation قفل شده است.

## مواردی که دیگر blocker کدی نیستند

- Exact hierarchical backend وجود دارد.
- Route-safe surplus وجود دارد.
- Shared Final stock و non-unit Final coefficients native هستند.
- Hard Due contract برای این release line صریح و Exact-only است.
- CI failure از solver/test failure تفکیک شده است.

## موارد باز واقعی

### 1. GitHub Actions / Trusted Regression Run — Issue #3

Hosted Actions همچنان قبل از ایجاد Step/Log fail می‌شود (`steps=null`). بنابراین:

- نمی‌توان گفت pytest pass شده؛
- نمی‌توان گفت pytest fail شده؛
- قبل از Production Release باید Full Regression Suite واقعاً روی Runner معتبر اجرا و نتیجه برای همان Commit آرشیو شود.

این مسئله Infrastructure است، نه bug شناخته‌شده Solver.

### 2. Heavy/Master-2 Plant Scope — Issue #7

Source تاریخی rule را A-specific توصیف می‌کند، در حالی که interpretation جدید stateful در بخش‌هایی broadتر است. بدون تأیید Plant Owner نباید حدس بزنیم.

تا زمان تأیید:

- restricted `weighing_policy_machines` fail-fast می‌شود؛
- رفتار broad فعلی نباید به‌عنوان Plant Fact قطعی گزارش شود؛
- Production Gate برای این rule نیاز به sign-off دارد.

### 3. Production evidence/data

برای Production Release هنوز لازم است:

- Demand/Due authoritative feed؛
- Usable Inventory با QC/Aging/Reservation؛
- WIP و actual completed/in-process state؛
- Material/Weighing readiness؛
- Live downtime/calendar؛
- Setup matrix کامل؛
- calibration محصول/Surplus/Extension/Emergency؛
- حداقل 4–8 هفته Historical Replay؛
- Shadow Planning و ثبت Planner Overrides؛
- Runtime/SLA روی deployment hardware.

## نتیجه مهندسی

در محدوده semantics و داده‌هایی که اکنون مدل شده‌اند، bugهای شناخته‌شده audit یا اصلاح شده‌اند یا برای rule کارخانه‌ای نامشخص fail-fast شده‌اند. هیچ edge-domain شناخته‌شده‌ای نباید silently با تعریف متفاوت بین Exact/Heuristic/Audit حل شود.

این به معنی Production Certificate نیست: CI واقعی و Plant/Data validation هنوز Gateهای خارجی ضروری‌اند.