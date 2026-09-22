# Changelog

## 2.4.1-dev — 2026-09-22 correctness hardening and audit remediation

### Input and output correctness

- Hardened scenario/preflight parsing so malformed, non-finite (`NaN`/`Inf`) and non-integer batch inputs fail before model construction instead of being silently truncated or leaking into comparisons.
- Expanded reference validation for machine/product/compound/rule maps, route-stage coefficients, batch limits, shifts and downtime.
- Hardened shift-extension tier validation and prepared-scenario idempotence checks.
- Reworked the independent schedule validator into a defensive release gate that detects malformed rows, non-finite timing values, duplicate scheduled/unscheduled IDs, canonical identity mismatches, timing/KPI inconsistencies and frozen-row mutations.
- Kept minimal legacy unscheduled-row shape compatible: optional identity fields such as `stage` are checked when emitted rather than required unconditionally.

### Service accounting

- Added centralized `banbury_aps/service_accounting.py` for canonical customer-equivalent Final accounting.
- Independent hierarchical policy auditing now reconstructs the Final inventory actually allocated by job generation, preventing one shared Final stock quantity from being credited independently to multiple products.
- Final-stage route coefficients are converted to customer-equivalent units in the independent audit.
- Direct/rework shortage is derived from canonical generated jobs rather than mutable output-row quantities.
- Identified a native-solver parity gap: exact v5 and heuristic service construction do not yet support shared positive Final inventory across demanded products or non-unit Final-stage coefficients with the same semantics. Public exact/heuristic solve paths therefore fail fast for these edge domains until native support and three-way regression agreement are implemented.

### Solver/status/proof semantics

- Hard due dates are treated as feasibility constraints. Current public heuristic/hybrid entry points reject `hard_due_dates: true`; `engine: auto` forces the exact MILP path rather than silently weakening the contract to soft tardiness.
- A solver failure now preserves its informative solver status. `VALIDATION_FAILED` is reserved for a solver-success candidate rejected by the independent validator.
- Failed/empty solver results are no longer assigned a fabricated hierarchical policy objective.
- Exact approximate-proof opt-in is now permission rather than forced labeling: if all lexicographic stages actually satisfy the exact gap criterion, `OPTIMAL_LEXICOGRAPHIC` and exact-proof flags are preserved even when approximate closure was allowed.

### Hybrid runtime semantics

- Added one shared `solver_time_limit_sec` phase-admission budget to the hierarchical multi-start/local/pair/LNS portfolio.
- Candidate zero is always attempted; after the shared budget expires no new phase is admitted.
- An already-admitted phase finishes atomically so no partial schedule state is returned; any final-phase overrun is reported explicitly.
- Hierarchical search KPIs now report requested/evaluated candidates, per-candidate/per-phase wall time, budget exhaustion/overrun and selected-candidate internal time.
- `SolveResult.solve_seconds` for the hierarchical portfolio now reports end-to-end portfolio wall time rather than only the selected candidate's own internal timer.
- This is an admission budget, not yet a preemptive hard deadline inside a running local/LNS neighborhood.

### Benchmark/reporting

- The benchmark runner now reuses the independent validation already embedded by `solve_auto(...)`; it no longer runs the full validator a second time and inflates wall time.
- Benchmark timing metadata now reflects the actual end-to-end `solve_auto` scope.
- Added/updated regressions for validator mutation attacks, preflight references/ranges, scenario/capacity policies, service accounting, status preservation, benchmark validation and exact proof semantics.

### Audit/documentation status

- Added `docs/AUDIT_PROGRESS_2026_09_22_FA.md` as the current remediation/open-work ledger.
- Updated `DOCS_INDEX.md` and `VALIDATION.md` to record current safety guards, release semantics and CI evidence rules.
- The hosted GitHub Actions jobs observed during this audit still fail before any workflow step is created (`steps=[]`, `runner_id=0`). This changelog therefore makes **no current full-suite pass claim**. A trusted executed pytest run is still a P0 merge gate.
- The Heavy/Master-2 soft-rule machine scope remains under source/implementation reconciliation: supplied traceability describes the original consecutive-heavy preference on mixer A, while parts of v5/audit currently apply the state more broadly. This must be resolved explicitly rather than silently guessed.

---

## 2.4.0-dev — Exact hierarchical MILP v5 + policy-native search

### Exact solver

- Added `banbury_aps/milp_v5.py`, a staged SciPy/HiGHS exact backend for the operational `hierarchical_v3` policy.
- The exact stages are solved in policy order: demand-facing shortage → maximum normalized shortage → route-safe surplus utility → tardiness → shift-extension tier cost → emergency assignment → C contamination → weighing-relief violations → heavy adjacency → baseline machine changes → baseline start deviation → sequence setup → makespan.
- A lower-priority stage is entered only after the preceding stage is proved optimal under the configured proof tolerance.
- Each proven stage is fixed before the next stage. A time-limited/unproved stage returns a valid partial-proof incumbent with `LEXICOGRAPHIC_LIMIT_REACHED`; it is never mislabeled globally optimal.
- Full proof is reported as `OPTIMAL_LEXICOGRAPHIC` with `lexicographic_optimal: true` and a per-stage proof record.
- Added demand-facing Final service accounting and separate direct/rework shortage. The 2.4.1 audit later identified and guarded two edge domains requiring native parity work: shared positive Final stock across products and non-unit Final-stage coefficients.
- Added exact piecewise-linear route-safe production utility, exact 420/440/460/480 nominal-shift tier selection, emergency/C-contamination objectives, sequence-state modeling for Master-2 weighing relief, heavy adjacency, replanning stability, setup and makespan.
- Kept MILP v4 frozen as the reproducibility backend for `legacy_weighted`.

