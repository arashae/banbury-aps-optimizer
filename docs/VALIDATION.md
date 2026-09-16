# Validation Strategy

## 1. Automated regression tests

`pytest` verifies:

- exact small case reaches `OPTIMAL`;
- stress case returns a feasible schedule;
- included benchmarks have no unscheduled demand;
- benchmark tardiness is zero;
- GIKUW lot-size and 120-minute spacing are respected;
- Final compounds are not assigned to A;
- BHLVX is assigned only to A under default policy.

Run:

```bash
pip install -r requirements-dev.txt
pytest
```

## 2. Independent schedule validator

`validate_result(...)` checks machine eligibility, calendar containment, sequencing/setup feasibility, route precedence, aging, lot-size limits, special spacing, and requested/scheduled/unscheduled accounting.

## Current benchmark

- Small: 14 jobs / 238 batches, HiGHS `OPTIMAL`, 0 validation errors.
- Stress: 52 jobs / 1739 batches, `HEURISTIC_FEASIBLE`, 0 validation errors.

These are formulation/regression checks, not proof that plant calibration is complete.

## Required production acceptance

1. Backtest with historical demand, inventory and downtime.
2. Compare with planner-approved schedules.
3. Resolve P0 data ambiguities.
4. Perform deliberate infeasibility tests.
5. Test replanning after machine failure and delayed material release.
6. Measure runtime on representative peak days.
7. Agree KPI tolerances with Production/Quality/Planning.
