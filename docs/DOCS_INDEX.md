# Documentation Map — stable v3 + reviewed executable v4 + target vNext

این فایل entry point مستندات repository است. قبل از هر ادعا مشخص کنید درباره کدام لایه صحبت می‌کنید:

1. **stable runtime / hierarchical_v3**؛
2. **reviewed executable runtime / hierarchical_v4 search**؛
3. **exact-v6 checkpoint groundwork**؛
4. **target vNext joint formulation** با `Q[r,k,m]`.

## Stable runtime semantic line

```text
2.5.0-dev
objective: hierarchical_v3
exact operational solver: staged MILP v5
large soft-due solver: policy-native heuristic/hybrid portfolio
legacy comparator: weighted MILP
```

## Reviewed executable v4 line — 2026-09-25

```text
objective: hierarchical_v4
runtime: constructive multi-candidate + native relocation search
service horizon: separate from planning/look-ahead horizon
late service ranking: exact continuous shortage area in batch-seconds
setup: optional transition matrix native in construction/local search + independently validated
weighing release: heavy Master1 only when incomplete
shift labels/modes: reporting metadata separated from effective capacity
exact v4 proof: not implemented / fail-fast
```

مرجع اجرایی اصلی این لایه:

`V4_RUNTIME_FA.md`

CLI:

```text
../optimizer_v4.py
```

نمونه input:

```text
../examples/scenario_v4_recovery.yaml
```

## Exact-v6 checkpoint groundwork

```text
code: ../banbury_aps/checkpoint_milp.py
design: MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md
B[i,h]: Final usable by checkpoint h
service stage: exact-by-checkpoint
continuous recovery proof: not yet claimed
```

Phase A اکنون فقط design نیست؛ reusable Builder constraints برای completion/shortage/fairness/recovery bounds وجود دارد. هنوز full scheduling MILP v6 ساخته نشده است.

## Target vNext joint-formulation line

```text
identity: r=(product,stage)
primary target quantity: Q[r,k,m]
route topology: explicit sparse A^R
material flow: F[i,j] / G[i,j]
shared inventory allocation: endogenous target
pair-specific Big-M
shift: reporting interval unless shift-mode selection is delegated to APS
```

این target هنوز جای generated-job runtime فعلی را نگرفته است.

## مهم‌ترین سندها برای review فعلی

| سؤال | سند |
|---|---|
| runtime v4 الان دقیقاً چه چیزی اجرا می‌کند؟ | `V4_RUNTIME_FA.md` |
| exact-v6 checkpoint block چیست؟ | `MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md` |
| semantics دقیق late recovery چیست؟ | `RECOVERY_OBJECTIVE_V4_FA.md` |
| foundation هدف چیست؟ | `MODEL_FOUNDATION_DRAFT_FA.md` |
| محدودیت‌های هدف چطور نوشته شده‌اند؟ | `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` |
| بازخورد جلسه به کدام اصلاح وصل شده؟ | `MEETING_FOLLOWUP_2026_09_25_FA.md` |
| تصمیم‌ها و evidence تست چیست؟ | `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md` |
| decision matrix چیست؟ | `MODEL_FOUNDATION_DECISION_SHEET_FA.md` |
| backlog کامل چیست؟ | `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` |

## Authority order — stable runtime v3

برای ادعای «الان در stable solver پیاده شده»:

1. current v3 code؛
2. `MODEL.md` / `MODEL_FA.md`؛
3. `CONTINUOUS_WINDOWS_AND_LOT_SIZING.md`؛
4. `OBJECTIVE_POLICY_V22.md`؛
5. `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`؛
6. `CONFIGURATION.md` / `scenario_template.yaml`؛
7. `VALIDATION.md`.

## Authority order — executable v4

برای رفتار runtime جدید:

1. current code in `v4_scenario.py`, `heuristic_v4.py`, `local_search_v4.py`, `v4_runtime.py`, `v4_policy_runtime.py`؛
2. `V4_RUNTIME_FA.md`؛
3. `RECOVERY_OBJECTIVE_V4_FA.md`؛
4. `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md`.

اگر سند قدیمی بگوید transition matrix فقط post-validation است، current v4 code و `V4_RUNTIME_FA.md` authoritative هستند: matrix اکنون داخل gap insertion و local reconstruction native است و بعداً مستقل revalidate می‌شود.

