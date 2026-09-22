# وضعیت ممیزی، اصلاحات و کارهای باقی‌مانده — ۲۲ سپتامبر ۲۰۲۶

این سند snapshot وضعیت branch `feature/hierarchical-v3-exact-v5` بعد از دور جدید audit و hardening است. هدفش این است که هیچ اصلاح یا محدودیت مهم فقط در conversation history باقی نماند.

**Head قبل از ایجاد این سند:** `dd40120c4c3e965b5ab2b97a60a50aebee48c380`

این سند جای `MODEL.md`، `OBJECTIVE_POLICY_V22.md` یا `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md` را نمی‌گیرد. آن‌ها همچنان authoritative semantics هستند. این فایل یک ledger مهندسی از «چه چیزی اصلاح شد / چه چیزی هنوز باز است» است.

---

## 1. اصلاحات انجام‌شده در این دور

### 1.1 Hard-due routing و قرارداد feasibility

- برای `hard_due_dates=true` مسیر exact به‌صورت صریح تست شد و auto routing در حال حاضر hard-due را به exact MILP می‌فرستد تا heuristic نتواند soft tardiness را به‌جای hard feasibility جا بزند.
- regression مخصوص explicit heuristic rejection و auto exact routing اضافه شد.
- commitهای مرتبط: `301285b`, به‌همراه تست‌های correctness موجود.

**وضعیت:** ایمن به‌صورت fail-fast/exact-routing؛ native hard-due داخل heuristic هنوز باز است.

### 1.2 Independent validator hardening

Validator از یک check ساده به release gate دفاعی ارتقا پیدا کرد:

- malformed/non-mapping rows را reject می‌کند؛
- `NaN`/`Inf` و numeric payload خراب را crash نمی‌کند و error گزارش می‌دهد؛
- duplicate scheduled و duplicate unscheduled را تشخیص می‌دهد؛
- coverage duplication/missing/unknown job را بررسی می‌کند؛
- canonical identity شامل compound/product/stage/quantity و در صورت وجود type/source را کنترل می‌کند؛
- `duration_sec`, `ready_after_age_sec`, `due_sec`, `tardiness_sec`, `shift_index` و زمان‌های start/end را با canonical job و calendar تطبیق می‌دهد؛
- frozen-job identity را سخت‌گیرانه‌تر بررسی می‌کند؛
- regression mutation برای validator اضافه شد.

commitهای مرتبط:

- `551ced0` — harden independent schedule validation
- `c018c97` — validator mutation regressions
- `b9d0196` — optional unscheduled stage compatibility fix

**وضعیت:** بسته برای edge-caseهای فعلی؛ بعد از هر تغییر output schema باید این validator هم sync شود.

### 1.3 Scenario-policy hardening

`prepare_operational_scenario(...)` و surplus preparation سخت‌گیرانه‌تر شدند:

- batch quantityهای fractional دیگر silent `int(...)` truncate نمی‌شوند؛
- `NaN/Inf` در priority/due/multiplier/utility values رد می‌شوند؛
- prepared scenario دوباره revalidate می‌شود و mutation ناسازگار در `_service_demand_by_product` یا production target قبول نمی‌شود؛
- production cap، target surplus و zero-demand stock-building guardها حفظ و سخت‌تر شدند؛
- disabled utility policy نمی‌تواند stale utility value وارد policy key کند.

commitهای مرتبط:

- `502c115` — harden scenario policy parsing/idempotence
- `850540b` — scenario-policy regression coverage

**وضعیت:** بسته برای malformed-policy inputs شناخته‌شده.

### 1.4 Shift-extension capacity policy hardening

- tier values باید finite و معتبر باشند؛
- regular zero-cost tier contract حفظ شد؛
- extra seconds باید unique/increasing و cost nondecreasing باشد؛
- nominal shift windowها و horizon malformed fail-fast می‌شوند؛
- regression برای `NaN/Inf` و malformed tiers اضافه شد.

