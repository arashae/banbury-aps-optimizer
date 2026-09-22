# وضعیت ممیزی، اصلاحات و کارهای باقی‌مانده — ۲۲ سپتامبر ۲۰۲۶

این سند ledger مهندسی branch `feature/hierarchical-v3-exact-v5` است: چه چیزی اصلاح شده، چه guardهایی عمداً فعال‌اند، کدام semantics authoritative شده و چه چیزهایی هنوز واقعاً باز است.

این فایل جای specificationهای authoritative را نمی‌گیرد. در اختلاف semantics از این ترتیب استفاده شود:

1. `MODEL.md` / `MODEL_FA.md`
2. `OBJECTIVE_POLICY_V22.md`
3. `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`
4. `CONFIGURATION.md`
5. code + regression evidence

---

# 1. اصلاحات انجام‌شده در audit فعلی

## 1.1 Hard-due feasibility contract

مشکل: heuristic قدیمی Tardiness را soft optimize می‌کرد و اگر `hard_due_dates=true` به همان مسیر می‌رفت، ممکن بود Candidate سریع بسازد ولی Due Hard را فقط validator آخر رد کند.

اصلاح:

- exact MILP hard due را به‌صورت feasibility upper bound enforce می‌کند؛
- explicit `heuristic/hybrid/matheuristic/local` با Hard Due فعلاً Fail Fast می‌شوند؛
- `engine:auto` برای Hard Due مستقل از exact-size threshold، Exact را force می‌کند؛
- regression برای heuristic rejection و auto exact forcing اضافه شده است.

commit مرتبط: `301285b` و regressionهای correctness.

### تصمیم release-line

برای **نسخه فعلی** Hard Due رسماً **Exact-only contract** است. Native hard-due heuristic support می‌تواند enhancement آینده باشد، اما نبود آن دیگر ambiguity مستنداتی نیست و نباید با fallback soft پنهان شود.

**وضعیت:** بسته برای contract فعلی.

---

## 1.2 Independent validator hardening

Validator از check ساده به release gate دفاعی ارتقا یافت:

- malformed/non-mapping row؛
- missing/duplicate scheduled ID؛
- duplicate unscheduled ID؛
- overlap scheduled/unscheduled coverage؛
- unknown/missing canonical job؛
- product/compound/stage/quantity identity؛
- optional type/source identity؛
- `NaN`/`Inf` و numeric payload خراب؛
- start/end/duration؛
- `ready_after_age_sec`؛
- due/tardiness؛
- shift index؛
- eligibility؛
- lot limit؛
- effective calendar/downtime؛
- machine sequence/setup؛
- release؛
- route precedence/aging/spacing؛
- frozen identity/machine/start؛
- batch accounting.

برای unscheduled row، fieldهای legacy مثل `stage` اجباری نیستند؛ اگر output شوند باید صحیح باشند.

commitها:

- `551ced0` — validator hardening
- `c018c97` — mutation regressions
- `b9d0196` — optional unscheduled-stage compatibility

**وضعیت:** بسته برای output contract فعلی.

---

## 1.3 Scenario-policy hardening

- Batch Fractional دیگر silent `int(...)` truncate نمی‌شود؛
- `NaN/Inf` در priority/due/multiplier/utility رد می‌شود؛
- prepared scenario مجدداً validate می‌شود؛
- mutation ناسازگار `_service_demand_by_product` / expanded target رد می‌شود؛
- production cap/target surplus/zero-demand stock-building guardها سخت‌تر شدند؛
- disabled utility policy نمی‌تواند stale utility وارد key کند.

commitها:

- `502c115`
- `850540b`

**وضعیت:** بسته برای malformed policy inputهای شناخته‌شده.

---

## 1.4 Shift-extension policy hardening

- Tier values باید finite/nonnegative باشند؛
- regular tier = `extra_sec=0,cost=0`؛
- `extra_sec` یکتا و increasing؛
- cost nondecreasing؛
- malformed nominal shift/horizon fail-fast؛
- regression برای non-finite/malformed tier اضافه شد.

commitها:

- `d1281ab`
- `7a43539`

**وضعیت:** بسته.

---

## 1.5 Preflight structural hardening

Preflight توسعه یافت تا قبل از Job Generation typo/reference/range خراب را بگیرد:

