# Deployment & Pilot Checklist

A schedule is not production-ready merely because it is mathematically feasible. This checklist is the release gate for moving from research prototype to shadow planning, pilot, and then operational use.

Current P0/P1/P2 engineering status is tracked in `AUDIT_PROGRESS_2026_09_22_FA.md`.

---

## Gate A — plant master data and rule semantics

- [ ] Every P0 field in `DATA_REQUIREMENTS_FA.md` has a source, owner and update cadence.
- [ ] Every P0 conflict in `DATA_ISSUES.md` is resolved or formally accepted as provisional.
- [ ] Processing times are confirmed by compound × mixer.
- [ ] Machine eligibility is signed off by Production/Process.
- [ ] Aging times are confirmed.
- [ ] Lot-size/priority limits are confirmed.
- [ ] Rework caps/mappings are confirmed.
- [ ] Cleaning/setup rules are confirmed.
- [ ] Routes and route-stage coefficients are versioned and approved.
- [ ] Shared-intermediate allocation policy is approved.
- [ ] The interpretation/units of BHLVX route-stage coefficients are approved.
- [ ] Heavy/Master-2 machine scope is explicitly confirmed (A-only vs broader scope).
- [ ] Semi-heavy participation in the weighing rule is explicitly confirmed.
- [ ] 420/440/460/480 capacity-tier semantics are confirmed.
- [ ] Overtime/shift-extension cost weights are calibrated or explicitly labeled relative.
- [ ] Production-surplus targets/caps and utility values are calibrated or explicitly labeled provisional.

---

## Gate B — live operational inputs

- [ ] Daily/end-of-day demand is loaded from the authoritative source.
- [ ] Product due times are available and interpreted consistently.
- [ ] Hard-vs-soft due policy is explicit for every operational run/profile.
- [ ] Usable inventory excludes Hold/Rejected/unaged/reserved/expired material.
- [ ] Shared Final inventory, if present across multiple products, is represented only after the current native solver parity gap is closed or formally excluded from deployment scope.
- [ ] Final-stage route coefficients used in deployment are within the currently supported native solver domain or the parity gap is closed.
- [ ] Material/weighing readiness is current.
- [ ] Mixer shifts/availability are current.
- [ ] Downtime/maintenance blocks are current.
- [ ] WIP is current.
- [ ] Baseline schedule is the last released schedule.
- [ ] Freeze horizon/in-progress jobs are represented correctly.
- [ ] Rework requests are current.
- [ ] Emergency-routing switches are explicitly controlled.

---

## Gate C — software/regression quality

- [ ] Full regression suite passes on a **trusted runner at the release commit**.
- [ ] No pass claim is based on a GitHub Actions run that failed before allocating visible steps/runner.
- [ ] `pytest -q` output is archived for the release commit.
- [ ] Input/preflight tests pass, including malformed/non-finite/reference cases.
- [ ] Independent validator mutation/identity/timing tests pass.
- [ ] Objective-policy/service-accounting tests pass.
- [ ] Exact-v5 proof-contract tests pass.
- [ ] Hard-due routing/feasibility tests pass.
- [ ] Downtime + shift-extension tier accounting tests pass.
- [ ] Hierarchical restart/search-budget tests pass.
- [ ] Benchmark single-validation/timing tests pass.
- [ ] Synthetic generator remains deterministic at the frozen seed.
- [ ] Dependency versions are captured.
- [ ] Release commit/tag is immutable and recorded.

### Current CI note

At the 2026-09-22 audit snapshot, observed hosted jobs were failing before runner/step allocation (`steps=[]`, `runner_id=0`) and produced no pytest log. This is not a pytest failure, but it is also **not a pass**. Gate C remains open until a trusted execution exists.

---

## Gate D — implementation-parity closure

Before autonomous deployment, every operational domain in scope must use one service/feasibility definition across generator, exact solver, heuristic search, objective audit and validator.

