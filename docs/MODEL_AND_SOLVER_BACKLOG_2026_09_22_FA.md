# Backlog جامع ایرادها و شکاف‌های Banbury APS — 2026-09-22

این سند فهرست کاری برای اصلاح مرحله‌به‌مرحله مدل است. موارد به چهار نوع تفکیک شده‌اند:

- **BUG**: رفتار فعلی می‌تواند با semantics اعلام‌شده ناسازگار باشد.
- **MODEL**: محدودیت/تصمیم مهم هنوز داخل مدل نیست.
- **DATA/POLICY**: بدون تأیید کارخانه نمی‌توان نسخه نهایی را درست تعریف کرد.
- **ENG/DOC**: solver، validation، benchmark، CI یا مستندات.

اولویت‌ها:

- **P0**: قبل از ادعای production/shadow جدی باید بسته شود.
- **P1**: برای کیفیت صنعتی/مقیاس/پایداری مهم است.
- **P2**: توسعه بعدی یا بهبود پژوهشی.

---

## A. هسته مدل، lot sizing و flow

| ID | Priority | Type | مسئله | اقدام پیشنهادی |
|---|---|---|---|---|
| M01 | P0 | MODEL | lot size قبل از scheduling تعیین می‌شود؛ joint نیست | مهاجرت به `Q[r,k,m] + X + S/E` |
| M02 | P0 | MODEL | fixed partition می‌تواند false infeasibility بسازد | variable lot-size slots داخل مدل |
| M03 | P0 | MODEL | shared inventory allocation قبل از solve و deterministic است | endogenous allocation variables |
| M04 | P0 | BUG/MODEL | surplus target قبل از route generation بزرگ می‌شود؛ shared inventory ممکن است به ظرفیت-fill/surplus تخصیص یابد قبل از اینکه service همه محصولات محافظت شود | حداقل دو-pass service-first inventory reservation؛ مقصد نهایی joint allocation |
| M05 | P0 | MODEL | route presence عمدتاً `downstream => upstream` است؛ optional upstream می‌تواند بدون downstream نهایی تولید شود | material/route flow conservation یا upper linkage برای orphan work |
| M06 | P0 | MODEL | precedence بر overlap lot intervals بنا شده و اگر downstream با چند upstream overlap کند، کل downstream تا تکمیل همه upstreamها صبر می‌کند | تعیین semantics واقعی material transfer؛ در صورت مجاز بودن مصرف تدریجی، flow/cumulative precedence |
| M07 | P1 | MODEL | aging از پایان کل priority حساب می‌شود؛ batchهای ابتدایی داخل priority زودتر age نمی‌شوند | تأیید plant rule؛ در صورت نیاز sublot/batch-availability model |
| M08 | P1 | MODEL | rounding `ceil` در stage coefficients می‌تواند در چند stage انباشت شود | conservation/rounding audit و تعریف واحد دقیق coefficient |
| M09 | P1 | MODEL | zero-demand make-to-stock با production utility پشتیبانی نمی‌شود | stock-building demand class/target مستقل |
| M10 | P1 | MODEL | surplus route lots از قبل تا cap ساخته می‌شوند و model size را زیاد می‌کنند | variable quantity/activation به‌جای expanded fixed universe |
| M11 | P1 | MODEL | min/max lot فعلی global per compound است؛ machine-dependent limits مستقیم مدل نشده | `L_r/m`, `U_r/m` در صورت نیاز کارخانه |
| M12 | P1 | ENG | preflight برای `lot_sizing_policy` جدید کامل نیست؛ خطاها غالباً هنگام generation کشف می‌شوند | structural/domain validation + tests |

---

## B. زمان، تقاضا و service

| ID | Priority | Type | مسئله | اقدام پیشنهادی |
|---|---|---|---|---|
| S01 | P0 | MODEL | demand عمدتاً end-of-day است | cumulative `D[p,h]` و checkpointهای زمانی |
| S02 | P0 | MODEL | shortage quantity-based است؛ تحویل دیرهنگام در stage اول shortage به‌صورت time-phased منعکس نمی‌شود | on-time service constraints/shortage by checkpoint |
| S03 | P0 | POLICY | production utility قبل از tardiness در hierarchy است | بعد از جلسه objective order بازبینی شود |
| S04 | P1 | MODEL | fairness فقط `max shortage/demand` است | service class / criticality / downstream-starvation گزینه‌های قابل کالیبراسیون |
| S05 | P1 | MODEL | direct/rework داخل fairness محصولی قرار نمی‌گیرند | تعریف service class یا fairness domain برای requirementهای مستقل |
| S06 | P1 | MODEL | due date یک timestamp محصولی است، سفارش/lot/customer-level نیست | demand-order/checkpoint entity در صورت وجود داده |
| S07 | P1 | POLICY | hard due فقط exact path دارد | feasibility-preserving heuristic/repair برای instance بزرگ |
| S08 | P1 | MODEL | shelf-life/max-wait/expiry بعد از aging مدل نشده | max-lag/expiry constraints در صورت نیاز |