- non-finite temporal/solver controls؛
- integer-like batch quantities؛
- unknown machine در shifts/downtime/rules/eligibility؛
- unknown compound/product reference؛
- route-stage coefficient روی compound خارج از route؛
- invalid batch limits / objective weights؛
- priority/due product typo؛
- malformed calendar؛
- malformed scenario compound maps.

commitها:

- `67d4a92`
- `082fc26`

**وضعیت:** بسته برای schema فعلی؛ هر config جدید باید test/preflight خودش را اضافه کند.

---

## 1.6 Canonical service accounting

مشکل مهم audit:

1. Audit قبلی `usable_inventory[Final]` را برای هر Product مستقل credit می‌کرد؛ اگر Final مشترک بود یک stock می‌توانست چندبار حساب شود.
2. Final-stage coefficient غیر۱ به customer-equivalent تبدیل نمی‌شد.
3. Direct/Rework shortage می‌توانست به payload output row وابسته باشد.

اصلاح:

- `banbury_aps/service_accounting.py` اضافه شد؛
- Final inventory allocation واقعی از canonical generated job universe reconstruct می‌شود؛
- scheduled Final output به final-equivalent تبدیل می‌شود؛
- direct/rework shortage از canonical Job Quantity می‌آید؛
- `objective_policy.py` به accounting مشترک متصل شد؛
- regression برای shared Final، Final coefficient و tampered direct row اضافه شد.

commitها:

- `7676873`
- `3e0c2a2`
- `d92de5b`
- `42ca544`

### Guard موقت Solver

Native exact-v5 و heuristic service logic هنوز در دو edge domain زیر parity کامل ندارند:

- Positive usable Final inventory مشترک بین چند demanded Product؛
- Final-stage coefficient غیر `1.0`.

برای جلوگیری از Silent Wrong Optimization، public exact/heuristic solve فعلاً این domainها را Fail Fast می‌کند.

Guard commitها:

- `b3b468d`
- `7a6d4f7`
- `c18b1f8`

**وضعیت:** Independent audit درست؛ Native Exact/Heuristic parity هنوز P0 باز است.

---

## 1.7 Solver-status semantics

مشکل: Solver `INFEASIBLE/LIMIT/ERROR` ممکن بود بعداً با `VALIDATION_FAILED` mask شود.

اصلاح:

- Failed solve Policy Key ساختگی نمی‌گیرد؛
- Validation برای failed solve diagnostic است؛
- Solver Status اصلی حفظ می‌شود؛
- فقط Solver-success candidate که validator رد می‌کند `VALIDATION_FAILED` می‌شود؛
- Release eligibility = Solver Success + Validator Valid.

commitها:

- `e3d14be`
- `80ac24f`

**وضعیت:** بسته.

---

## 1.8 Benchmark double-validation / timing

مشکل: benchmark بعد از `solve_auto(...)` دوباره full validator اجرا می‌کرد و Wall Time را inflate می‌کرد.

اصلاح:

- benchmark از `result.kpis.validation` استفاده می‌کند؛
- timing یک اجرای کامل `solve_auto` است؛
- regression sync شد.

commitها:

- `eba1a41`
- `b3dafdc`

**وضعیت:** بسته.

---

## 1.9 Exact proof semantics

مشکل: `allow_approximate_lexicographic_proof=true` حتی اگر همه Stageها واقعاً gap≈0 بودند Result را approximate label می‌کرد.

اصلاح:

- Opt-in فقط permission است؛
- Exact proof واقعی همچنان `OPTIMAL_LEXICOGRAPHIC` می‌ماند؛
- approximate closure واقعی `APPROXIMATE_LEXICOGRAPHIC_CLOSED` است؛
- partial proof = `LEXICOGRAPHIC_LIMIT_REACHED`.

commitها:

- `c4273c8`
- `ef6b8f4`

**وضعیت:** بسته.

---

## 1.10 Hierarchical hybrid shared wall budget

مشکل: Multi-start + Local + Pair + LNS بودجه سراسری نداشت و `solve_seconds` فقط timer Candidate منتخب را نشان می‌داد.

اصلاح در `dd40120`:

