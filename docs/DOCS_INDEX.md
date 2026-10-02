# Documentation Map — stable v3 + reviewed v4 + opt-in exact-v6 + target vNext

این فایل entry point مستندات repository است. قبل از هر ادعا مشخص کنید درباره کدام لایه صحبت می‌کنید:

1. **stable runtime / hierarchical_v3**؛
2. **reviewed executable runtime / hierarchical_v4 heuristic/search**؛
3. **opt-in exact-v6 checkpoint runtime**؛
4. **target vNext formulation** و تصمیم‌های هنوز باز کارخانه.

## 1. Stable runtime semantic line

```text
2.5.0-dev
objective: hierarchical_v3
exact operational solver: staged MILP v5
large soft-due solver: policy-native heuristic/hybrid portfolio
legacy comparator: weighted MILP
```

برای رفتار stable، کد v3/v5 و اسناد stable authority دارند.

## 2. Reviewed executable v4 line — 2026-09-25

```text
objective: hierarchical_v4
runtime: constructive multi-candidate + local/pair search
service horizon: separate from planning/look-ahead horizon
late service ranking: exact continuous shortage area in batch-seconds
setup: transition-specific inside construction/search + independent validation
weighing release: pending Heavy Master1 only
shift labels/modes: reporting metadata separated from effective capacity
exact continuous proof: not claimed
```

مرجع اجرایی اصلی:

- `V4_RUNTIME_FA.md`
- `RECOVERY_OBJECTIVE_V4_FA.md`
- `../optimizer_v4.py`
- `../examples/scenario_v4_recovery.yaml`

## 3. Opt-in exact-v6 line

صورت‌بندی مرجع دامنهٔ اجرایی کنونی: [`MODEL_V6_FORMULATION_FA.md`](MODEL_V6_FORMULATION_FA.md). دو سند `MODEL_FOUNDATION_DRAFT_FA.md` و `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` پیش‌نویس‌های تاریخی بحث‌اند؛ گزینه‌های موقت objective در آن‌ها قرارداد اجرای v6 نیستند.


v6 دیگر فقط groundwork نیست. یک orchestration عمومی وجود دارد که بلوک‌های joint-Q را از `plant/scenario` می‌سازد و `SolveResult` استاندارد برمی‌گرداند.

فعال‌سازی عمداً صریح است:

```yaml
objective_mode: hierarchical_v4
engine: exact_v6
```

CLI:

```bash
python optimizer_v4.py \
  --plant plant.yaml \
  --scenario examples/scenario_v4_recovery.yaml \
  --engine exact_v6 \
  --out outputs/v6
```

بدون opt-in، exact API هنوز v4 را به MILP v5 هدایت نمی‌کند.

### exact-v6 چه چیزی را یکجا مدل می‌کند؟

- endogenous integer `Q[r,k,m]`؛
- machine assignment و priority activation؛
- start/end و availability window؛
- duration وابسته به lot size؛
- machine sequence + pairwise setup؛
- pooled shared material conservation؛
- lot-level provenance و جلوگیری از double consumption؛
- material-link aging precedence؛
- checkpoint service/recovery روی همان endogenous quantity؛
- staged lexicographic HiGHS solve؛
- schedule/KPI/`SolveResult` export.

مرجع اصلی:

- `MILP_V6_RUNTIME_FA.md`
- `MILP_V6_JOINT_Q_SERVICE_BRIDGE_FA.md`
- `MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md`

### hierarchy اجرایی فعلی v6

1. `total_service_shortage_batches`
2. `max_shortage_ratio`
3. `checkpoint_recovery_right_endpoint_batch_seconds`
4. `heavy_adjacencies`
5. `sequence_setup_sec`
6. `makespan_sec`

Machine-sequence block علاوه بر adjacency، `weighing_relief_expr` دقیق‌تری هم می‌سازد: Heavy state را set می‌کند، Master2 reset می‌کند و Heavy بعدی در صورت reset‌نشدن violation می‌گیرد. این artifact تست شده ولی هنوز باید در جای درست hierarchy نهایی v6 وارد شود.

### naming / proof boundary

```text
checkpoint_exact = true
continuous_recovery_exact = false
full_v4_hierarchy_exact = false
```

`OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6` فقط proof stageهای پیاده‌شده‌ی checkpoint formulation است؛ معادل optimality برای integral پیوسته‌ی recovery نیست.

## 4. Target vNext formulation line

```text
identity: r=(product,stage)
primary quantity: Q[r,k,m]
route topology: explicit sparse A^R
material provenance: actual source -> sink links
shared inventory: endogenous physical pool
setup: pairwise transition
Big-M: bound-derived / pair-specific
shift: reporting/calendar entity unless mode choice is explicitly delegated
```