---

## C. Calendar / shift / overtime

| ID | Priority | Type | مسئله | اقدام پیشنهادی |
|---|---|---|---|---|
| C01 | P0/P1 | MODEL | continuous windows هنگام extension tier عمداً دوباره با nominal boundaries شکسته می‌شوند | usage-based overtime روی calendar پیوسته |
| C02 | P1 | POLICY | هزینه 440/460/480 placeholder و تأییدنشده است | calibration با production/planner |
| C03 | P1 | MODEL | extension ownership بر nominal shift است، نه مصرف پیوسته capacity | redesign tier accounting |
| C04 | P1 | DATA | inter-batch gap عمدتاً صفر/ناقص است | time study واقعی |
| C05 | P1 | DATA | setup/cleaning matrix کامل plant-confirmed نیست | transition matrix authoritative |
| C06 | P2 | MODEL | processing times deterministic و ثابت‌اند | robust buffers/scenarios بعد از تثبیت deterministic core |

---

## D. Replanning / WIP / state

| ID | Priority | Type | مسئله | اقدام پیشنهادی |
|---|---|---|---|---|
| R01 | P0 | MODEL | in-progress job با `qty_done/qty_remaining/remaining_time` state ندارد | explicit WIP/in-progress state |
| R02 | P0 | MODEL | frozen job identity به generated job ID وابسته است | persistent lot identity / reconciliation layer |
| R03 | P0 | MODEL | تغییر demand یا lot-sizing می‌تواند تعداد lot و IDها را عوض کند | stable IDs + baseline matching by provenance/quantity |
| R04 | P1 | MODEL | completed work و produced WIP باید به inventory state تبدیل شوند، نه صرفاً schedule history | event/state transition accounting |
| R05 | P1 | MODEL | planner override reason/state در solve contract وارد نیست | override ledger + lock/soft preference semantics |
| R06 | P1 | MODEL | freeze فقط start-based baseline selection دارد؛ commit statusهای مختلف یکسان دیده می‌شوند | explicit committed/running/completed/flexible status |

---

## E. منابع واقعی کارخانه که هنوز explicit نیستند

| ID | Priority | Type | مسئله | اقدام پیشنهادی |
|---|---|---|---|---|
| F01 | P0/P1 | MODEL | weighing capacity فقط release-time abstraction است | cumulative/resource capacity |
| F02 | P1 | MODEL | aging floor / pallet / bin capacity مدل نشده | renewable/storage resource constraints |
| F03 | P1 | MODEL | QC capacity/status transition explicit نیست | QC release/state if operationally binding |
| F04 | P1 | MODEL | operator/crew/skill capacity مدل نشده | labor resource calendars |
| F05 | P1 | MODEL | raw material/BOM consumption مدل نشده | BOM/inventory balance if shortages matter |
| F06 | P1 | MODEL | storage reservation / expiry / hold states explicit نیست | lot-level inventory states |
| F07 | P2 | MODEL | energy/power peaks مدل نشده | optional energy resource/cost |

---

## F. Plant facts / unresolved policies

| ID | Priority | Type | مسئله |
|---|---|---|---|
| D01 | P0 | DATA | CIKUX/DIKUX cap = 20 یا 30؟ |
| D02 | P0 | DATA | scope دقیق routine Master روی B |
| D03 | P0 | DATA | C-specific line-rework processing times ناقص؛ fallback وجود دارد |
| D04 | P0 | DATA | BHLVX ratios / interpretation نیاز به sign-off |
| D05 | P0 | DATA | line rework 30% rule با مثال منبع ناسازگار است |
| D06 | P0 | DATA | GJKVW demand در داده منبع نامطمئن/ناقص |
| D07 | P0 | DATA | parent mapping برای ZITVW نامشخص |
| D08 | P0 | POLICY | Heavy/Master-2 scope: A-only یا global؟ semi-heavy دقیقاً چگونه؟ |
| D09 | P1 | POLICY | emergency eligibility علاوه بر enable/disable آیا limit/approval/shift scope دارد؟ |
| D10 | P1 | POLICY | contamination metric penalty است یا برخی transitionها باید hard forbidden باشند؟ |

