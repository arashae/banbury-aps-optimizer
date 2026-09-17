# Deployment & Pilot Checklist

A schedule is not production-ready merely because it is mathematically feasible. This checklist is the release gate for moving from research prototype to shadow planning, pilot, and then operational use.

---

## Gate A — plant master data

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
- [ ] 420/440/460/480 capacity-tier semantics are confirmed.
- [ ] Overtime/shift-extension cost weights are calibrated or explicitly labeled relative.

---

## Gate B — live operational inputs

- [ ] Daily demand is loaded from the authoritative source.
- [ ] Product due times are available and interpreted consistently.
- [ ] Usable inventory excludes Hold/Rejected/unaged/reserved/expired material.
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

- [ ] Full regression suite (currently 29 tests) passes on a trusted runner.
- [ ] CI failure is not an infrastructure-only unresolved state.
- [ ] `pytest -q` output is archived for the release commit.
- [ ] Input preflight tests pass.
- [ ] Independent validator tests pass.
- [ ] Objective-policy tests pass.
- [ ] Downtime + shift-extension tier accounting test passes.
- [ ] Hierarchical restart-selection test passes.
- [ ] Synthetic generator remains deterministic at frozen seed.
- [ ] Dependency versions are captured.
- [ ] Release commit/tag is immutable and recorded.

---

## Gate D — model validation/backtest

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
- [ ] Runtime measured on representative normal/peak/disruption days.

---

## Gate E — objective-policy sign-off

- [ ] Planners accept demand-facing Final shortage as the top service metric.
- [ ] Shortage-balance metric (`max missing/demand`) is reviewed and accepted or replaced.
- [ ] Tardiness priority is agreed.
- [ ] Overtime/shift-extension priority is agreed.
- [ ] Emergency-routing penalties are agreed.
- [ ] Heavy/semi-heavy sequencing preference is agreed.
- [ ] Replanning stability penalties are agreed.
- [ ] Setup/makespan remain lower priority than service.
- [ ] Coverage/surplus policy remains disabled until route-safe implementation and sign-off.

---

## Gate F — shadow planning

- [ ] Model runs in parallel with planners without controlling production.
- [ ] Inputs are captured automatically/reliably.
- [ ] Differences between model and planner plan are reviewed daily.
- [ ] Override reason codes are captured.
- [ ] Repeated model/planner disagreements are classified as data, constraint, or policy issues.
- [ ] No unresolved validator failures remain.
- [ ] No hidden manual data edits are required to make the model feasible.

---

## Gate G — operational release

- [ ] Operational solve-time SLA is agreed.
- [ ] First-feasible-plan SLA is agreed.
- [ ] Maximum accepted replanning churn is agreed.
- [ ] Input/output snapshots are persisted for audit.
- [ ] Manual override workflow exists.
- [ ] Rollback/manual-planning procedure exists.
- [ ] Monitoring/alerting for data/solver/validator failure exists.
- [ ] Production, Planning, Process/Quality and project owner sign off.

---

## Release-stage definitions

### Research prototype
Model logic is being developed; no operational dependency.

### Shadow plan
Model runs on real data but humans ignore/control release decisions.

### Pilot
Planner may use model as decision support with mandatory review/override capability.

### Operational APS
Model output can be released through the approved workflow after all gates above are passed.

Until the release gates are complete, treat the repository as a research/industrial prototype, not an autonomous production controller.