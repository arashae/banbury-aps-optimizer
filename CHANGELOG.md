# Changelog

## 2.0.0-dev — Optimizer v2

- Added downtime-aware effective machine calendars before lot generation and scheduling.
- Added rolling-horizon replanning with baseline schedules, freeze windows and hard fixed-job preservation.
- Replaced append-only large-instance placement with gap insertion.
- Added constraint-guided insertion/relocation local search and pair-swap post-optimization.
- Added complexity-aware `auto` routing between exact HiGHS and the large-instance hybrid path.
- Added fail-fast preflight validation for plant/scenario master data.
- Added exact MILP v4 with safe precedence-propagated time windows and tighter sequence-arc pruning.
- Added deterministic synthetic-data generation with seed-controlled 42-day reference suite.
- Added six synthetic stress regimes: normal, peak, downtime, tight due dates, shared inventory and material delay.
- Added synthetic daily backtesting and rolling-horizon disruption/replan replay tooling.
- Added frozen manifest, representative scenario fixtures, daily results, replan results and aggregate benchmark summary.
- Preserved a clearly labeled archived-v1 `legacy_compat` 42-day reference run; those figures are regression evidence only and are not current-v2 or factory-performance claims.

### v2.2 objective-policy hardening

- Replaced the operational `auto` objective comparison with a strict hierarchical policy: service shortage, worst normalized shortage, tardiness, shift-extension cost, emergency/soft-policy use, replanning stability, setup and makespan.
- Stopped treating missing upstream Master lots as separate customer/downstream shortage; routed service shortage is now measured at the final stage only, preventing multi-stage double counting.
- Added explicit shortage-balance KPI via the maximum product shortage ratio.
- Added centralized scenario policy so shared intermediate inventory is consumed by `product_priority`, then due date, then original input order rather than arbitrary YAML order.
- Added optional 420/440/460/480-minute shift-extension tiers and reporting of the smallest tier actually used. Tier costs remain uncalibrated placeholders and the feature is disabled by default.
- Added a route-safety guard for surplus/coverage production: `coverage_policy.enabled=true` fails fast until a full upstream-aware surplus lot generator is implemented.
- Kept daily demand as the current scope; shift extension changes capacity and does not imply per-shift demand checkpoints.
- Kept the frozen exact/stress benchmark examples on `legacy_weighted` so historical benchmark numbers remain comparable.
- Added `docs/OBJECTIVE_POLICY_V22.md` with the source-to-model audit and exact-vs-operational objective semantics.
- Added five objective/capacity policy regression tests. The branch now contains 27 regression tests across optimizer, inventory, time-bound, pair-swap, synthetic and objective-policy modules.
- Explicitly documents that MILP v4 optimality is for the legacy scalar objective; operational `hierarchical_v2` uses the hybrid policy path until staged exact MILP v5 is implemented.

## 1.0.1 — Documentation hardening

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