- `solver_time_limit_sec` به shared **phase-admission budget** تبدیل شد؛
- Candidate صفر همیشه Attempt می‌شود؛
- بعد از Exhaustion هیچ Phase جدید شروع نمی‌شود؛
- Phase شروع‌شده atomic تمام می‌شود؛
- Overrun آخرین Phase ثبت می‌شود؛
- requested/evaluated candidates و per-phase time ثبت می‌شود؛
- `solve_seconds` کل Portfolio Wall Time است.

**محدودیت:** interrupt وسط یک Local/LNS Phase هنوز preemptive نیست.

**وضعیت:** P0 runtime accounting بسته؛ preemptive inner deadline یک P1 enhancement است.

---

## 1.11 Documentation reconciliation

بعد از درخواست صریح اینکه همه اصلاحات و کارهای باقیمانده document شوند، ابتدا این ledger ایجاد شد و سپس authoritative docs با code contract فعلی sync شدند.

commitهای documentation:

- `5120107` — ایجاد ledger اولیه `AUDIT_PROGRESS_2026_09_22_FA.md`
- `5cc2227` — `DOCS_INDEX.md`
- `adbbb3d` — `VALIDATION.md`
- `313a78d` — `CHANGELOG.md`
- `b89569f` — `DATA_ISSUES.md`
- `16bd050` — `SOURCE_TRACEABILITY.md`
- `ab2b183` — `OBJECTIVE_POLICY_V22.md`
- `04b94ec` — `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`
- `4468cac` — `CONFIGURATION.md`
- `0c51c7e` — `MODEL.md`
- `0da5ebc` — `MODEL_FA.md`
- `6c37711` — `OPERATIONS.md`
- `a73c260` — `DEPLOYMENT_CHECKLIST.md`
- `14107d0` — `BENCHMARKS.md`
- `4b448a1` — `README.md`

مهم‌ترین اصلاحات مستنداتی:

- حذف static current test-count claim؛
- `hierarchical_v2` → `hierarchical_v3` در runbook/current docs؛
- حذف claim قدیمی «MILP v5 هنوز future است»؛
- حذف claim قدیمی «route-safe surplus هنوز پیاده نشده»؛
- ثبت Hard Due exact-only contract؛
- ثبت Final-equivalent accounting و Solver guard؛
- ثبت exact/approximate proof distinction؛
- ثبت Hybrid phase-admission budget؛
- ثبت solver-status preservation؛
- ثبت Heavy/Master-2 scope conflict به‌عنوان unresolved plant semantics.

**وضعیت:** docs اصلی authoritative sync شده‌اند. هنوز چند historical/secondary document باید در sweep نهایی بررسی شوند تا متن قدیمی باقی نماند.

---

# 2. مسائل واقعاً باز

## P0 — قبل از merge/release

### P0.1 Native service-accounting parity

باید exact v5 و heuristic را به canonical final-equivalent accounting متصل کنیم تا Guard موقت برداشته شود:

- shared positive Final inventory بین Productها؛
- non-unit Final-stage coefficient؛
- exact shortage/surplus balance؛
- heuristic service-critical quantity؛
- regression سه‌طرفه Exact / Heuristic / Independent Audit.

تا قبل از آن Guard باید روشن بماند.

### P0.2 Trusted full regression execution

آخرین Hosted CI مشاهده‌شده در زمان audit:

- workflow run: `35704289401`
- job: `106669379073`
- `steps=[]`
- `runner_id=0`

یعنی Runner قبل از اجرای Test تخصیص نگرفته/Job قبل از Stepها fail شده است.

نتیجه مجاز:

- نمی‌توان گفت pytest fail شده؛
- نمی‌توان گفت pytest pass شده؛
- branch تا اجرای trusted full suite نباید merge/release-ready اعلام شود.

### P0.3 Heavy/Master-2 plant-scope decision

Evidence فعلی:

- Source Traceability Rule تاریخی را A-specific ثبت کرده؛
- `plant.yaml` alias تاریخی `avoid_consecutive_on_A` دارد؛
- parts of exact v5/objective audit، Heavy-since-Master2 state را broader اعمال می‌کنند؛
- نقش Semi-heavy نیز بین wording تاریخی و implementation جدید دقیقاً یکسان نیست.

این مورد را نمی‌توان با حدس code-review resolve کرد. Plant Owner باید تأیید کند:

1. Scope فقط A است یا هر Mixer مجاز؟
2. Semi-heavy چه نقشی دارد؟

تا آن زمان Production Gate باید بسته بماند یا این metric از deployment decision scope formally exclude شود.

