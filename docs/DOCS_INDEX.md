# Documentation Map

This file is the entry point for the repository documentation. It explains which document is authoritative for which question and gives recommended reading paths for different audiences.

## Correctness audit — 2026-09-18

Read [Model and solver audit (فارسی)](AUDIT_MODEL_SOLVER_2026_09_18_FA.md) with its [remediation record](AUDIT_REMEDIATION_2026_09_18_FA.md). The audit reproduced four correctness failures; they were fixed on main with four regression tests. The remediation document records the post-fix 33-test local run and remaining search/runtime/model limitations.

## Quick navigation

| Question | Document |
|---|---|
| What correctness defects and limitations were found or fixed? | [Audit — 2026-09-18](AUDIT_MODEL_SOLVER_2026_09_18_FA.md), [remediation](AUDIT_REMEDIATION_2026_09_18_FA.md) |
| What problem does the model solve? | `MODEL.md`, `MODEL_FA.md` |
| Where is the mathematical formulation and solution-method presentation? | [Mathematical-model presentation](presentations/banbury_aps_mathematical_model.pdf) |
| What is the operational objective and why? | `OBJECTIVE_POLICY_V22.md` |
| How is the code structured? | `ARCHITECTURE.md` |
| Which config field controls what? | `CONFIGURATION.md` |
| Which data must be collected from the plant? | `DATA_REQUIREMENTS_FA.md` |
| Which plant values are ambiguous/provisional? | `DATA_ISSUES.md` |
| How do I run it day to day? | `OPERATIONS.md` |
| How is correctness tested? | `VALIDATION.md` |
| What must be true before production deployment? | `DEPLOYMENT_CHECKLIST.md` |
| What benchmark numbers are reproducible? | `BENCHMARKS.md` |
| How do we validate a real one-day run and distinguish feasible from optimal? | `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` |
| How should solvers be benchmarked and evolved? | `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md` |
| What did the LNS comparison show? | `LNS_BENCHMARK_2026_09_20.md` |
| How was the synthetic 42-day suite created? | `SYNTHETIC_BACKTESTING.md`, `SYNTHETIC_BACKTESTING_FA.md` |
| What changed in optimizer v2/v2.2? | `OPTIMIZER_V2.md`, `CHANGELOG.md` |
| What is the next simulator/agent/RL direction? | `SIMULATOR_AGENT_ROADMAP_FA.md` |
| Which source/rule motivated an implementation? | `SOURCE_TRACEABILITY.md`, `LITERATURE.md` |

---

## Recommended reading order — technical reviewer

1. `README.md`
2. `MODEL.md`
3. `OBJECTIVE_POLICY_V22.md`
4. `ARCHITECTURE.md`
5. `CONFIGURATION.md`
6. `VALIDATION.md`
7. `BENCHMARKS.md`
8. `DATA_ISSUES.md`
9. `DATA_REQUIREMENTS_FA.md`
10. `DEPLOYMENT_CHECKLIST.md`

---

## Recommended reading order — Persian project/plant team

1. `MODEL_FA.md`
2. `OBJECTIVE_POLICY_V22.md`
3. `DATA_REQUIREMENTS_FA.md`
4. `DATA_ISSUES.md`
5. `OPERATIONS.md`
6. `VALIDATION.md`
7. `DEPLOYMENT_CHECKLIST.md`
8. `SYNTHETIC_BACKTESTING_FA.md`
9. `SIMULATOR_AGENT_ROADMAP_FA.md`

---

## Authoritative semantics

Treat these documents as authoritative when wording differs elsewhere:

- model/constraint semantics: `MODEL.md`;
- operational objective semantics: `OBJECTIVE_POLICY_V22.md`;
- scenario/config semantics: `CONFIGURATION.md`;
- unresolved facts: `DATA_ISSUES.md`;
- plant data acquisition: `DATA_REQUIREMENTS_FA.md`;
- release gate: `DEPLOYMENT_CHECKLIST.md`.

Historical benchmark documents do not override current model semantics. Benchmark scenarios may intentionally freeze older objective modes for reproducibility.

---

## Current major semantic split

### Operational mode

`objective_mode: hierarchical_v2`

Strict service-first lexicographic policy used for planning/replanning. Every constructive restart is evaluated directly by this policy before final selection.

### Exact benchmark mode

`objective_mode: legacy_weighted`

MILP v4 weighted objective retained for exact/reproducible benchmark work.

`OPTIMAL` currently applies only to this exact weighted formulation.

---

## Current regression scope

The v2.2 merge candidate contains **29 regression tests** covering core scheduling/replanning, shared inventory, exact time bounds, local/pair-swap search, synthetic generation, objective hierarchy, shift tiers including downtime splitting, coverage fail-fast behavior, and hierarchical candidate-selection semantics.

Earlier documentation reported hosted GitHub Actions failures before visible workflow steps (`steps=null`); the hosted-runner cause/current state was not re-diagnosed in the September 18 audit. The audit found four correctness defects, then a remediation added four regression tests; 33 tests passed locally after the fixes. Remaining search/runtime and plant-model limitations are documented in the remediation record. Production release still requires a trusted CI run plus plant-data and operational validation.

---

## Versioning rule

When model semantics change, update together:

- code;
- `scenario_template.yaml`;
- `MODEL.md` / `MODEL_FA.md`;
- `CONFIGURATION.md`;
- `VALIDATION.md` if the behavior requires a regression check;
- `CHANGELOG.md`;
- benchmark documentation if historical comparability changes.

Do not silently change the meaning of an existing benchmark. Freeze old behavior explicitly with scenario configuration when reproducibility matters.

---

## Documentation quality rule

Every future feature should document:

1. business/plant meaning;
2. source or rationale;
3. configuration interface;
4. mathematical/algorithmic behavior;
5. validation/test coverage;
6. known limitations;
7. deployment/data requirements.

No operational rule should exist only in conversation history or an undocumented code path.
