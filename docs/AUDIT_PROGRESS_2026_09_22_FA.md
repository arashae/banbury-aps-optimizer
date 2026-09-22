# وضعیت نهایی ممیزی و اصلاحات — ۲۲ سپتامبر ۲۰۲۶

این فایل ledger مهندسی branch `feature/hierarchical-v3-exact-v5` است. specificationهای authoritative همچنان این‌ها هستند:

1. `MODEL.md` / `MODEL_FA.md`
2. `OBJECTIVE_POLICY_V22.md`
3. `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`
4. `CONFIGURATION.md`
5. code + regression evidence

## جمع‌بندی وضعیت

در این branch، mismatch اصلی روش حل بسته شده است: `hierarchical_v3` یک backend دقیق staged MILP v5 دارد و مسیر بزرگ نیز policy-native است. validator، preflight، proof labeling، status semantics، budget reporting، benchmark timing و documentation contract نیز سخت‌گیرانه شده‌اند.

این branch هنوز به‌صورت خودکار «production released» تلقی نمی‌شود، چون دو gate بیرون از منطق solver باقی است: اجرای واقعی regression suite روی runner معتبر و تأیید ruleهای کارخانه‌ای unresolved. Domainهای service-accounting که native parity کامل ندارند نیز به‌صورت صریح Fail Fast می‌شوند، بنابراین silent wrong optimization نداریم.

---

# 1. موارد بسته‌شده

## 1.1 Exact hierarchical MILP v5

