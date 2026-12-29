# Changelog

## 2.5.0-dev — Continuous capacity windows + adaptive bounded lot sizing + model-foundation audit

- Added a shared cooperative monotonic deadline for hierarchical constructive restarts, relocation, pair-swap and LNS repair. No new atomic candidate/evaluation begins after expiry; an admitted unit finishes and reports any atomic overrun.
- Preserved the valid incumbent when a neighborhood is already expired; a portfolio with no admitted constructive candidate returns explicit `TIME_LIMIT_NO_INCUMBENT`.
- Added focused deadline-contract regressions for expiry before a neighborhood, incumbent preservation, monotonic overrun reporting and invalid standalone limits.
- Hardened the final admission boundary: the deadline is re-checked after setup and immediately before the initial policy audit, and a constructor whose restart never began is not ranked as a candidate. Coverage now also includes setup-time expiry, exactly one admitted atomic evaluation and deterministic no-deadline behavior.
- This is not a hard process kill or a production SLA guarantee; process isolation/cancellation and real runtime evidence remain backlog work.

- Added `continuous_capacity_windows` semantics: touching/overlapping available intervals are merged after downtime subtraction so a job may cross a bookkeeping boundary with no physical capacity gap.
- Preserved all positive gaps and machine downtime as hard unavailable intervals.
- Preserved nominal shift boundaries while priced `420/440/460/480` extension tiers are enabled so exact-v5 tier accounting remains unambiguous.
- Added `lot_sizing_policy` with global and per-compound minimum/maximum batches per generated job.
- Added exact bounded integer lot partitioning before scheduling; the primary objective is the minimum feasible number of jobs with a deterministic front-loading tie-break.
- Existing technical/type/calendar lot maxima remain hard upper bounds; scenario configuration can tighten but never relax them.
- Route jobs, direct requirements and line-rework jobs now use the same adaptive lot-sizing layer.
- Explicitly fail model construction when a required quantity cannot be partitioned inside configured bounds instead of creating an undersized remainder job.
- `lot_sizing_policy.enabled: false` preserves legacy max-only splitting.
- Added focused regressions for crossing touching windows, preserving downtime gaps, remainder rebalancing, per-compound bounds, impossible partitions and legacy compatibility.
- Added English and Persian specifications: `docs/CONTINUOUS_WINDOWS_AND_LOT_SIZING.md` and `docs/CONTINUOUS_WINDOWS_AND_LOT_SIZING_FA.md`.
- This is a two-layer exact lot-sizing + scheduling formulation; generated quantities are model-driven before MILP v5/hybrid scheduling, not yet joint `q_j` decision variables inside MILP v5.
- Added `docs/MODEL_FOUNDATION_DRAFT_FA.md` with a meeting-ready proposal for Sets / Indices / Parameters / Decision Variables centered on route-operation priority slots and `Q[r,k,m]`.
- Added `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md` with a comprehensive P0/P1/P2 backlog covering model flow, service, WIP, resources, solver, validation, evidence and documentation debt.
- Fixed explicit hierarchical `engine: heuristic`: constructive restarts are now evaluated independently by the full `hierarchical_v3` policy key instead of letting the low-level legacy weighted scalar select the final restart winner.
- Added strict `lot_sizing_policy` public preflight and explicit post-solve `lot_sizing_bounds` validation, including the package-level exact entry point.
- Locked the fail-fast safety guard for route-safe surplus combined with positive shared intermediate inventory; endogenous shared-inventory allocation remains future model work.
- Hardened priced shift-extension preparation before ordinary preflight: real boolean enable flag, positive horizon, chronological/non-overlapping nominal shifts, and revalidation of `_regular_shifts` on prepared scenarios.
- Hardened scenario preparation against Python-truthiness and falsey-structure bugs for `allow_unmet`, continuous capacity, production utility and shift extension.
- Hardened direct preprocessing APIs so they cannot bypass preparation contracts.
- Prevented silent preflight masking by rejecting fractional/non-finite shift and downtime timestamps before normalization rather than truncating them with `int()`.
- Validated freeze/baseline state before frozen jobs are materialized: finite/nonnegative freeze, freeze inside a positive horizon, finite baseline starts and valid baseline/fixed structures.
- Added focused regressions and contract docs for extension calendars, preparation booleans/structures and direct preprocessing.
- Synchronized current README, operations, validation, deployment, source traceability, data-issue, real-day validation, core model/configuration specs and simulator-roadmap documents with current v2.5/v5 semantics.
- Marked `docs/OPTIMIZER_V2.md` explicitly historical/superseded instead of allowing its v2.2 limitations to read as current behavior.
- Removed obsolete documentation claims that shared positive Final inventory and non-unit Final-stage coefficients are still public-solver fail-fast domains; native final-equivalent parity landed in 2.4.2-dev.
- No hosted full-suite pass is claimed for the current changes because GitHub Actions continues to fail before allocating a runner/steps (`steps=[]`, `runner_id=0`).