---

## P1 — correctness/performance enhancement

### P1.1 Validator / exact / heuristic parity matrix

Tiny crafted scenarios برای این contractها سه‌طرفه compare شوند:

- eligibility/emergency؛
- setup؛
- freeze؛
- shift tiers؛
- hard due؛
- service accounting؛
- Heavy rule بعد از plant confirmation.

### P1.2 Unscheduled reinsertion

Local/Pair Search عمدتاً scheduled incumbent را rearrange می‌کند. Neighborhoodی لازم است که در صورت آزادشدن ظرفیت، service-critical dropped work را دوباره وارد Schedule کند بدون بدترکردن Levelهای بالاتر.

### P1.3 Preemptive wall-clock deadline

Shared admission budget وجود دارد، ولی Local/LNS inner loop هنوز وسط Phase قطع نمی‌شود. برای SLA سخت باید Deadline به Neighborhood Loopها propagate شود.

### P1.4 Secondary-document sweep

Historical/secondary docs مثل:

- `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md`
- `OPTIMIZER_V2.md`
- synthetic historical reports
- presentation material

باید فقط برای stale wording sweep شوند؛ historical resultها نباید rewrite شوند، فقط scope/version label باید واضح بماند.

---

## P2 — production evidence/data

### P2.1 Re-benchmark current audited branch

بعد از Trusted Green Regression Run:

- small exact v5؛
- stress hierarchical hybrid؛
- base vs LNS؛
- disruption/freeze؛
- hard-due cases؛
- service-accounting edge cases بعد از guard removal

با Commit SHA/Environment/Proof Ledger rerun شوند.

### P2.2 Historical plant replay

حداقل 4–8 هفته داده واقعی:

- Demand/Due؛
- usable inventory + QC/Aging؛
- material readiness؛
- live downtime/calendar؛
- WIP/Baseline؛
- actual start/end/quantity؛
- planner override reason.

بدون این داده claim کارخانه‌ای درباره savings/service/runtime مجاز نیست.

### P2.3 Data gaps

- BOM/raw material؛
- QC/Hold/Expiry؛
- pallet/aging-floor؛
- labor/skill؛
- complete setup matrix؛
- calibrated overtime/emergency/surplus values.

---

# 3. مواردی که دیگر blocker مبهم نیستند

## Hard Due

برای release line فعلی قرارداد Exact-only authoritative شده است. Native Heuristic Hard Due optional future enhancement است، نه fallback پنهان.

## Route-safe surplus

Feature Route-safe Surplus وجود دارد؛ مسئله فعلی نبود Feature نیست، بلکه calibration و دو edge-domain service-accounting parity است.

## Exact hierarchical solver

MILP v5 وجود دارد. بحث فعلی Proof Semantics/Domain Parity/Runtime Evidence است، نه نبود exact hierarchical backend.

## CI

Infrastructure failure ثبت شده و دیگر نباید به‌عنوان test failure یا pass تعبیر شود.

---

# 4. قاعده ادامه‌کار

برای هر Fix بعدی:

1. authoritative source/config/code بررسی شود؛
2. bug یا contract با regression کوچک تعریف شود؛
3. Fix مستقل commit شود؛
4. regression مستقل/همراه commit شود؛
5. اگر semantics تغییر کرد docs authoritative sync شوند؛
6. هیچ `OPTIMAL`, `VALID`, `CI passed`, runtime یا benchmark claim بدون evidence همان commit نوشته نشود؛
7. rule کارخانه‌ای از code behavior استنتاج نشود؛ Plant Fact نیاز به source/owner دارد.

---

# 5. وضعیت فعلی برای merge

در این snapshot، branch از نظر input hardening، validator، status reporting، proof labeling، benchmark timing و hybrid runtime accounting نسبت به شروع audit بسیار سخت‌گیرانه‌تر شده است.

اما **merge/release-ready اعلام نمی‌شود** تا حداقل:

1. Native service-accounting parity P0 بسته یا deployment domain formally محدود شود؛
2. Full Regression Suite واقعاً روی Runner معتبر اجرا شود؛
3. Heavy/Master-2 scope برای deployment از Plant Owner resolve یا formally excluded شود.

تا آن زمان Fail-fast guardها باید باقی بمانند و خروجی در shadow/pilot decision-support scope بماند.