---

## G. Objective semantics

| ID | Priority | Type | مسئله | اقدام پیشنهادی |
|---|---|---|---|---|
| O01 | P0 | POLICY | ترتیب 13 stage هنوز plant-approved نیست | جلسه مستقل objective بعد از variable freeze |
| O02 | P0 | POLICY | surplus utility coefficients/targets provisional هستند | calibration/decision |
| O03 | P1 | POLICY | shortage fairness definition نهایی نیست | مقایسه max-ratio / weighted / service-class |
| O04 | P1 | MODEL | baseline stability فقط machine changes + absolute start deviation است | add cancellation/order/crew disruption if needed |
| O05 | P1 | POLICY | setup/makespan order نسبت به stability ممکن است policy-dependent باشد | planner sign-off |
| O06 | P1 | MODEL | upstream orphan production penalty مستقل وجود ندارد | flow conservation بهتر از penalty |

---

## H. Solver / search / scalability

| ID | Priority | Type | مسئله | اقدام پیشنهادی |
|---|---|---|---|---|
| A01 | P0 | BUG | explicit `engine: heuristic` با hierarchical mode داخل multi-restart low-level هنوز بهترین restart را با weighted scalar legacy انتخاب می‌کند | route hierarchical heuristic through per-restart v3 portfolio |
| A02 | P1 | ENG | cooperative deadline در hierarchy/LNS اجرا شده، اما hard process kill ندارد | process isolation/cancellation boundary + SLA benchmark |
| A03 | Closed (v2.5-dev) | ENG | constructive restart و policy neighborhoods shared monotonic deadline را می‌گیرند؛ unit اتمیک شروع‌شده کامل می‌شود و initial audit پس از setup دوباره gate می‌شود | regressions cover expiry, one atomic evaluation, incumbent preservation, overrun and no-deadline determinism; await trusted full suite |
| A04 | P1 | ENG | exact v5 تا 13 MILP پشت سر هم حل می‌کند و warm start رسمی ندارد | benchmark + possible backend/CP-SAT/Gurobi path or stage consolidation |
| A05 | P1 | ENG | auto-router thresholds (`jobs/arcs`) empirically calibrated نیستند | hardware-specific runtime model |
| A06 | P1 | ENG | complexity estimate قبل از exact pruning است و runtime predictor ضعیفی است | include windows, kept arcs, binary estimate |
| A07 | P1 | ENG | hard-due large case auto را مجبور به exact می‌کند حتی اگر SLA شکسته شود | hard-feasible constructive/repair path |
| A08 | P1 | ENG | infeasible case IIS/conflict diagnosis ندارد | diagnostic relaxation/IIS-like report |
| A09 | P1 | ENG | neighborhoodها محدودند و guarantee برای escape ندارند | richer LNS/destroy-repair / decomposition |
| A10 | P2 | ENG | exact solver از heuristic incumbent به‌عنوان MIP start استفاده نمی‌کند | backend support / warm-start integration |
| A11 | P2 | ENG | rolling-horizon decomposition برای large exact وجود ندارد | decomposition after model contract freeze |
| A12 | P2 | ENG | uncertainty/stochastic scenarios داخل solve نیست | robust/stochastic layer later |

---

## I. Validator / correctness contract

| ID | Priority | Type | مسئله | اقدام پیشنهادی |
|---|---|---|---|---|
| V01 | P0 | ENG | validator lot sizing جدید فقط max legacy را مستقیم چک می‌کند؛ min/max policy عملاً با regenerated identity پوشش داده می‌شود ولی rule مستقل شفاف ندارد | explicit lot-bound validation |
| V02 | P0 | ENG | validator flow conservation/orphan optional upstream را rule مستقل نمی‌سنجد | add material-flow validation after model change |
| V03 | P1 | ENG | validator resource capacities جدید هنوز وجود ندارند | هر resource همراه independent check |
| V04 | P1 | ENG | policy audit و solver باید بعد از هر redesign parity test داشته باشند | exact-vs-audit regression matrix |
| V05 | P1 | ENG | service fallback helper بدون canonical job universe برای shared Final safe نیست | محدودکردن/هشدار صریح API standalone |