## 2.4.2-dev — Native final-equivalent service parity

- Exact MILP v5 now models customer shortage/surplus in final-equivalent product units.
- Shared positive usable Final inventory is allocated once by canonical route generation and is no longer solver-guarded.
- Non-unit Final-stage route coefficients are converted natively in exact service balance.
- Heuristic service-critical lot selection now uses the same allocated Final inventory and final-equivalent quantities.
- Independent policy audit, exact v5 and heuristic construction now share one customer-service definition.
- Removed the temporary public solver guard that rejected shared positive Final stock and Final-stage coefficients different from `1.0`.
- Added integration regressions exercising both exact and heuristic paths for shared Final stock and non-unit Final coefficients.
- Updated README, MODEL EN/FA, objective policy and configuration reference.

## 2.4.1-dev — Audit hardening and solver contracts

- Hardened validator against malformed/non-finite/tampered output rows, duplicate accounting and identity/timing errors.
- Hardened scenario preparation, capacity-tier validation and structural preflight.
- Normalized downtime/calendar state before job generation across solver paths.
- Added exact/approximate/partial lexicographic proof semantics and absolute stage-fixing tolerance.
- Preserved solver failure status instead of masking it as validation failure.
- Removed benchmark double-validation and clarified end-to-end timing.
- Added shared phase-admission wall budget to the hierarchical hybrid.
- Added hard-due exact-only public contract and auto exact forcing.
- Added fail-fast guard for unresolved restricted Heavy/Master-2 mixer scope.
- Added runtime/capacity benchmark tooling and synchronized core documentation.

## 2.4.0-dev — Exact hierarchical MILP v5 + policy-native search

- Added staged SciPy/HiGHS MILP v5 for the 13-level `hierarchical_v3` objective.
- Added exact service/fairness/production/tardiness/extension/emergency/contamination/weighing/heavy/stability/setup/makespan stages.
- Added policy-native hierarchical relocation, cross-machine relocation and pair-swap search.
- Kept LNS full-key policy-safe.
- Kept MILP v4 frozen for `legacy_weighted` reproducibility.
- Added benchmark profiles and exact proof ledger reporting.

## 2.2.0-dev — Objective semantics + documentation consolidation

- Introduced hierarchical service/fairness operational semantics and deterministic shared-intermediate allocation.
- Added shift-extension accounting, rolling-horizon stability semantics and documentation consolidation.
- Preserved historical scalar benchmarks as explicitly legacy behavior.

## 2.0.0-dev — Optimizer v2

- Added downtime-aware calendars, freeze/replanning, gap insertion, local/pair search, exact v4 pruning and deterministic synthetic backtesting.

## 1.0.0 — Initial parameterized APS model

- Initial A/B/C Banbury scheduling model, exact/heuristic paths, route/aging/eligibility/setup rules and independent validation.