## Authority order — exact-v6 checkpoint work

1. `banbury_aps/checkpoint_milp.py` برای constraints اجرایی Phase A؛
2. `MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md` برای naming/proof boundary؛
3. `RECOVERY_OBJECTIVE_V4_FA.md` برای semantic reference پیوسته؛
4. parity tests بین checkpoint model و audit مستقل.

`exact checkpoint` را تا زمان اثبات equivalence با `exact continuous recovery` یکی ندانید.

## Authority order — target vNext formulation

برای معماری migration بعدی:

1. `RECOVERY_OBJECTIVE_V4_FA.md` برای late-recovery semantics؛
2. `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`؛
3. `MODEL_FOUNDATION_DRAFT_FA.md`؛
4. `MODEL_FOUNDATION_DECISION_SHEET_FA.md`؛
5. `MEETING_FOLLOWUP_2026_09_25_FA.md`؛
6. `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`.

اگر constraint draft recovery را با checkpoint sum نشان دهد، آن بخش linearization/report approximation است؛ semantics audit/ranking فعلی continuous و event-based است.

## Quick navigation

| Topic | Current document |
|---|---|
| Stable implemented v3 model | `MODEL.md`, `MODEL_FA.md` |
| Executable reviewed v4 runtime | `V4_RUNTIME_FA.md` |
| Exact-v6 checkpoint design | `MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md` |
| Exact recovery v4 semantics | `RECOVERY_OBJECTIVE_V4_FA.md` |
| Target next-model foundation | `MODEL_FOUNDATION_DRAFT_FA.md` |
| Target next constraints | `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` |
| Review/test report | `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md` |
| Comprehensive backlog | `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` |
| Continuous windows / lot sizing | `CONTINUOUS_WINDOWS_AND_LOT_SIZING.md`, `CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md` |
| Stable objective | `OBJECTIVE_POLICY_V22.md` |
| Solver portfolio | `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md` |
| Architecture | `ARCHITECTURE.md` |
| Config | `CONFIGURATION.md`, `scenario_template.yaml` |
| Source traceability | `SOURCE_TRACEABILITY.md` |
| Data issues | `DATA_ISSUES.md` |
| Data requirements | `DATA_REQUIREMENTS_FA.md` |
| Operations | `OPERATIONS.md` |
| Validation | `VALIDATION.md` |
| Deployment gates | `DEPLOYMENT_CHECKLIST.md` |
| Real-day protocol | `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` |
| Runtime/capacity | `RUNTIME_CAPACITY_BENCHMARK_FA.md` |
| Benchmarks | `BENCHMARKS.md` |
| Synthetic suite | `SYNTHETIC_BACKTESTING.md`, `SYNTHETIC_BACKTESTING_FA.md` |
| Simulator/agent roadmap | `SIMULATOR_AGENT_ROADMAP_FA.md` |
| Literature | `LITERATURE.md` |
| Historical v2.2 doc | `OPTIMIZER_V2.md` — superseded |
| Changelog | `../CHANGELOG.md` |
| Presentation | `presentations/banbury_aps_mathematical_model.pdf` |

## Executable v4 code map

- `banbury_aps/v4_scenario.py` — authoritative v4 input preparation: horizons, due defaults, weighing release, setup matrix validation؛
- `banbury_aps/heuristic_v4.py` — native v4 constructive scheduler with pairwise transition setup in gap insertion؛
- `banbury_aps/local_search_v4.py` — native relocation/cross-machine search with full v4 feasibility reconstruction and policy acceptance؛
- `banbury_aps/v4_policy_runtime.py` — setup matrix lookup/audit, hard sequence validation and v4 policy wrapper؛
- `banbury_aps/objective_policy_v4.py` — service-horizon + exact continuous recovery-area audit + H_plan usability for utility؛
- `banbury_aps/service_accounting.py` — checkpoint-aware Final accounting؛
- `banbury_aps/v4_reporting.py` — shift label/mode mapping مستقل از capacity windows؛
- `banbury_aps/v4_runtime.py` — multi-candidate portfolio, optional local phase, v4 ranking, validation and KPI boundary؛
- `optimizer_v4.py` — standalone v4 CLI.

