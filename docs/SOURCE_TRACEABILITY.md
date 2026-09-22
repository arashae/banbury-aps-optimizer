# Source Traceability — current v2.5 line

این سند مشخص می‌کند هر rule از کجا آمده و در کجا پیاده‌سازی شده است. اصل مهم: **کد جدید به‌تنهایی plant fact جدید تولید نمی‌کند.** هرجا implementation از source قدیمی عمومی‌تر/سخت‌گیرانه‌تر شده، تفاوت باید صریح بماند تا factory sign-off بگیریم.

## 1. Traceability matrix

| Source / موضوع | تفسیر فعلی | محل implementation/config | وضعیت |
|---|---|---|---|
| Mixerهای A/B/C | machine set صریح | `plant.yaml: machines` | implemented |
| route چندمرحله‌ای | ordered product-stage route | `plant.yaml: routes`, `core.py` | implemented |
| route-stage coefficients | final-equivalent conversion | `route_stage_coefficients` | implemented؛ بعضی نسبت‌ها نیاز به plant sign-off |
| aging | lag بین stageها | compound `age_after_sec`, precedence | implemented |
| per-machine mix time | heterogeneous processing | `compounds.*.mix_sec` | implemented؛ بعضی fallbackها unresolved |
| Final روی A ممنوع | hard eligibility | `eligible_machines` | implemented |
| BHLVX فقط A | hard eligibility | `eligible_machines` | implemented |
| C normal/rework rules | machine eligibility policy | `c_normal_compounds`, `c_line_rework_compounds` | implemented |
| BINVX emergency روی C | explicit scenario switch | `allow_emergency_binvx_on_c` | implemented |
| line-rework emergency روی B | explicit scenario switch | `allow_emergency_line_rework_on_b` | implemented |
| priority max batch | hard upper lot-size cap | `max_batches_per_priority`, `lot_limit` | implemented |
| min/max batch per job | bounded adaptive lot sizing | `lot_sizing_policy`, `lot_sizing.py` | implemented as pre-scheduling exact partition; **not joint MILP** |
| touching capacity windows | continuous capacity when no priced extension tiers | `continuous_capacity_windows`, `preprocess.py` | implemented |
| downtime | subtraction from availability | `machine_downtime`, `effective_shifts` | implemented |
| 420/440/460/480 | optional extension tiers | `shift_extension_policy` | implemented; costs provisional |
| sequence cleaning/setup | transition capacity | `machine_duration`, `transition_setup` | implemented; matrix calibration pending |
| special Final spacing | precedence/separation | special final rules | implemented |
| shared intermediate inventory | deterministic priority/due allocation | scenario preparation + route generation | implemented policy, **not joint allocation optimization** |
| shared positive Final inventory | one physical stock pool credited once | `service_accounting.py`, exact v5, heuristic service priority, audit | **native parity implemented** |
| non-unit Final coefficient | final-equivalent conversion | same accounting path | **native parity implemented** |
| material/weighing readiness | release-time abstraction | `release_by_compound_sec` | implemented abstraction only |
| blocked material | hard unavailable compound | `blocked_compounds` | implemented |
| daily/end-of-day demand | current demand scope | `demand_by_product`, due fields | implemented; no explicit intra-day checkpoint model yet |
| baseline/freeze | committed work preservation | `baseline_schedule`, `freeze_until_sec`, `fixed_jobs` | implemented |
| in-progress partial WIP | running state with qty remaining | — | **not yet modeled explicitly** |
| line rework 30% | cap relative to mapped main compound state | `line_rework_daily_fraction` | implemented provisionally; source conflict unresolved |
| Heavy/Master-2 relief | stateful sequence policy | v3 exact/audit/search logic | implementation exists; **machine scope/semi-heavy semantics unresolved** |
| service-first lexicographic policy | shortage/fairness dominate lower KPIs | `objective_policy.py`, `milp_v5.py` | implemented; final policy order still needs planner sign-off |
| route-safe surplus | optional full-route production expansion | `production_utility_policy`, scenario preparation | implemented, but quantity universe is still pre-generated |
| exact hierarchical solve | staged exact MILPs | `milp_v5.py` | implemented |
| large-case hierarchical search | candidate portfolio + local/pair/LNS | `optimizer.py`, search modules | implemented |
| explicit hierarchical heuristic restart ranking | each restart evaluated by v3 key | `optimizer.py` | implemented in v2.5; legacy scalar no longer selects winner for hierarchical explicit heuristic |

