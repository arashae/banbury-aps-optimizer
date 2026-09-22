# Deployment & Pilot Checklist — current v2.5 line

A mathematically feasible schedule is not automatically production-ready. This checklist is the release gate from research → shadow → pilot → operational APS.

Current detailed backlog: `docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`.

## Gate A — plant master data and rule semantics

- [ ] Every P0 field has source/owner/update cadence.
- [ ] CIKUX/DIKUX cap confirmed.
- [ ] Routine Master scope on B confirmed.
- [ ] C-specific line-rework times confirmed; no unapproved fallback.
- [ ] BHLVX coefficients/units confirmed.
- [ ] 30% rework rule reconciled with conflicting example.
- [ ] GJKVW demand source confirmed.
- [ ] ZITVW parent mapping resolved if relevant.
- [ ] Inter-batch gaps confirmed.
- [ ] Setup/cleaning matrix confirmed.
- [ ] Heavy/Master-2 mixer scope confirmed.
- [ ] Semi-heavy semantics confirmed.
- [ ] Emergency routing limits/authorization confirmed.
- [ ] Contamination rules confirmed as soft vs hard.
- [ ] 420/440/460/480 semantics confirmed.
- [ ] Extension costs calibrated or explicitly relative.

## Gate B — model-contract decisions

Before autonomous deployment, the following redesign choices must be fixed for the operating scope:

- [ ] priority identity vs machine sequence position is explicit;
- [ ] joint variable lot sizing decision accepted/rejected formally;
- [ ] shared inventory allocation policy vs joint optimization decided;
- [ ] service demand checkpoint granularity decided;
- [ ] WIP/running lot identity contract decided;
- [ ] material-flow/partial-consumption semantics decided;
- [ ] aging granularity (priority vs batch/sublot) decided;
- [ ] continuous capacity + overtime pricing semantics decided;
- [ ] objective hierarchy plant/planner approved.

Current proposed foundation: `docs/MODEL_FOUNDATION_DRAFT_FA.md`.

## Gate C — live operational inputs

- [ ] authoritative demand feed;
- [ ] due/checkpoint timestamps consistent;
- [ ] usable inventory excludes hold/rejected/unaged/reserved/expired stock;
- [ ] WIP/running state current;
- [ ] material/weighing readiness current;
- [ ] shifts/availability current;
- [ ] downtime/maintenance current;
- [ ] baseline is last released plan;
- [ ] freeze/fixed/running commitments represented correctly;
- [ ] rework requests current;
- [ ] emergency switches controlled and auditable.

### Note on service-accounting domains

Shared positive Final inventory and non-unit Final-stage coefficients are now natively supported in exact v5, heuristic service-priority logic and independent final-equivalent audit. The old deployment exclusion/temporary guard for these two domains is obsolete.

What remains open is **joint allocation of shared inventory**, not final-equivalent accounting parity.

## Gate D — software/regression quality

- [ ] full regression suite actually executes and passes on trusted runner at release commit;
- [ ] pytest output archived;
- [ ] no pass claim from runs with `steps=[]`/`runner_id=0`;
- [ ] input/preflight tests pass;
- [ ] continuous-window tests pass;
- [ ] min/max lot-sizing tests pass;
- [ ] final-equivalent service tests pass;
- [ ] exact-v5 proof tests pass;
- [ ] explicit hierarchical heuristic policy-selection test passes;
- [ ] hard-due tests pass;
- [ ] replanning/freeze tests pass;
- [ ] validator mutation/negative tests pass;
- [ ] benchmark/reporting tests pass;
- [ ] dependency versions captured;
- [ ] release commit/tag immutable.

## Gate E — implementation parity / validator parity

For every deployment-domain rule:

- [ ] generator and solver use the same semantics;
- [ ] heuristic/search uses the same semantics;
- [ ] objective audit uses the same semantics;
- [ ] independent validator checks the same hard rule;
- [ ] crafted regression exists.

Specific open items:

- [ ] min/max lot policy has explicit preflight + validator rule;
- [ ] material-flow/orphan-upstream conservation is independently validated after redesign;
- [ ] resource capacities added to model also receive validator checks;
- [ ] WIP/persistent lot identity receives validator checks;
- [ ] hard-due operational policy remains explicit;
- [ ] Heavy/Master-2 implementation matches confirmed plant scope.

## Gate F — runtime and solver policy

- [ ] runtime matrix executed on target hardware at release commit;
- [ ] CPU/RAM/peak RSS recorded;
- [ ] exact proof behavior measured by workload size;
- [ ] auto-router thresholds calibrated empirically;
- [ ] initial-plan SLA agreed;
- [ ] replan SLA agreed;
- [ ] hybrid budget overrun distribution measured;
- [ ] if hard wall deadline required, deadline-aware implementation/process boundary exists;
- [ ] hard-due large scenarios have an accepted operational strategy.

## Gate G — historical/model validation

- [ ] at least 4–8 weeks historical replay;
- [ ] normal/peak/downtime/material-delay cases;
- [ ] hard-due cases if in scope;
- [ ] shared-inventory competition;
- [ ] surplus + shared inventory;
- [ ] non-unit coefficients;
- [ ] min/max lot sensitivity;
- [ ] replanning with real WIP;
- [ ] machine failure replanning;
- [ ] frozen commitment preservation;
- [ ] comparison with planner/actual schedules;
- [ ] per-product service failures visible, not hidden by aggregate KPI.

## Gate H — objective-policy sign-off

- [ ] service shortage definition accepted;
- [ ] time-phased vs end-of-day service accepted;
- [ ] fairness definition accepted/replaced;
- [ ] surplus/coverage location in hierarchy accepted;
- [ ] surplus target/cap/marginal utility calibrated;
- [ ] tardiness priority accepted;
- [ ] hard-vs-soft due semantics accepted;
- [ ] overtime priority accepted;
- [ ] emergency/contamination priority accepted;
- [ ] Heavy/Master-2 semantics accepted;
- [ ] stability/setup/makespan order accepted.

## Gate I — shadow planning

- [ ] runs on real inputs without controlling production;
- [ ] planner compares model vs manual plan daily;
- [ ] override reason codes captured;
- [ ] repeated disagreements classified: data / model / policy / solver;
- [ ] no unresolved validator failures;
- [ ] no hidden manual data edits required for feasibility;
- [ ] all provisional assumptions surfaced in review.

## Gate J — operational release

- [ ] approved input/output snapshot retention;
- [ ] manual override workflow;
- [ ] rollback/manual-planning procedure;
- [ ] monitoring for stale/missing data;
- [ ] monitoring distinguishes solver failure from validator rejection;
- [ ] incident/replan procedure tested;
- [ ] Planning sign-off;
- [ ] Production sign-off;
- [ ] Process/Quality sign-off;
- [ ] project owner sign-off.

## Release stages

### Research prototype

Model under development; no production dependency.

### Shadow plan

Real data, humans control all release decisions.

### Pilot

Planner may use model as decision support with mandatory review/override.

### Operational APS

Only after all gates relevant to the declared deployment scope are closed or explicitly risk-accepted by the responsible owners.