بخش قابل‌توجهی از این target اکنون در exact-v6 executable شده است؛ با این حال resource/WIP کامل و چند policy stage هنوز باز هستند.

## Authority order — stable v3

1. current v3/v5 code؛
2. `MODEL.md` / `MODEL_FA.md`؛
3. `CONTINUOUS_WINDOWS_AND_LOT_SIZING.md`؛
4. `OBJECTIVE_POLICY_V22.md`؛
5. `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`؛
6. `CONFIGURATION.md` / `scenario_template.yaml`؛
7. `VALIDATION.md`.

## Authority order — reviewed v4 heuristic

1. `v4_scenario.py`, `heuristic_v4.py`, `local_search_v4.py`, `swap_search_v4.py`, `v4_runtime.py`, `v4_policy_runtime.py`؛
2. `V4_RUNTIME_FA.md`؛
3. `RECOVERY_OBJECTIVE_V4_FA.md`؛
4. `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md`.

## Authority order — exact-v6

1. `banbury_aps/milp_v6.py` — orchestration / solve boundary؛
2. `banbury_aps/joint_quantity_milp.py`؛
3. `banbury_aps/machine_sequence_milp.py`؛
4. `banbury_aps/material_flow_milp.py`؛
5. `banbury_aps/material_provenance_milp.py`؛
6. `banbury_aps/joint_checkpoint_milp.py`؛
7. `MILP_V6_RUNTIME_FA.md`؛
8. `MILP_V6_JOINT_Q_SERVICE_BRIDGE_FA.md`؛
9. `MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md`؛
10. tests مربوط به v6.

برای recovery semantic پیوسته، `RECOVERY_OBJECTIVE_V4_FA.md` هنوز reference مستقل است.

## Authority order — target / decisions still open

1. `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`؛
2. `MODEL_FOUNDATION_DRAFT_FA.md`؛
3. `MODEL_FOUNDATION_DECISION_SHEET_FA.md`؛
4. `MEETING_FOLLOWUP_2026_09_25_FA.md`؛
5. `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`.

## Quick navigation

| Topic | Current document |
|---|---|
| Stable implemented v3 model | `MODEL.md`, `MODEL_FA.md` |
| Reviewed continuous-recovery v4 runtime | `V4_RUNTIME_FA.md` |
| v4 recovery semantics | `RECOVERY_OBJECTIVE_V4_FA.md` |
| Public exact-v6 runtime | `MILP_V6_RUNTIME_FA.md` |
| Joint-Q service bridge | `MILP_V6_JOINT_Q_SERVICE_BRIDGE_FA.md` |
| Checkpoint design/proof naming | `MILP_V6_CHECKPOINT_RECOVERY_DESIGN_FA.md` |
| Target next-model foundation | `MODEL_FOUNDATION_DRAFT_FA.md` |
| Target constraints | `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` |
| Review/test report | `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md` |
| Decision sheet | `MODEL_FOUNDATION_DECISION_SHEET_FA.md` |
| Meeting traceability | `MEETING_FOLLOWUP_2026_09_25_FA.md` |
| Comprehensive backlog | `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` |
| Runtime/capacity benchmark | `RUNTIME_CAPACITY_BENCHMARK_FA.md` |
| Real-day validation protocol | `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` |
| Deployment gates | `DEPLOYMENT_CHECKLIST.md` |
| Data requirements | `DATA_REQUIREMENTS_FA.md` |
| Data issues | `DATA_ISSUES.md` |
| Source traceability | `SOURCE_TRACEABILITY.md` |
| Changelog | `../CHANGELOG.md` |

## Executable v4 code map

- `banbury_aps/v4_scenario.py` — horizons, due defaults, weighing release, setup validation؛
- `banbury_aps/heuristic_v4.py` — setup-aware gap insertion؛
- `banbury_aps/local_search_v4.py` — relocation/cross-machine reconstruction؛
- `banbury_aps/swap_search_v4.py` — policy-aware pair swaps؛
- `banbury_aps/v4_policy_runtime.py` — setup audit + hard sequence validation؛
- `banbury_aps/objective_policy_v4.py` — service + exact continuous recovery audit؛
- `banbury_aps/service_accounting.py` — checkpoint-aware Final accounting؛
- `banbury_aps/v4_reporting.py` — reporting shift mapping؛
- `banbury_aps/v4_runtime.py` — portfolio/ranking/validation؛
- `optimizer_v4.py` — heuristic or explicit exact-v6 CLI.

