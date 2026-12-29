# Optimizer v2.2 — HISTORICAL / SUPERSEDED DOCUMENT

> این فایل برای traceability تاریخی نگه داشته شده است. **وضعیت current مدل نیست.** برای semantics جاری از `README.md`, `docs/OPERATIONS.md`, `docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md`, `docs/MODEL_FOUNDATION_DRAFT_FA.md` و `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` استفاده کنید.

## چرا این سند هنوز نگه داشته شده؟

v2.2 مرحله‌ای بود که repository از یک scheduler اولیه به architecture صنعتی‌تر با این ویژگی‌ها رسید:

- gap insertion و multi-start؛
- downtime-aware calendars؛
- baseline/freeze replanning؛
- deterministic shared inventory allocation؛
- hierarchical service-first objective اولیه؛
- local search / pair swap؛
- independent validation؛
- synthetic backtesting.

این مسیر پایه بسیاری از قابلیت‌های current v2.5 شد، اما چند ادعای این فایل دیگر current نیستند.

## چیزهایی که از v2.2 superseded شده‌اند

### Objective

v2.2 از `hierarchical_v2` صحبت می‌کرد. Current software contract `hierarchical_v3` است.

### Exact solver

v2.2 می‌گفت exact hierarchical هنوز وجود ندارد و v4 فقط legacy scalar را دقیق حل می‌کند. اکنون:

- MILP v4 همچنان فقط `legacy_weighted` است؛
- MILP v5 staged exact hierarchical وجود دارد.

### Coverage/surplus

v2.2 route-safe surplus را future work می‌دانست. اکنون `production_utility_policy` route-safe optional route expansion را پیاده می‌کند، هرچند joint variable-lot sizing و joint inventory allocation هنوز باقی مانده‌اند.

### Shared Final accounting

Shared positive Final inventory و non-unit Final-stage coefficient اکنون native final-equivalent accounting دارند.

### Continuous windows / min-max lot sizing

v2.5 اضافه کرده است:

- merging touching capacity windows وقتی priced extension خاموش است؛
- bounded adaptive min/max lot partition قبل از scheduling.

### Explicit hierarchical heuristic

در v2.5، explicit `engine: heuristic` restartها را با full v3 policy key مقایسه می‌کند؛ weighted scalar legacy دیگر winner نهایی hierarchical restartها را انتخاب نمی‌کند.

## Historical benchmark anchors

اعداد زیر فقط frozen development evidence هستند:

- small legacy exact: حدود 14 jobs / 238 batches؛
- stress legacy/hybrid: حدود 52 jobs / 1,739 batches؛
- synthetic 42-day suite؛
- archived legacy-compatible objective/runtime outputs.

این اعداد نباید به current v5 SLA یا factory savings تبدیل شوند.

## چیزهایی که هنوز از v2.2 معتبر مانده‌اند

فلسفه‌های زیر همچنان معتبرند:

1. plant/process truth باید از scenario policy جدا باشد؛
2. solver success جای independent validation را نمی‌گیرد؛
3. shortage/service باید بر KPIهای پایین‌تر غالب باشد؛
4. replanning باید همان model را با state جدید اجرا کند؛
5. synthetic evidence جای historical/factory evidence نیست؛
6. hard rules نباید برای رسیدن به feasibility بی‌صدا soft شوند.

## Current migration map

| موضوع v2.2 | current reference |
|---|---|
| objective hierarchy | `docs/OBJECTIVE_POLICY_V22.md` + current README/model docs |
| exact hierarchical | `banbury_aps/milp_v5.py` |
| solver routing | `optimizer.py` |
| service accounting | `banbury_aps/service_accounting.py` |
| continuous windows | `banbury_aps/preprocess.py` |
| min/max lot sizing | `banbury_aps/lot_sizing.py` |
| model redesign proposal | `docs/MODEL_FOUNDATION_DRAFT_FA.md` |
| complete issue list | `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` |
| real-day protocol | `docs/REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` |

## Production-readiness boundary

این سند تاریخی نباید برای production sign-off استفاده شود. Current release gates شامل trusted regression execution، authoritative plant data، P0 ambiguity resolution، current runtime benchmark، 4–8 weeks historical replay، real WIP/replanning و planner/process sign-off هستند.
