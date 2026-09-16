# Changelog


## 1.0.1 - Documentation hardening

- Expanded the mathematical model into an auditable exact-MILP specification.
- Documented hybrid-solver semantics and feasibility vs optimality status.
- Added a Persian field-level plant data acquisition plan (`DATA_REQUIREMENTS_FA.md`).
- Added a deployment/pilot release checklist.
- Split the engine into auditable `core`, `milp`, `heuristic`, and `validation` modules while retaining the `optimizer.py` facade.
- Added explicit historical backtest and data-quality requirements.

## 1.0.0 — 2026-09-15

- Initial parameterized Banbury APS model.
- Exact SciPy/HiGHS MILP solver path.
- Large-instance hybrid multi-start scheduler.
- Independent schedule validator.
- A/B/C eligibility and calendar rules.
- Multi-stage routes, inventory netting, aging, release, due-date logic.
- Lot splitting and special Final spacing rules.
- Sequence-dependent cleaning/setup logic.
- Rework/emergency-route controls.
- Example small and stress scenarios.
- Automated regression tests and GitHub Actions CI.
- Full model/configuration/operations/validation/source documentation.
