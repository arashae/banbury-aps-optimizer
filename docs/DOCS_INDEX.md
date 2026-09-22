# Documentation Map — current v2.5.0-dev

این فایل entry point مستندات current repository است. وقتی سندها با هم تعارض دارند، از ترتیب authority پایین استفاده کنید.

## Current semantic line

Current development line:

```text
2.5.0-dev
objective: hierarchical_v3
exact operational solver: staged MILP v5
large soft-due solver: policy-native heuristic/hybrid portfolio
legacy comparator: MILP v4 / legacy_weighted
```

v2.5 علاوه بر hardeningهای قبلی شامل:

- continuous merging of touching capacity windows when priced extension is off؛
- bounded adaptive min/max lot partition before scheduling؛
- native shared-Final/non-unit-final-equivalent parity؛
- explicit hierarchical heuristic restart ranking by full v3 policy key؛
- model-redesign draft and comprehensive issue backlog.

## مهم‌ترین سندها برای جلسه فعلی

| سؤال | سند |
|---|---|
| Sets / Indices / Parameters / Decision Variables پیشنهادی چیست؟ | `MODEL_FOUNDATION_DRAFT_FA.md` |
| همه مشکلات مدل/solver/data/docs چیست؟ | `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` |
| وضعیت عملیاتی فعلی چیست؟ | `OPERATIONS.md` |
| یک روز واقعی را چطور validate کنیم؟ | `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` |
| کدام rule از کجا آمده؟ | `SOURCE_TRACEABILITY.md` |
| چه چیزهایی هنوز ambiguity داده/policy هستند؟ | `DATA_ISSUES.md` |
| قبل از production چه gateهایی داریم؟ | `DEPLOYMENT_CHECKLIST.md` |

## Authority order — current semantics

برای اختلاف semantics از این ترتیب استفاده کنید:

1. `MODEL.md` و current code برای formulation پیاده‌شده؛
2. `CONTINUOUS_WINDOWS_AND_LOT_SIZING.md` برای v2.5 calendar/lot semantics؛
3. `OBJECTIVE_POLICY_V22.md` برای objective current؛
4. `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md` برای solver/proof semantics؛
5. `CONFIGURATION.md` و `scenario_template.yaml` برای config contract؛
6. `VALIDATION.md` برای independent release checks؛
7. `SOURCE_TRACEABILITY.md` و `DATA_ISSUES.md` برای plant-source uncertainty؛
8. `DEPLOYMENT_CHECKLIST.md` برای release gates.

### Draft model redesign

`MODEL_FOUNDATION_DRAFT_FA.md` **proposal است، نه implementation current**. این سند برای جلسه Sets/Indices/Parameters/Decision Variables است و تا approval نباید جای `MODEL.md` را بگیرد.

## Quick navigation

| Topic | Current document |
|---|---|
| Implemented model | `MODEL.md`, `MODEL_FA.md` |
| Proposed next model foundation | `MODEL_FOUNDATION_DRAFT_FA.md` |
| Comprehensive backlog | `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` |
| Continuous windows / lot sizing | `CONTINUOUS_WINDOWS_AND_LOT_SIZING.md`, `CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md` |
| Objective | `OBJECTIVE_POLICY_V22.md` |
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
| Historical v2.2 doc | `OPTIMIZER_V2.md` — explicitly historical/superseded |
| Changelog | `../CHANGELOG.md` |
| Presentation | `presentations/banbury_aps_mathematical_model.pdf` |

## Current critical caveats

- lot sizing هنوز joint scheduling decision نیست؛
- shared inventory allocation joint optimization نیست؛
- demand عمدتاً end-of-day است؛
- running/partial WIP state کامل نیست؛
- weighing/pallet/QC/operator/raw-material capacities explicit نیستند؛
- continuous windows با priced extension هنوز nominal boundary caveat دارد؛
- Heavy/Master-2 scope plant-confirmed نیست؛
- several plant values remain provisional؛
- hard due operationally exact-only است؛
- hybrid time budget hard preemptive deadline نیست؛
- trusted current full-suite pytest run هنوز ثبت نشده؛
- current real-factory runtime/history evidence هنوز کامل نیست.

## Resolved items that old docs must not resurrect

این موارد current implementation limitation محسوب نمی‌شوند:

- exact hierarchical MILP v5 وجود دارد؛
- route-safe surplus generation وجود دارد؛
- shared positive Final inventory native final-equivalent accounting دارد؛
- non-unit Final-stage coefficient native parity دارد؛
- explicit hierarchical heuristic restart winner با full v3 key انتخاب می‌شود.

## Recommended reading order — جلسه مدل

1. `MODEL_FOUNDATION_DRAFT_FA.md`
2. `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`
3. `MODEL_FA.md`
4. `CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md`
5. `SOURCE_TRACEABILITY.md`
6. `DATA_ISSUES.md`

هدف جلسه فعلی فقط freeze کردن زبان پایه مدل است:

```text
Sets -> Indices -> Parameters -> Decision Variables
```

بعد از آن:

```text
Material/flow constraints -> time/calendar constraints -> service constraints
-> objective hierarchy -> solver strategy
```

## Recommended reading order — production reviewer

1. `README.md`
2. `OPERATIONS.md`
3. `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md`
4. `VALIDATION.md`
5. `DEPLOYMENT_CHECKLIST.md`
6. `RUNTIME_CAPACITY_BENCHMARK_FA.md`
7. `DATA_ISSUES.md`
8. `MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`

## Benchmark rule

- frozen legacy fixtures را بی‌صدا rewrite نکنید؛
- objective scalar بین `legacy_weighted` و `hierarchical_v3` قابل مقایسه مستقیم نیست؛
- current hierarchical plans با full policy key مقایسه شوند؛
- exact v5 با per-stage proof ledger گزارش شود؛
- benchmark باید commit + hardware + scenario + lot policy + continuous-window setting را ثبت کند.

## CI/test reporting rule

Run با:

```text
steps=[]
runner_id=0
```

pytest execution نیست. نه pass محسوب می‌شود نه failure کد.

هر test claim باید به trusted executed run و commit مشخص وصل باشد.

## Versioning rule

وقتی model semantics تغییر می‌کند، این‌ها با هم update شوند:

- code؛
- tests؛
- validator/audit؛
- `scenario_template.yaml` / config docs؛
- model/objective docs؛
- source traceability/data issues؛
- changelog؛
- benchmark matrix اگر workload shape/runtime تغییر می‌کند؛
- presentation بعد از freeze شدن semantics.