### Solver portfolio

- `engine: auto` now routes small/medium hierarchical cases to exact v5 when the job/arc thresholds permit; large cases still use the hierarchical hybrid path.
- `engine: milp` now dispatches by objective semantics: `legacy_weighted` → v4, hierarchical/lexicographic modes → v5.
- Added policy-native relocation, cross-machine relocation and pair-swap neighborhoods. Candidate selection itself now uses the full `hierarchical_v3` key instead of a legacy weighted scalar surrogate.
- Existing LNS remains policy-safe and uses the same hierarchical acceptance contract.
- Independent `validate_result(...)` remains the release boundary for every exact or heuristic result.

### Benchmarking and tests

- Added a `hierarchical_exact` benchmark profile with per-stage proof capture.
- Changed `hierarchical_base` and `hierarchical_lns` benchmark profiles to force the hybrid path, keeping base-vs-LNS comparisons meaningful even on instances small enough for v5.
- Added regression tests for exact-v5 auto routing, all-stage proof reporting, explicit MILP with route-safe production utility, and a policy-native local-search case where the hierarchical winner is intentionally worse under the old scalar score.
- Updated `scenario_template.yaml` with exact proof controls: `lexicographic_mip_rel_gap`, `lexicographic_proof_gap`, `lexicographic_fix_tolerance`, and the explicit approximate-proof opt-in.

---

## 2.2.0-dev — Objective semantics + documentation consolidation

### Operational model

- Added `hierarchical_v2` as the default operational objective policy.
- Operational comparison is now lexicographic: hard feasibility → demand-facing shortage → maximum normalized product shortage → tardiness → shift-extension cost → emergency/soft-policy use → replanning stability → setup/cleaning → makespan.
- Removed demand-service double counting across upstream Master stages; routed shortage is measured at the demand-facing Final stage.
- Added shortage-balance/fairness KPI based on `missing / demand`.
- Added centralized shared-intermediate allocation policy: `product_priority` → due time → original order.
- Added optional 420/440/460/480-minute shift-extension tiers with smallest-used-tier accounting.
- Fixed shift-extension accounting after downtime splits: effective solver windows are now mapped back to their nominal shift by clock time, so a post-downtime segment cannot be charged against the wrong tier.
- Kept current demand scope daily/end-of-day; capacity extension does not imply per-shift demand checkpoints.
- Added fail-fast guard for `coverage_policy` until full-route surplus production is implemented safely.
- Exact HiGHS MILP v4 remains the exact benchmark for `legacy_weighted`; exact optimality is not misrepresented as hierarchical-v2 optimality.
- Frozen small/stress benchmarks explicitly stay `legacy_weighted` for reproducibility.
- Fixed hierarchical multi-start semantics so **every constructive restart is evaluated directly by the operational lexicographic objective**; no restart is first discarded by the legacy scalar heuristic score.

### Documentation overhaul

- Rewrote `docs/MODEL.md` as the authoritative v2.2 mathematical/algorithmic specification.
- Added complete Persian specification `docs/MODEL_FA.md`.
- Rewrote `docs/ARCHITECTURE.md` around current modules, operational/exact split, replanning and future simulator reuse.
- Expanded `docs/VALIDATION.md` into input/regression/validator/historical/replanning/performance acceptance layers.
- Expanded `docs/OPERATIONS.md` into a full day-to-day planning/replanning runbook.
- Hardened `docs/DEPLOYMENT_CHECKLIST.md` with plant-data, software, model, shadow and operational release gates.
- Updated `docs/BENCHMARKS.md` so historical exact/stress/synthetic numbers have explicit objective/version semantics.
- Added `docs/DOCS_INDEX.md` with authoritative-document mapping and recommended reading order.
- Added `docs/SOURCE_TRACEABILITY.md` mapping supplied project topics to implementation/configuration.
- Added `docs/LITERATURE.md` describing reviewed Banbury/rubber scheduling literature and its relevance/limitations.
- Added `docs/SIMULATOR_AGENT_ROADMAP_FA.md` defining future event-driven state/action/event architecture and the recommended Greedy → Look-ahead/Beam → MCTS → RL path.
- Updated README/documentation links and corrected the module map.

### Testing / CI status (historical section)

- At that point in branch history, the repository contained 29 regression tests across core scheduling, replanning, inventory allocation, pair swap, time bounds, synthetic generation, objective/capacity policy and hierarchical candidate-search semantics.
- New tests specifically covered nominal-shift overtime accounting after downtime splitting and direct hierarchical evaluation of every constructive restart.
- The private hosted GitHub Actions runner was already failing before allocating visible workflow steps (`steps=null`); this historical section did not claim a hosted `29/29` pass.

---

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

## 1.0.1 — Documentation hardening

- Expanded the mathematical model into an auditable exact-MILP specification.
- Documented hybrid-solver semantics and feasibility vs optimality status.
- Added a Persian field-level plant data acquisition plan (`DATA_REQUIREMENTS_FA.md`).
- Added a deployment/pilot release checklist.
- Split the engine into auditable modules while retaining the `optimizer.py` facade.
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
- Automated regression tests and GitHub Actions CI configuration.
- Initial model/configuration/operations/validation documentation.