- [ ] Shared positive Final inventory across demanded products has native exact-v5 support and agrees with independent canonical service accounting, **or is formally excluded from deployment scope**.
- [ ] Non-unit Final-stage coefficients have native exact-v5 support and agree with the independent audit, **or are formally excluded from deployment scope**.
- [ ] Heuristic service-critical logic agrees with canonical final-equivalent service accounting for every deployment-domain route.
- [ ] Temporary service-accounting fail-fast guards are removed only after crafted exact/heuristic/audit agreement tests pass; otherwise guards stay enabled and deployment scope documents them.
- [ ] Hard-due operational policy is formally chosen: exact-only, or native heuristic support is implemented and regression-tested.
- [ ] If strict hybrid wall-clock SLA is required, inner Local/LNS loops are made deadline-aware or measured admission-budget overrun is explicitly accepted.
- [ ] Heavy/Master-2 implementation scope matches the plant-approved rule.

---

## Gate E — model validation/backtest

- [ ] At least 4–8 weeks of real historical replay completed.
- [ ] Model results compared with actual/planner schedules.
- [ ] Service shortage evaluated by product, not only globally.
- [ ] Maximum normalized product shortage reviewed.
- [ ] Tardiness/downstream starvation reviewed.
- [ ] Setup/cleaning reviewed.
- [ ] Emergency routing reviewed.
- [ ] Shift extension/overtime reviewed.
- [ ] Mixer utilization reviewed.
- [ ] Schedule stability/override count reviewed.
- [ ] Deliberate infeasibility scenarios tested.
- [ ] Machine-failure replanning tested.
- [ ] Delayed-material replanning tested.
- [ ] Freeze preservation tested.
- [ ] Hard-due infeasibility/feasibility cases tested if hard due is in deployment scope.
- [ ] Runtime measured on representative normal/peak/disruption days.
- [ ] Hybrid phase-admission budget overrun distribution measured if hybrid is operationally used.

---

## Gate F — objective-policy sign-off

- [ ] Planners accept demand-facing Final-equivalent shortage as the top service metric.
- [ ] Shared Final inventory allocation/accounting interpretation is accepted for the deployment domain.
- [ ] Shortage-balance metric (`max shortage/demand`) is reviewed and accepted or replaced.
- [ ] Route-safe surplus policy is reviewed and approved if enabled.
- [ ] Surplus target/cap and marginal utility values are approved.
- [ ] Tardiness priority is agreed.
- [ ] Hard-vs-soft due semantics are agreed.
- [ ] Overtime/shift-extension priority is agreed.
- [ ] Emergency-routing penalties are agreed.
- [ ] Heavy/Master-2 and semi-heavy semantics are agreed with explicit mixer scope.
- [ ] Replanning stability priorities are agreed.
- [ ] Setup/makespan remain lower priority than service/fairness/approved production utility/time stages.

---

## Gate G — shadow planning

- [ ] Model runs in parallel with planners without controlling production.
- [ ] Inputs are captured automatically/reliably.
- [ ] Differences between model and planner plan are reviewed daily.
- [ ] Override reason codes are captured.
- [ ] Repeated model/planner disagreements are classified as data, constraint, policy or solver-domain issues.
- [ ] No unresolved validator failures remain.
- [ ] No hidden manual data edits are required to make the model feasible.
- [ ] Temporary fail-fast guards, if still intentionally in scope, are surfaced clearly rather than bypassed.

---

## Gate H — operational release

- [ ] Operational solve-time SLA is agreed.
- [ ] First-feasible-plan SLA is agreed.
- [ ] Team understands exact-v5 shared stage budget vs hierarchical-hybrid phase-admission budget semantics.
- [ ] Maximum accepted replanning churn is agreed.
- [ ] Input/output snapshots are persisted for audit.
- [ ] Manual override workflow exists.
- [ ] Rollback/manual-planning procedure exists.
- [ ] Monitoring/alerting for data/solver/validator failure exists.
- [ ] Monitoring distinguishes solver infeasibility/error from validator rejection.
- [ ] Production, Planning, Process/Quality and project owner sign off.

---

## Release-stage definitions

### Research prototype

Model logic is being developed; no operational dependency.

### Shadow plan

Model runs on real data but humans control release decisions.

### Pilot

Planner may use model as decision support with mandatory review/override capability.

### Operational APS

Model output can be released through the approved workflow only after all relevant gates above are passed and the deployment scope explicitly excludes any still-guarded unsupported domain.

Until those gates are complete, treat the repository as a research/industrial prototype, not an autonomous production controller.