## 2. Important source conflicts still open

موارد زیر plant/data decision هستند و با refactor کد حل نمی‌شوند:

- CIKUX/DIKUX priority cap: 20 یا 30؛
- routine Master scope روی B؛
- missing C-specific processing times برای بعضی line reworkها؛
- تفسیر دقیق BHLVX route ratios؛
- 30% rework rule در برابر مثال عددی ناسازگار؛
- daily GJKVW demand نامطمئن؛
- parent mapping برای ZITVW؛
- inter-batch gapهای دقیق؛
- هزینه واقعی extension tiers؛
- Heavy/Master-2 machine scope و semi-heavy semantics؛
- emergency routing limits/approval semantics در صورت وجود.

مرجع backlog:

`docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`

## 3. مواردی که قبلاً pending بودند ولی اکنون بسته شده‌اند

دو edge domain زیر دیگر نباید در docs به‌عنوان unsupported/guarded معرفی شوند:

1. **shared positive Final inventory across multiple demanded products**؛
2. **non-unit Final-stage route coefficient**.

اکنون generation/accounting، exact v5، heuristic service-critical logic و independent objective audit از تعریف final-equivalent مشترک استفاده می‌کنند. Regression tests مربوط نیز در repository وجود دارند.

این بند فقط به معنی parity نرم‌افزاری است؛ allocation موجودی مشترک هنوز joint optimization نیست.

## 4. تغییرات v2.5 که plant fact جدید نیستند

این‌ها تصمیم engineering/modeling هستند، نه ادعای جدید درباره کارخانه:

- exact staged lexicographic v5؛
- continuous merging of touching windows وقتی extension pricing خاموش است؛
- bounded adaptive lot partition قبل از solve؛
- policy-native restart ranking برای explicit hierarchical heuristic؛
- independent validation hardening؛
- runtime/capacity instrumentation.

برای تبدیل هرکدام به policy تولید، planner/process owner باید contract عملیاتی را تأیید کند.

## 5. Proposed next-model contract

برای redesign joint، پیش‌نویس فعلی پیشنهاد می‌کند واحد هویتی operation باشد، نه فقط compound:

`r = (product, stage)`

و quantity variable اصلی:

`Q[r,k,m]`

باشد؛ همراه activation/assignment، start/end، window و sequence variables. دلیل اصلی این است که compound مشترک به‌تنهایی provenance، due و route stage را حفظ نمی‌کند.

این فقط proposal جلسه است و هنوز implementation فعلی را جایگزین نکرده است. مرجع:

`docs/MODEL_FOUNDATION_DRAFT_FA.md`

## 6. Literature rule

Literature برای design context استفاده می‌شود، نه برای overwrite کردن ruleهای کارخانه. هر الگوریتم/مدل خارجی باید روی همان plant semantics و frozen scenarioها مقایسه شود.

مرجع: `docs/LITERATURE.md`.

## 7. Maintenance rule

برای اضافه/تغییر هر operational rule:

1. source/owner مشخص شود یا صریحاً engineering assumption نام‌گذاری شود؛
2. unit و domain ثبت شود؛
3. config/model change انجام شود؛
4. regression test اضافه شود؛
5. validator/audit parity بررسی شود؛
6. این فایل و `DATA_ISSUES.md`/backlog به‌روزرسانی شوند؛
7. اگر runtime را تغییر می‌دهد benchmark profile اضافه شود.

هیچ rule مهمی نباید فقط در conversation history یا comment کد باقی بماند.
