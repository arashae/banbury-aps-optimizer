# وضعیت فعلی ممیزی و اصلاحات — ۲۲ سپتامبر ۲۰۲۶

این فایل **ledger وضعیت** پروژه است؛ نه ادعای Production Readiness و نه جایگزین specificationهای مدل. فهرست جامع مشکل‌ها در `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` و تصمیم‌های مدل بعدی در `MODEL_FOUNDATION_DRAFT_FA.md` / Issue #13 ثبت شده‌اند.

## تعریف Status

- **CLOSED**: اصلاح/قرارداد در کد یا مستندات فعلی بسته شده است.
- **MITIGATED**: رفتار unsafe فعلاً fail-fast/guard شده، ولی formulation نهایی هنوز باز است.
- **MEETING-BLOCKED**: قبل از تغییر مدل باید Sets / Indices / Parameters / Decision Variables قطعی شوند.
- **PLANT-BLOCKED**: بدون تأیید کارخانه نباید حدس زده شود.
- **INFRA-BLOCKED**: مانع CI/runner/evidence است.
- **OPEN**: کار مهندسی مستقل هنوز باقی است.

---

## 1. موارد CLOSED در این audit

### Solver / objective correctness

- **A01 — CLOSED:** explicit `engine: heuristic` در objective سلسله‌مراتبی دیگر winner بین restartها را با weighted scalar قدیمی انتخاب نمی‌کند. هر constructive candidate با کل `hierarchical_v3` مقایسه می‌شود.
- Exact MILP v5 برای `hierarchical_v3` staged lexicographic است و Stage پایین‌تر بعد از Stage اثبات‌نشده باز نمی‌شود.
- Exact/Approximate/Partial proof statusها از هم جدا هستند.
- Local/Cross-machine/Pair Swap/LNS در مسیر hierarchical با policy key ارزیابی می‌شوند.

### Customer-service accounting

- Shared positive Final inventory double-credit نمی‌شود.
- Final-stage coefficient غیر `1.0` در Exact v5، Heuristic service-priority و Independent Audit در واحد Final-equivalent یکسان است.
- Missing upstream دوباره به‌عنوان چند shortage مشتری شمرده نمی‌شود.

### Continuous calendar / lot generation

- touching/overlapping availability پس از downtime subtraction و در حالت بدون priced extension می‌تواند یک Capacity Block پیوسته باشد.
- positive gap و downtime bridge نمی‌شوند.
- bounded adaptive lot partitioning برای min/max batch قبل از scheduling وجود دارد.
- impossible bounded partition به‌صورت صریح fail می‌شود و undersized remainder ساخته نمی‌شود.

### Lot-policy hardening

- **M12 — CLOSED:** `lot_sizing_policy` اکنون public preflight ساختاری/دامنه‌ای دارد.
- `enabled` باید boolean واقعی باشد؛ truthy string پذیرفته نمی‌شود.
- unknown compound، fractional/non-positive bounds و effective `min > max` fail-fast می‌شوند.
- package-level exact `banbury_aps.solve(...)` نیز combined public preflight را دور نمی‌زند.
- **V01 — CLOSED:** independent validation rule صریح `lot_sizing_bounds` برای output quantity وجود دارد.

### Input / preparation / preprocessing hardening

- priced Shift Extension قبل از expansion، `enabled` واقعی، horizon مثبت، ترتیب chronological Shiftها، عدم overlap و ساختار `_regular_shifts` را validate می‌کند.
- Already-prepared scenario نیز regular calendar را دوباره validate می‌کند؛ mutation داخلی نمی‌تواند contract را دور بزند.
- preparation-sensitive flagهای `allow_unmet`، `continuous_capacity_windows`، `production_utility_policy.enabled` و `shift_extension_policy.enabled` strict boolean هستند؛ `"false"` دیگر True تعبیر نمی‌شود.
- falsey non-mapping policy مثل `[]` دیگر با الگوی `value or {}` بی‌صدا به mapping خالی تبدیل نمی‌شود.
- direct public preprocessing یعنی `effective_shifts(...)` و `normalized_scenario(...)` نیز همان boolean/structure contract را enforce می‌کنند.
- fractional/non-finite Shift یا Downtime دیگر قبل از preflight با `int(...)` truncate نمی‌شود؛ preprocessing آن را صریحاً رد می‌کند.
- `freeze_until_sec` قبل از materialize شدن Frozen Job باید finite، nonnegative و داخل horizon مثبت باشد.
- Baseline/Fixed rowهای malformed و baseline start غیر finite قبل از Freeze materialization رد می‌شوند.
- Priority/Due mapهایی که برای shared-inventory ordering استفاده می‌شوند قبل از sorting ساختاری و عددی validate می‌شوند، حتی در single-product case.
- regressionهای مستقل برای Calendar extension، Preparation Boolean/Structure و Direct Preprocessing اضافه شده‌اند.