## Exact-v6 code map

- `banbury_aps/checkpoint_milp.py` — Phase-A checkpoint completion/service/fairness/recovery expressions؛
- `tests/test_checkpoint_milp.py` — EOD boundary/aging/direct-rework tests؛
- `tests/test_checkpoint_milp_parity.py` — parity با audit مستقل v4؛
- `MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md` — staged rollout و proof naming.

## Target-model helper map

- `banbury_aps/model_vnext.py` — horizon, route graph, coefficient, setup fallback parity, stage-specific weighing release, shift overlap and Big-M helpers؛
- `docs/MODEL_FOUNDATION_DRAFT_FA.md`؛
- `docs/MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`.

## Current caveats

- generated lot sizes هنوز قبل از scheduling تعیین می‌شوند؛
- shared inventory allocation هنوز preprocessing است؛
- full exact v4/v6 scheduling solver وجود ندارد و exact API برای v4 fail-fast می‌کند؛
- native v4 pair-swap/LNS/matheuristic repair هنوز وجود ندارد؛
- complete running-WIP state هنوز کامل نیست؛
- weighing در v4 فعلاً release-time abstraction است، نه explicit resource capacity؛
- pallet/QC/operator/raw-material capacities explicit نیستند؛
- چند rule/data plant-confirmed نیستند؛
- historical replay و real-factory SLA هنوز gate باز هستند.

## Test map

- `tests/test_model_vnext_contract.py`؛
- `tests/test_objective_policy_v4.py`؛
- `tests/test_service_accounting.py`؛
- `tests/test_v4_runtime.py`؛
- `tests/test_v4_transition_setup.py`؛
- `tests/test_heuristic_v4_setup_insertion.py`؛
- `tests/test_local_search_v4.py`؛
- `tests/test_v4_api_dispatch.py`؛
- `tests/test_v4_exact_boundary.py`؛
- `tests/test_checkpoint_milp.py`؛
- `tests/test_checkpoint_milp_parity.py`.

## Recommended reading order — جلسه مدل

1. `V4_RUNTIME_FA.md`
2. `MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md`
3. `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md`
4. `RECOVERY_OBJECTIVE_V4_FA.md`
5. `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`
6. `MODEL_FOUNDATION_DRAFT_FA.md`
7. `MODEL_FOUNDATION_DECISION_SHEET_FA.md`
8. `MEETING_FOLLOWUP_2026_09_25_FA.md`
9. `SOURCE_TRACEABILITY.md`
10. `DATA_ISSUES.md`

## Recommended reading order — production reviewer

1. `README.md`
2. `V4_RUNTIME_FA.md` اگر v4 در حال ارزیابی است؛
3. `OPERATIONS.md`
4. `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md`
5. `VALIDATION.md`
6. `DEPLOYMENT_CHECKLIST.md`
7. `RUNTIME_CAPACITY_BENCHMARK_FA.md`
8. `DATA_ISSUES.md`
9. `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md`
10. `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`

## Benchmark rule

- frozen legacy fixtures را بی‌صدا rewrite نکنید؛
- `legacy_weighted`, `hierarchical_v3` و `hierarchical_v4` را با یک scalar واحد مقایسه نکنید؛
- exact proof باید per-stage ledger داشته باشد؛
- v4 search نباید `OPTIMAL` یا exact proof claim بدهد؛
- checkpoint exactness باید از continuous-recovery exactness جدا نام‌گذاری شود؛
- benchmark باید commit + hardware + scenario + lot policy + calendar setting را ثبت کند.

## CI/test reporting rule

Runی که قبل از runner allocation متوقف می‌شود، pytest execution نیست. وضعیت مشاهده‌شده‌ی فعلی:

```text
runner_id = 0
steps = []
```

نه pass محسوب می‌شود نه failure کد.

هر test claim باید به executed test command یا trusted CI run و commit مشخص وصل باشد.

## Versioning rule

وقتی model semantics تغییر می‌کند، این‌ها با هم sync شوند:

- code؛
- tests؛
- validator/audit؛
- config contract؛
- model/objective docs؛
- source traceability/data issues؛
- changelog؛
- benchmark matrix؛
- presentation بعد از freeze semantics.