commitهای مرتبط:

- `d1281ab`
- `7a43539`

**وضعیت:** بسته برای validation contract فعلی.

### 1.5 Preflight بازنویسی/سخت‌گیری

Preflight دیگر نباید خودش روی input بد crash کند یا typo را تا solver عبور دهد. checkها توسعه پیدا کردند برای:

- non-finite temporal/solver controls؛
- integer-like batch quantities؛
- unknown machine در shifts/downtime/rules/eligibility overrides؛
- unknown compound/product references؛
- route-stage coefficient روی compound خارج از route؛
- invalid batch limits و objective weights؛
- priority/due maps با product ناشناخته؛
- malformed calendar intervals؛
- compound mapهای scenario با key/value نامعتبر.

commitهای مرتبط:

- `67d4a92` — structural preflight hardening
- `082fc26` — regression tests for references/ranges

**وضعیت:** بخش عمده بسته؛ باید همراه اضافه‌شدن هر config جدید توسعه یابد.

### 1.6 Service accounting canonicalization

یک inconsistency مهم پیدا شد: policy audit قبلاً usable Final inventory را مستقیم از `usable_inventory` برای هر product credit می‌کرد. در routeهایی که Final مشترک دارند، یک stock می‌توانست دوبار credit شود. همچنین Final-stage coefficient غیر۱ به final-equivalent درست تبدیل نمی‌شد.

اصلاحات:

- ماژول مشترک `banbury_aps/service_accounting.py` اضافه شد؛
- allocation واقعی Final inventory از canonical generated job universe infer می‌شود؛
- scheduled Final output به final-equivalent تبدیل می‌شود؛
- direct/rework shortage از canonical job quantity خوانده می‌شود، نه payload قابل‌دستکاری output row؛
- `objective_policy.py` به accounting مشترک وصل شد؛
- regressions برای shared Final stock، coefficient غیر۱ و tampered direct row اضافه شد.

commitهای مرتبط:

- `7676873` — shared service-accounting helper
- `3e0c2a2` — canonical policy audit integration
- `d92de5b`, `42ca544` — regression coverage

**guard موقت:** exact/heuristic هنوز native support کامل برای shared Final positive stock بین چند product و Final-stage coefficient غیر۱ ندارند. تا refactor solverها، public solve path این domain را fail-fast می‌کند تا جواب غلط silently تولید نشود.

commitهای guard:

- `b3b468d`
- `7a6d4f7`
- `c18b1f8`

**وضعیت:** audit/accounting درست شده؛ native exact + heuristic implementation برای برداشتن guard هنوز باز است.

### 1.7 Solver-status semantics

مشکل: اگر solver خودش `INFEASIBLE`/`LIMIT`/`ERROR` برگرداند، post-validator نباید آن status را با `VALIDATION_FAILED` mask کند.

اصلاح:

- policy objective فقط برای incumbent موفق محاسبه می‌شود؛
- failed solve یک policy key ساختگی نمی‌گیرد؛
- validation روی failed solve diagnostic باقی می‌ماند؛
- فقط candidateای که solver آن را موفق دانسته ولی independent validator رد می‌کند به `VALIDATION_FAILED` تبدیل می‌شود؛
- `release_eligible` و solver-success semantics صریح‌تر شدند.

commitهای مرتبط:

- `e3d14be`
- `80ac24f`

**وضعیت:** بسته.

### 1.8 Benchmark validation/timing semantics

مشکل: benchmark بعد از `solve_auto(...)` دوباره `validate_result(...)` اجرا می‌کرد؛ در حالی که `solve_auto` خودش validation release gate دارد. این باعث double validation و runtime inflation می‌شد.

اصلاح:

- benchmark validation embedded در result را reuse می‌کند؛
- timing scope به end-to-end `solve_auto` تغییر کرد؛
- regression benchmark sync شد.

commitهای مرتبط:

- `eba1a41`
- `b3dafdc`