### Documentation correctness

- README، Operations، Validation، Deployment، Source Traceability، Data Issues، Real-Day Protocol و roadmap با v2.5/v5 sync شده‌اند.
- `MODEL.md`، `MODEL_FA.md` و `CONFIGURATION.md` اکنون خط `v2.5.0-dev` و محدودیت واقعی fixed generated quantities را درست توضیح می‌دهند.
- `OPTIMIZER_V2.md` historical/superseded علامت‌گذاری شده است.
- `EXTENSION_CALENDAR_INPUT_CONTRACT.md` و `PREPARATION_BOOLEAN_CONTRACT.md` قراردادهای جدید قبل از preflight را ثبت می‌کنند.
- ارائه LaTeX عمداً تا freeze شدن foundation model نهایی نشده است.

---

## 2. موارد MITIGATED ولی حل نهایی نشده

### M04 — Surplus + shared intermediate inventory

ریسک: allocation preprocessing ممکن است shared intermediate کمیاب را به optional surplus بدهد قبل از اینکه Service همه Productها joint محافظت شود.

وضعیت فعلی:

- public preflight این ترکیب unsafe را fail-fast می‌کند؛
- regression مخصوص Guard اضافه شده است؛
- رفتار silently wrong مجاز نیست.

راه‌حل نهایی هنوز **M03/M04 joint inventory/material-flow allocation** است.

### Hard Due روی large heuristic

- قرارداد فعلی Exact-only است؛
- explicit heuristic/hybrid/local با `hard_due_dates:true` fail-fast می‌شوند؛
- `auto` exact را force می‌کند.

این safe contract است، اما برای Instance بزرگ و SLA سخت هنوز native hard-feasible heuristic/repair نداریم.

### Heavy/Master-2

Restricted scope configuration فعلاً fail-fast می‌شود تا Plant Fact نامشخص silently تفسیر نشود. راه‌حل نهایی به Issue #7 وابسته است.

---

## 3. MEETING-BLOCKED — P0های اصلی formulation

این موارد را نباید قبل از جلسه foundation با patchهای موضعی حل کنیم، چون تعریف Variable/Index روی همه آن‌ها اثر مستقیم دارد.

### M01/M02 — joint variable lot sizing + scheduling

فعلاً `q_j` در preprocessing تعیین می‌شود. پیشنهاد جلسه:

```text
Q[r,k,m]
```

به‌عنوان مقدار batch یک route-operation در priority-slot و mixer، همراه با activation/time/sequence variables.

### M03 — endogenous shared inventory allocation

Allocation فعلی deterministic preprocessing است. پیشنهاد: allocation/flow variable داخل مدل.

### M05/M06 — material flow و precedence semantics

باید مشخص شود downstream فقط بعد از تکمیل کل priority upstream قابل مصرف است یا partial/cumulative transfer مجاز است. بدون این تصمیم، formulation نهایی precedence نباید نوشته شود.

### S01/S02 — time-phased service

مدل فعلی عمدتاً end-of-day است. باید درباره checkpoint/order-level demand تصمیم گرفته شود.

### R01/R02/R03 — running WIP و persistent lot identity

مدل فعلی state کامل `qty_done/qty_remaining/remaining_time` و شناسه lot پایدار مستقل از generated partition ندارد.

### C01/C03 — continuous capacity + overtime pricing

Priced shift extension فعلاً nominal boundary را نگه می‌دارد. Usage-based overtime روی capacity کاملاً پیوسته نیازمند قرارداد جدید است.

---

## 4. OPEN — Solver / engineering مستقل از foundation

### A02/A03 — deadline semantics

Hybrid فعلاً shared **phase-admission** wall budget دارد. Phase شروع‌شده اتمیک تمام می‌شود و ممکن است overrun ایجاد کند. Low-level heuristic نیز hard preemptive deadline داخل یک restart ندارد.

Target:

- shared monotonic deadline؛
- deadline check بین restart/candidate evaluationها؛
- Local/Pair/LNS deadline-aware؛
- ثبت atomic-overrun دقیق؛
- در صورت نیاز SLA سخت، process boundary قابل terminate.

### A04/A05/A06 — exact runtime / auto-router calibration

هنوز runtime model قابل اتکای hardware-specific برای exact v5 نداریم. job/arc threshold فعلی engineering heuristic است، نه SLA calibrated predictor.

### A08 — infeasibility diagnosis

IIS/conflict-style diagnosis برای توضیح اینکه دقیقاً کدام ruleها infeasibility ساخته‌اند، هنوز وجود ندارد.

### Benchmark evidence

Runtime/capacity tooling وجود دارد، ولی برای current v5 اعداد معتبر فقط بعد از اجرای واقعی روی Commit و Hardware مشخص قابل ادعا هستند.

---

## 5. PLANT-BLOCKED — مواردی که نباید حدس زده شوند

حداقل این موارد باید owner/source/sign-off بگیرند:

- D01: cap واقعی CIKUX/DIKUX = 20 یا 30؛
- D02: دامنه routine Master روی B؛
- D03: processing time واقعی Line Rework روی C؛
- D04: interpretation دقیق BHLVX ratios؛
- D05: قاعده 30% Rework در برابر مثال 20/60؛
- D06: GJKVW demand معتبر؛
- D07: parent mapping برای ZITVW؛
- D08: Heavy/Master-2 scope و نقش semi-heavy؛
- D09: emergency routing limit/approval/scope؛
- D10: contamination soft penalty یا hard prohibition؛
- inter-batch gap واقعی؛
- setup/cleaning transition matrix کامل؛
- overtime/extension cost calibration.

---

## 6. INFRA-BLOCKED — CI / trusted tests

### Issue #3

GitHub Actions در observed runهای اخیر قبل از اجرای Step با این الگو fail شده است:

```text
steps=[]
runner_id=0
```

نتیجه:

- این **pytest failure نیست**؛
- این **pytest pass هم نیست**؛
- تغییرات اخیر regression test دارند ولی تا اجرای واقعی نباید pass claim شود.

Production Gate نیازمند اجرای Full Suite روی Runner معتبر و ثبت Commit/Environment است.

---

## 7. Foundation meeting pack آماده است

برای جلسه‌ای که باید Sets / Indices / Parameters / Decision Variables را freeze کند، این فایل‌ها آماده‌اند:

- `MODEL_FOUNDATION_DRAFT_FA.md`
- `MODEL_FOUNDATION_MEETING_CHEATSHEET_FA.md`
- `MODEL_FOUNDATION_DECISION_SHEET_FA.md`
- Issue #13: `Freeze next joint model foundation: quantity, inventory, flow and WIP`

پیشنهاد مرکزی فعلی:

- identity مدل: route-operation `r=(product,stage)`، نه compound تنها؛
- priority slot: `k`؛
- mixer: `m`؛
- quantity decision: `Q[r,k,m]`؛
- activation/assignment: binary `X`؛
- start/end: `S/E`؛
- window/sequence variables جدا برای منطق زمانی و Setup.

دلیل جدا نگه داشتن `X/S/E/sequence` این است که «تعداد batch» به‌تنهایی نمی‌تواند fixed cost، assignment exclusivity، timing و immediate-predecessor setup را مدل کند.

---

## 8. ترتیب پیشنهادی ادامه کار

1. در جلسه، foundation را freeze کنید.
2. M01/M02: joint lot sizing + scheduling.
3. M03/M04/M05/M06: joint inventory/material flow + precedence.
4. S01/S02: service checkpoints.
5. R01–R03: WIP/persistent identity.
6. بعد از تثبیت feasibility model، Objective hierarchy را دوباره freeze کنید.
7. Exact/heuristic/validator parity را برای formulation جدید بازسازی کنید.
8. Runtime benchmark روی سخت‌افزار هدف اجرا کنید.
9. Historical replay و Shadow Planning.

## نتیجه فعلی

مدل فعلی نسبت به نسخه‌های قبلی بسیار harden شده و چند bug/contract gap مهم بسته شده‌اند، اما **مدل نهایی هنوز freeze نشده است**. مهم‌ترین P0های باقیمانده دیگر patchهای کوچک نیستند؛ آن‌ها به تعریف بنیادین quantity/route/flow/WIP وابسته‌اند. بنابراین Production Certificate یا ادعای «همه مشکلات مدل حل شده» در این مرحله درست نیست.