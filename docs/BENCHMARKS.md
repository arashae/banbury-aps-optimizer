# Benchmarks

These are reproducibility checks for the included scenarios, not guaranteed production runtimes.

## Small exact case

- Scenario: `examples/scenario_small.yaml`
- Jobs: 14
- Requested batches: 238
- Engine: exact SciPy/HiGHS MILP
- Status: `OPTIMAL`
- MIP gap: 0
- Unscheduled batches: 0
- Total tardiness: 0
- Development-machine solve time: about 0.18 s
- Recorded model size: 380 variables, 810 constraints, 2199 nonzeros
- Validator: valid, 0 errors

## Stress case

- Scenario: `examples/scenario_stress.yaml`
- Jobs: 52
- Requested batches: 1739
- Engine: hybrid multi-start scheduler
- Status: `HEURISTIC_FEASIBLE`
- Unscheduled batches: 0
- Total tardiness: 0
- Development-machine solve time: about 0.17 s
- Recorded makespan: 219,979 s
- Validator: valid, 0 errors

## Interpretation

The small case is an exact-model regression test. The stress case verifies that the fast path can construct a large validated schedule rapidly. Neither substitutes for historical plant-data backtesting.