- 13 مرحله strict lexicographic برای `hierarchical_v3`؛
- هر stage فقط بعد از closure stage بالاتر باز می‌شود؛
- optimum stage قبلی با absolute tolerance fix می‌شود؛
- wall-clock budget بین stageها مشترک است؛
- `OPTIMAL_LEXICOGRAPHIC` فقط برای closure کامل exact؛
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED` فقط وقتی approximate closure واقعاً استفاده شده؛
- `LEXICOGRAPHIC_LIMIT_REACHED` برای incumbent معتبر ولی proof ناقص؛
- per-stage proof ledger ثبت می‌شود؛
- tardiness upper bound از latest feasible completion ساخته می‌شود و به horizon اشتباه clip نمی‌شود؛
- stageهای ذاتاً صفر `TRIVIAL_ZERO` هستند.

## 1.2 Policy-native large-instance search

- همه constructive candidateهای کامل با خود key v3 مقایسه می‌شوند؛
- relocation، cross-machine relocation، pair swap و LNS acceptance با همان policy key کار می‌کنند؛
- surplus lotها از service-critical route work جدا می‌شوند تا capacity-fill نتواند اول customer service را کنار بزند؛
- shared phase-admission budget برای candidate/local/pair/LNS ثبت می‌شود؛
- overrun فاز شروع‌شده صریح گزارش می‌شود.

## 1.3 Hard Due

قرارداد release-line فعلی authoritative است:

- Exact MILP hard due را hard feasibility constraint اعمال می‌کند؛
- `engine:auto` برای `hard_due_dates=true` مستقل از threshold به exact route می‌رود؛
- explicit heuristic/hybrid/local فعلاً fail-fast است؛
- soft tardiness هرگز جای hard due را نمی‌گیرد.

Native heuristic hard-due support یک enhancement آینده است، نه ambiguity فعلی.

## 1.4 Validator و preflight

Independent validator حالا malformed/non-finite row، duplicate/missing job، identity mismatch، duration/ready/due/tardiness، shift index، eligibility، lot limit، calendar/downtime، overlap/setup، release، precedence/aging/spacing و frozen identity/machine/start را بررسی می‌کند.

Preflight نیز typo/reference/range خراب، unknown machine/product/compound، coefficient خارج از route، fractional batch، non-finite control، malformed calendar/tier و config ناسازگار را قبل از solve رد می‌کند.

## 1.5 Scenario/capacity policy

- production cap واقعاً hard maximum است؛
- target surplus نمی‌تواند cap را بشکند؛
- zero-demand stock building بدون policy جدا رد می‌شود؛
- disabled utility واقعاً utility صفر دارد؛
- shift tiers باید regular zero-cost tier، extensionهای unique/increasing و costهای nondecreasing داشته باشند؛
- downtime قبل از lot generation normalize می‌شود تا exact/heuristic job universe یکسان باشد.

## 1.6 Service accounting audit

`service_accounting.py` و `objective_policy.py` اکنون:

- Final inventory allocation را از canonical generated job universe reconstruct می‌کنند؛
- Final output را به final-equivalent تبدیل می‌کنند؛
- direct/rework shortage را از canonical job quantity می‌خوانند؛
- shared Final stock را دوبار credit نمی‌کنند.

دو edge-domain هنوز solver-native نیستند:

1. positive usable Final inventory مشترک بین چند demanded product؛
2. Final-stage coefficient غیر `1.0`.

Public exact/heuristic solve در این دو حالت **Fail Fast** می‌کند، بنابراین جواب غلط silent تولید نمی‌شود. Native expansion در Issue #6 ثبت شده است.

## 1.7 Heavy/Master-2 rule scope

منابع تاریخی rule را A-specific توصیف می‌کنند، در حالی‌که implementation جدید state را broader per-mixer path محاسبه می‌کند. این یک Plant Fact است و نباید از code behavior استنتاج شود.

`weighing_policy_machines` دیگر نمی‌تواند silent no-op باشد: scope محدودِ unsupported صریحاً fail-fast می‌شود تا وقتی exact/audit/heuristic native scoped support پیدا کنند.

تأیید scope کارخانه در Issue #7 ثبت شده است.

## 1.8 Status و release semantics

- solver `INFEASIBLE/LIMIT/ERROR` با `VALIDATION_FAILED` mask نمی‌شود؛
- validator روی failed solve فقط diagnostic است؛
- policy key فقط برای incumbent موفق ساخته می‌شود؛
- `release_eligible = solver_success AND validator_valid`.

## 1.9 Benchmark/runtime semantics

- benchmark validator را دوباره اجرا نمی‌کند؛
- wall time یک `solve_auto(...)` کامل است؛
- resource/capacity benchmark ابزار و matrix مستقل دارد؛
- runtime بدون commit/hardware/profile/proof contract معتبر گزارش نمی‌شود؛
- legacy timingها historical anchor هستند، نه SLA فعلی.

---

# 2. Documentation sync

Authoritative docs با contract فعلی همگام شده‌اند:

- `README.md`
- `CHANGELOG.md`
- `docs/MODEL.md`
- `docs/MODEL_FA.md`
- `docs/OBJECTIVE_POLICY_V22.md`
- `docs/SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`
- `docs/CONFIGURATION.md`
- `docs/ARCHITECTURE.md`
- `docs/VALIDATION.md`
- `docs/OPERATIONS.md`
- `docs/BENCHMARKS.md`
- `docs/DATA_ISSUES.md`
- `docs/DATA_REQUIREMENTS_FA.md`
- `docs/DEPLOYMENT_CHECKLIST.md`
- `docs/DOCS_INDEX.md`
- `docs/SOURCE_TRACEABILITY.md`
- runtime/capacity benchmark documentation.

Historical documents و presentationها historical/explanatory هستند و authoritative current semantics را override نمی‌کنند.

---

# 3. External gates / tracked follow-up

## Issue #3 — GitHub Actions runner infrastructure

آخرین مشاهده روی head `8c7da8f02c1647bfa4c27cdd670d3500c9629714`:

- workflow run: `35708229353`
- job: `106682232336`
- conclusion: `failure`
- `steps=null`
- log URL موجود نیست.

پس runner قبل از checkout/install/pytest fail شده است. این نه pytest pass است نه pytest fail. Full suite باید روی runner معتبر واقعاً اجرا شود.

## Issue #6 — Native final-equivalent solver support

Guard فعلی correctness را حفظ می‌کند. برداشتن guard فقط بعد از Exact/Heuristic/Audit parity regression مجاز است.

## Issue #7 — Plant confirmation of Heavy/Master-2 scope

این مورد بدون Plant Owner قابل resolve منطقی نیست. تا تأیید، deployment باید scope فعلی را provisional بداند یا metric را از release decision formally exclude کند.

---

# 4. Merge / release interpretation

از نظر software correctness، edge-domainهای unsupported دیگر silent نیستند و fail-fast guard دارند. بنابراین نبود native support در Issue #6 یک **domain-expansion enhancement** است، نه یک unguarded wrong-answer bug.

برای merge به main حداقل باید یک trusted regression execution روی همان commit وجود داشته باشد. برای production deployment علاوه بر آن، Issue #7 و سایر P0 plant-data items باید resolve/sign-off شوند و historical/shadow replay انجام شود.

هیچ synthetic feasibility، small-instance proof یا hosted CI job بدون steps به‌تنهایی production release certificate نیست.