**وضعیت:** بسته.

### 1.9 Exact lexicographic proof semantics

مشکل: `allow_approximate_lexicographic_proof=true` قبلاً حتی وقتی همه stageها واقعاً با gap≈0 حل می‌شدند، نتیجه را approximate label می‌کرد.

اصلاح:

- approximate opt-in فقط اجازه closure تقریبی است؛
- اگر تمام stageها واقعاً exact proof داشته باشند، `OPTIMAL_LEXICOGRAPHIC` و exact flags حفظ می‌شوند؛
- اگر closure فقط با gap غیرصفر ممکن شده باشد، status/flags approximate باقی می‌مانند.

commitهای مرتبط:

- `c4273c8`
- `ef6b8f4`

**وضعیت:** بسته برای semantics فعلی proof contract.

### 1.10 Hierarchical hybrid shared wall budget

مشکل audit قدیمی: multi-start + local search + pair swap + LNS budget سراسری نداشتند و `solve_seconds` فقط زمان candidate انتخاب‌شده را نشان می‌داد.

اصلاح در `dd40120`:

- کل hierarchical portfolio یک `solver_time_limit_sec` مشترک برای **phase admission** دارد؛
- candidate صفر همیشه اجازه شروع دارد تا حداقل یک incumbent attempt وجود داشته باشد؛
- بعد از اتمام budget فاز جدید شروع نمی‌شود؛
- فازی که شروع شده atomic تمام می‌شود تا state ناقص ندهد؛
- overrun فاز آخر صریحاً گزارش می‌شود؛
- تعداد requested/evaluated candidates، per-phase time و budget exhaustion ثبت می‌شود؛
- `result.solve_seconds` اکنون portfolio wall time را report می‌کند.

**محدودیت باقی‌مانده:** hard interruption وسط یک local/LNS phase هنوز وجود ندارد؛ budget از نوع admission budget است، نه preemptive deadline.

---

## 2. کارهایی که هنوز باز هستند

ترتیب زیر priority ادامه audit است.

### P0 — قبل از merge

1. **Native service accounting در exact v5 و heuristic**
   - shared positive Final inventory بین چند product باید بدون fail-fast guard درست مدل شود؛
   - Final-stage coefficient غیر۱ باید در exact shortage/surplus constraints و heuristic service-critical logic به final-equivalent تبدیل شود؛
   - بعد از regression exact/audit/heuristic agreement، guard موقت برداشته شود.

2. **Hard-due native heuristic support یا تثبیت قرارداد exact-only**
   - اگر heuristic باید hard due را پشتیبانی کند، insertion/rebuild/local-search باید due upper bound را داخل feasibility enforce کنند؛
   - در غیر این صورت docs/config باید exact-only بودن آن را authoritative اعلام کنند. در وضعیت فعلی exact-only guard امن‌تر است.

3. **Trusted full regression execution**
   - GitHub Actions run روی head `dd40120` نیز قبل از اجرای هر step شکست خورده است؛ job `106669379073` دارای `steps=[]`, `runner_id=0` است.
   - این **pytest failure نیست** ولی **هیچ test-pass claim هم نمی‌دهد**.
   - branch نباید تا اجرای واقعی test suite روی runner قابل اعتماد merge شود.

4. **Documentation sync برای تغییرات این دور**
   - `VALIDATION.md`: test count قدیمی `29` و validator description باید sync شود؛
   - `CHANGELOG.md`: hardeningهای 22 Sep و budget semantics اضافه شود؛
   - `DOCS_INDEX.md`: این progress ledger و guardهای جدید لینک شوند؛
   - `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`: shared admission budget و proof semantics نهایی sync شوند؛
   - `CONFIGURATION.md`: hard-due routing/unsupported service-accounting domains و budget semantics روشن شوند؛
   - `MODEL.md`/`MODEL_FA.md` و `OBJECTIVE_POLICY_V22.md`: final-equivalent accounting/guard فعلی با کد همگام شود؛
   - `BENCHMARKS.md`, `OPERATIONS.md`, `DEPLOYMENT_CHECKLIST.md`, `DATA_ISSUES.md` برای status فعلی بررسی و در صورت نیاز update شوند.