## Exact-v6 code map

- `banbury_aps/milp_v6.py` — compose + lexicographic solve + exporter؛
- `banbury_aps/joint_quantity_milp.py` — Q/X/Y/S/E/window؛
- `banbury_aps/machine_sequence_milp.py` — path/setup/non-overlap/heavy-state؛
- `banbury_aps/material_flow_milp.py` — pooled aggregate conservation؛
- `banbury_aps/material_provenance_milp.py` — physical source allocation + timing؛
- `banbury_aps/joint_checkpoint_milp.py` — endogenous quantity -> checkpoint service؛
- `banbury_aps/checkpoint_milp.py` — transitional generated-job checkpoint builder.

## Current exact-v6 scope and fail-fast boundary

exact-v6 اکنون joint quantity/timing، fixed-slot replanning، baseline stability، production utility، endogenous shift-extension tier، emergency eligibility و product-specific Final due dates را پوشش می‌دهد.

ورودی مثبت موارد زیر عمداً error می‌دهد، چون قرارداد کامل customer-service/checkpoint آن‌ها هنوز freeze نشده است:

- direct service requirements؛
- requested line rework service.

همچنین partial consumption درون priority، running WIP کامل و continuous event-time recovery در claim exact-v6 نیستند. مرجع قطعی دامنه `MODEL_V6_FORMULATION_FA.md` و برنامه تکمیل `MODEL_FINALIZATION_WORKPLAN_FA.md` است.

## Test map — review/v4/v6

- `tests/test_model_vnext_contract.py`؛
- `tests/test_objective_policy_v4.py`؛
- `tests/test_service_accounting.py`؛
- `tests/test_v4_runtime.py`؛
- `tests/test_v4_transition_setup.py`؛
- `tests/test_heuristic_v4_setup_insertion.py`؛
- `tests/test_local_search_v4.py`؛
- `tests/test_swap_search_v4.py`؛
- `tests/test_v4_api_dispatch.py`؛
- `tests/test_v4_exact_boundary.py`؛
- `tests/test_checkpoint_milp.py`؛
- `tests/test_checkpoint_milp_parity.py`؛
- `tests/test_joint_quantity_milp.py`؛
- `tests/test_machine_sequence_milp.py`؛
- `tests/test_machine_sequence_weighing_state.py`؛
- `tests/test_material_flow_milp.py`؛
- `tests/test_material_provenance_milp.py`؛
- `tests/test_joint_checkpoint_milp.py`؛
- `tests/test_exact_v6_composed_blocks.py`؛
- `tests/test_milp_v6_solver.py`.

## Recommended reading order — جلسه مدل

1. `V4_RUNTIME_FA.md`
2. `MILP_V6_RUNTIME_FA.md`
3. `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md`
4. `RECOVERY_OBJECTIVE_V4_FA.md`
5. `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`
6. `MODEL_FOUNDATION_DRAFT_FA.md`
7. `MODEL_FOUNDATION_DECISION_SHEET_FA.md`
8. `MEETING_FOLLOWUP_2026_09_25_FA.md`
9. `SOURCE_TRACEABILITY.md`
10. `MODEL_FINALIZATION_WORKPLAN_FA.md`
11. `DATA_ISSUES.md`

## Recommended reading order — production reviewer

1. `README.md`
2. `V4_RUNTIME_FA.md`
3. `MILP_V6_RUNTIME_FA.md`
4. `OPERATIONS.md`
5. `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md`
6. `VALIDATION.md`
7. `DEPLOYMENT_CHECKLIST.md`
8. `RUNTIME_CAPACITY_BENCHMARK_FA.md`
9. `DATA_ISSUES.md`
10. `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md`

## Benchmark / proof rule

- frozen legacy fixtures را بی‌صدا rewrite نکنید؛
- v3، v4 heuristic و exact-v6 checkpoint را با یک scalar واحد یکی نکنید؛
- exact proof باید per-stage ledger داشته باشد؛
- v4 heuristic نباید `OPTIMAL` claim بدهد؛
- checkpoint exactness را از continuous-recovery exactness جدا نام‌گذاری کنید؛
- benchmark باید commit + hardware + scenario + lot policy + calendar را ثبت کند.

## CI/test reporting rule

Runی که قبل از runner/workflow stepها متوقف می‌شود، pytest execution نیست. وضعیت مشاهده‌شده‌ی branch فعلی همچنان job با `steps=null` است؛ بنابراین نه pass محسوب می‌شود و نه failure کد.

هر test claim باید به executed command یا trusted CI run و commit مشخص وصل باشد.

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
