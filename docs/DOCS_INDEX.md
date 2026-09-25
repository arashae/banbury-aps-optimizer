# Documentation Map — current v2.5.0-dev + reviewed vNext contract

این فایل entry point مستندات repository است. وقتی سندها با هم تعارض دارند، ابتدا مشخص کنید درباره **runtime فعلی** صحبت می‌کنید یا **vNext reviewed contract**.

## Current runtime semantic line

```text
2.5.0-dev
objective: hierarchical_v3
exact operational solver: staged MILP v5
large soft-due solver: policy-native heuristic/hybrid portfolio
legacy comparator: MILP v4 / legacy_weighted
```

## Reviewed vNext line — 2026-09-25

بازخورد جلسه استاد و فایل «مدلسازی» یک contract جدید برای migration بعدی ساخته است:

```text
identity: r=(product,stage)
primary target quantity: Q[r,k,m]
route topology: explicit sparse A^R
service horizon: separate from planning/look-ahead horizon
late service: exact post-service shortage area + reporting checkpoints
setup: transition-dependent when data exists
weighing lead: heavy Master1 only when incomplete
shift: reporting interval unless shift-mode selection is explicitly delegated to APS
```

این contract هنوز به معنی جایگزین‌شدن کامل runtime فعلی نیست.

## مهم‌ترین سندها برای review فعلی

| سؤال | سند |
|---|---|
| foundation جدید چیست؟ | `MODEL_FOUNDATION_DRAFT_FA.md` |
| محدودیت‌ها چطور نوشته شده‌اند؟ | `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` |
| semantics دقیق late recovery چیست؟ | `RECOVERY_OBJECTIVE_V4_FA.md` |
| بازخورد جلسه به کدام اصلاح وصل شده؟ | `MEETING_FOLLOWUP_2026_09_25_FA.md` |
| تصمیم‌ها و evidence تست چیست؟ | `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md` |
| decision matrix چیست؟ | `MODEL_FOUNDATION_DECISION_SHEET_FA.md` |
| backlog کامل چیست؟ | `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` |

## Authority order — runtime فعلی

برای ادعای «الان در solver پیاده شده» از این ترتیب استفاده کنید:

1. current code؛
2. `MODEL.md` / `MODEL_FA.md`؛
3. `CONTINUOUS_WINDOWS_AND_LOT_SIZING.md`؛
4. `OBJECTIVE_POLICY_V22.md`؛
5. `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`؛
6. `CONFIGURATION.md` / `scenario_template.yaml`؛
7. `VALIDATION.md`.

## Authority order — vNext reviewed contract

برای تصمیم معماری migration بعدی:

1. `RECOVERY_OBJECTIVE_V4_FA.md` برای late-recovery semantics؛
2. `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md`؛
3. `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`؛
4. `MODEL_FOUNDATION_DRAFT_FA.md`؛
5. `MODEL_FOUNDATION_DECISION_SHEET_FA.md`؛
6. `MEETING_FOLLOWUP_2026_09_25_FA.md`؛
7. `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`.

اگر vNext doc با runtime doc تفاوت دارد، آن تفاوت به معنی bug مستندات نیست؛ باید صریحاً با برچسب current vs target گزارش شود. اگر constraint draft، recovery را با checkpoint sum نشان دهد، آن بخش یک linearization/report approximation است و `RECOVERY_OBJECTIVE_V4_FA.md` semantics دقیق audit/ranking را تعیین می‌کند.

## Quick navigation

| Topic | Current document |
|---|---|
| Implemented runtime model | `MODEL.md`, `MODEL_FA.md` |
| Reviewed next model foundation | `MODEL_FOUNDATION_DRAFT_FA.md` |
| Reviewed next constraints | `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` |
| Exact recovery v4 semantics | `RECOVERY_OBJECTIVE_V4_FA.md` |
| Review/test report | `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md` |
| Comprehensive backlog | `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` |
| Continuous windows / lot sizing | `CONTINUOUS_WINDOWS_AND_LOT_SIZING.md`, `CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md` |
| Current objective | `OBJECTIVE_POLICY_V22.md` |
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

## Current runtime caveats

- lot size هنوز قبل از scheduling تعیین می‌شود؛
- shared inventory allocation هنوز preprocessing است؛
- current exact/search dispatch هنوز `hierarchical_v3` است؛
- vNext `hierarchical_v4` فعلاً audit/candidate contract است، نه exact solver default؛
- complete running-WIP state هنوز runtime کامل ندارد؛
- weighing/pallet/QC/operator/raw-material capacities explicit نیستند؛
- continuous windows با priced extension هنوز nominal-boundary caveat دارد؛
- چند rule/data plant-confirmed نیستند؛
- historical replay و real-factory SLA هنوز gate باز هستند.

## Reviewed code helpers

- `banbury_aps/model_vnext.py` — horizon, route graph, coefficient, setup lookup, weighing release, shift overlap, Big-M, checkpoint helpers؛
- `banbury_aps/service_accounting.py` — checkpoint-aware Final accounting + duplicate-credit hardening؛
- `banbury_aps/objective_policy_v4.py` — exact event-based recovery audit ordering؛
- `tests/test_model_vnext_contract.py`؛
- `tests/test_objective_policy_v4.py`.

## Recommended reading order — جلسه مدل

1. `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md`
2. `RECOVERY_OBJECTIVE_V4_FA.md`
3. `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`
4. `MODEL_FOUNDATION_DRAFT_FA.md`
5. `MODEL_FOUNDATION_DECISION_SHEET_FA.md`
6. `MEETING_FOLLOWUP_2026_09_25_FA.md`
7. `SOURCE_TRACEABILITY.md`
8. `DATA_ISSUES.md`

## Recommended reading order — production reviewer

1. `README.md`
2. `OPERATIONS.md`
3. `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md`
4. `VALIDATION.md`
5. `DEPLOYMENT_CHECKLIST.md`
6. `RUNTIME_CAPACITY_BENCHMARK_FA.md`
7. `DATA_ISSUES.md`
8. `MODEL_REVIEW_AND_TEST_REPORT_2026_09_25_FA.md`
9. `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`

## Benchmark rule

- frozen legacy fixtures را بی‌صدا rewrite نکنید؛
- `legacy_weighted`, `hierarchical_v3` و vNext policy را مستقیم با یک scalar مقایسه نکنید؛
- exact proof باید per-stage ledger داشته باشد؛
- benchmark باید commit + hardware + scenario + lot policy + calendar setting را ثبت کند.

## CI/test reporting rule

Runی که قبل از اجرای steps متوقف می‌شود، pytest execution نیست. نه pass محسوب می‌شود نه failure کد.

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