---

## J. Benchmark / evidence / production readiness

| ID | Priority | Type | مسئله |
|---|---|---|---|
| B01 | P0 | ENG | current main full pytest روی trusted runner ثبت نشده |
| B02 | P0 | ENG | GitHub Actions قبل از runner/steps خراب است |
| B03 | P0 | EVIDENCE | 4–8 هفته historical replay واقعی نداریم |
| B04 | P0 | EVIDENCE | current v5 runtime/RAM/CPU benchmark روی commit فعلی اجرا نشده |
| B05 | P1 | EVIDENCE | lot-sizing/continuous-window redesign در runtime matrix هنوز workload اختصاصی ندارد |
| B06 | P1 | EVIDENCE | sensitivity به min/max lot، checkpoint demand و WIP state benchmark نشده |
| B07 | P1 | EVIDENCE | planner override / manual baseline comparison واقعی نداریم |
| B08 | P1 | EVIDENCE | SLA سخت برای initial plan/replan هنوز عدد plant-approved ندارد |

---

## K. Documentation debt / version drift

| ID | Priority | Type | مسئله |
|---|---|---|---|
| DOC01 | P0 | DOC | `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` هنوز hierarchical_v2/v4-era است |
| DOC02 | P0 | DOC | `OPERATIONS.md` هنوز service-accounting guard قدیمی را توضیح می‌دهد که در main جدید حل شده |
| DOC03 | P0 | DOC | `SOURCE_TRACEABILITY.md` همان edge domainها را pending اعلام می‌کند در حالی که native parity merge شده |
| DOC04 | P0 | DOC | `DATA_ISSUES.md` شامل موارد resolved قدیمی است و باید status ledger شود |
| DOC05 | P1 | DOC | `README.md` و بعضی docs header هنوز `v2.4.2-dev` هستند در حالی که docs index/changelog خط `2.5.0-dev` دارد |
| DOC06 | P0/P1 | DOC | ارائه LaTeX اصلی continuous windows + bounded adaptive lot sizing جدید را ندارد |
| DOC07 | P1 | DOC | `OPTIMIZER_V2.md` تاریخی است ولی به اندازه کافی archive/legacy برچسب نخورده و با v5 قاطی می‌شود |
| DOC08 | P1 | DOC | `SIMULATOR_AGENT_ROADMAP_FA.md` هنوز hierarchical_v2 را objective مرجع می‌نامد |
| DOC09 | P1 | DOC | presentation/pdf علمی باید بعد از freeze مدل دوباره sync شود |

---

# ترتیب اجرایی پیشنهادی

## Wave 0 — Freeze زبان مدل برای جلسه

1. `MODEL_FOUNDATION_DRAFT_FA.md` review؛
2. تصمیم درباره `Q[r,k,m]` و slot semantics؛
3. تصمیم درباره joint shared inventory؛
4. ثبت تصمیم‌ها به‌صورت ADR/model contract.

## Wave 1 — correctness مستقل از redesign بزرگ

1. A01 hierarchical explicit heuristic dispatch؛
2. M12/V01 lot-sizing preflight/validation؛
3. documentation driftهای DOC01–DOC08؛
4. تست‌های regression متناظر.

## Wave 2 — redesign P0 مدل

1. M01/M02 variable lot sizing داخل model؛
2. M03/M04 shared inventory joint/service-first؛
3. M05/M06 material flow / route conservation؛
4. S01/S02 time-phased service؛
5. R01–R03 WIP + persistent lot identity.

## Wave 3 — resources/policies

F01–F06 + D01–D10 بر اساس داده کارخانه.

## Wave 4 — objective

بعد از freeze variables و constraints: O01–O05.

## Wave 5 — solver scale + real evidence

A02–A12، سپس B01–B08.

---

# Definition of Done هر مورد

هیچ موردی فقط با تغییر کد «حل‌شده» محسوب نمی‌شود. برای بستن یک ID باید حداقل:

1. semantics مکتوب؛
2. implementation یا تصمیم رسمی عدم‌پیاده‌سازی؛
3. regression test؛
4. validator/audit parity در صورت مرتبط بودن؛
5. docs/config update؛
6. benchmark در صورت اثر روی runtime؛
7. commit/PR قابل ردیابی.
