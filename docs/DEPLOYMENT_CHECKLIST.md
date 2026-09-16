# Deployment & Pilot Checklist

A schedule is not production-ready merely because it is mathematically feasible. Use this checklist as the release gate.

## Gate A — plant master data
- [ ] Every P0 item in `DATA_REQUIREMENTS_FA.md` has an owner and source.
- [ ] All P0 conflicts in `DATA_ISSUES.md` are resolved or formally accepted as provisional.
- [ ] Processing times are confirmed by machine/compound.
- [ ] Machine eligibility is signed off by Production/Process.
- [ ] Aging, lot-size, rework and cleaning rules are signed off.
- [ ] Routes and coefficients are versioned.

## Gate B — live operational inputs
- [ ] Demand and real due times are loaded.
- [ ] Usable inventory excludes Hold/Rejected/unaged/reserved material.
- [ ] Material/weighing readiness is loaded.
- [ ] Mixer availability/downtime is current.
- [ ] WIP and baseline/frozen jobs are loaded.
- [ ] Rework quantities and emergency switches are explicitly set.

## Gate C — validation/backtest
- [ ] At least 4 weeks of historical replay completed.
- [ ] Validator error count is zero for released plans.
- [ ] Deliberate infeasibility tests were performed.
- [ ] Machine failure and delayed-material replanning were tested.
- [ ] Runtime was measured on representative peak days.
- [ ] Planner-approved schedules and model schedules were compared on service, tardiness, setup, utilization, overtime and stability.

## Gate D — operational release
- [ ] Objective weights were calibrated with planners.
- [ ] Auto exact/heuristic threshold was benchmarked on deployment hardware.
- [ ] An operational time limit and first-feasible SLA are agreed.
- [ ] Override reason codes are captured.
- [ ] Input and output snapshots are stored for audit.
- [ ] Rollback/manual-planning procedure exists.
- [ ] Production, Planning and Quality sign off.

Until all release gates are passed, use the system in shadow/pilot mode.