### P1 — correctness / model consistency

5. **Heavy/Master-2 rule scope**
   - بعضی docs تاریخی rule را A-specific نوشته‌اند؛ v5/audit جدید sequence state را بر هر machine اعمال می‌کند.
   - باید از source traceability/plant evidence معلوم شود rule واقعاً global است یا mixer-specific؛ بدون evidence نباید semantics حدس زده شود.

6. **Validator / exact / heuristic parity audit کامل**
   - eligibility, setup, heavy-relief, emergency routing, shift tiers, freeze, hard due و service accounting برای tiny crafted cases سه‌طرفه compare شوند.

7. **Unscheduled reinsertion / shortage recovery neighborhoods**
   - local/pair search عمدتاً schedule موجود را rearrange می‌کنند؛ re-admission کارهای unscheduled هنوز محدود است.
   - LNS/repair باید بتواند در صورت آزادشدن ظرفیت، service-critical dropped work را دوباره وارد کند بدون تخریب higher-priority policy components.

8. **Preemptive wall-clock deadline در neighborhoodهای سنگین**
   - shared admission budget اکنون وجود دارد؛ interrupt امن داخل local/LNS هنوز وجود ندارد.
   - برای SLA سخت، neighborhood functions باید deadline-aware iteration limits داشته باشند.

### P2 — evidence / deployment

9. **Re-benchmark current branch**
   - benchmarkهای قدیمی v1/v2/legacy نباید به v2.4/v5 نسبت داده شوند؛
   - بعد از green tests، small exact, stress hybrid, LNS و disruption benchmark با commit SHA جدید rerun شوند.

10. **Historical plant replay 4–8 هفته**
    - بدون داده واقعی هیچ claim کارخانه‌ای درباره savings/service/runtime پذیرفته نیست.

11. **Plant-data gaps**
    - BOM/material availability واقعی، QC/hold/expiry، aging-floor/pallet capacity، live WIP، manpower/skill و calibration هزینه‌های overtime/emergency هنوز نیاز به داده authoritative دارند.

---

## 3. وضعیت CI در زمان این snapshot

آخرین run مشاهده‌شده برای head `dd40120`:

- workflow run: `35704289401`
- conclusion: `failure`
- job: `106669379073`
- `steps=[]`
- `runner_id=0`

بنابراین نتیجه فعلی فقط این است که hosted runner قبل از اجرای stepها allocate نشده/شکست خورده. **نه می‌توان گفت تست‌ها fail شده‌اند و نه می‌توان گفت pass شده‌اند.**

---

## 4. قانون ادامه‌کار از این نقطه

برای هر fix بعدی:

1. ابتدا authoritative docs/source traceability بررسی شود؛
2. bug/contract با یک regression قابل‌بازتولید تعریف شود؛
3. fix کوچک و مستقل commit شود؛
4. regression همان fix commit شود؛
5. این ledger و docs authoritative در صورت تغییر semantics sync شوند؛
6. هیچ `OPTIMAL`, `VALID`, `CI passed`, runtime یا benchmark claim بدون evidence همان commit نوشته نشود.

---

## 5. نتیجه snapshot

تا head `dd40120` چند دسته باگ correctness/reporting/input validation بسته شده‌اند و branch از نظر fail-fast و observability بسیار سخت‌گیرانه‌تر از audit اولیه است. مهم‌ترین technical debt باز، **برداشتن guard موقت service accounting از طریق native exact/heuristic support**، **حل قرارداد hard-due heuristic**، **رفع ambiguity قانون Heavy/Master-2** و **گرفتن یک full trusted test execution** است.

تا بسته‌شدن P0ها این branch برای merge نهایی/production release آماده اعلام نمی‌شود.
