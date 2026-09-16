# Benchmarks

These are reproducibility checks for the included scenarios, not guaranteed production runtimes. Results below were measured on the development container; GitHub Actions on this private repository has intermittently failed before allocating runner steps, so the local benchmark is reported separately from CI status.

## Small exact case — v1 reference

- Scenario: `examples/scenario_small.yaml`
- Jobs: 14
- Requested batches: 238
- Engine: exact SciPy/HiGHS MILP
- Status: `OPTIMAL`
- MIP gap: 0
- Unscheduled batches: 0
- Total tardiness: 0
- Historical development-machine solve time: about 0.18 s
- Recorded v1 model size: 380 variables, 810 constraints, 2199 nonzeros
- Validator: valid, 0 errors

The v2 exact formulation adds safe preprocessing that removes calendar-impossible assignment/shift alternatives and sequence arcs that contradict transitive process precedence. The solver reports these counts under `kpis.preprocessing` so model-size improvements are auditable per scenario.

## Stress case — v1 versus v2

Scenario: `examples/scenario_stress.yaml`, 52 generated jobs representing **1,739 requested batches**, 100 multi-start restarts.

| Metric | v1 append-only heuristic | v2 gap-insertion heuristic | Change |
|---|---:|---:|---:|
| Unscheduled batches | 0 | 0 | unchanged |
| Total tardiness | 0 s | 0 s | unchanged |
| Makespan | 219,979 s | 216,165 s | **-3,814 s (-1.73%)** |
| Makespan improvement | — | **63.6 min** | better |
| Sequence setup | 6,240 s | 6,420 s | +180 s |
| Heavy adjacencies | 2 | 2 | unchanged |
| Weighted objective | 320,291 | **316,486** | **-3,805** |
| Development wall time | ~0.22 s | ~1.18 s | +~0.96 s |

The v2 schedule therefore trades roughly one additional second of compute for a **63.6-minute shorter production horizon** while preserving 100% batch service and zero tardiness in this stress instance. That trade is well inside the project's target of producing an operational plan in at most a few minutes.

## New v2 regression cases

`tests/test_replanning_v2.py` adds dedicated checks for:

- insertion around an immutable/fixed job rather than tail-only scheduling;
- planned machine downtime removal from effective capacity;
- baseline schedule freeze in rolling-horizon replanning;
- downtime behavior in exact-MILP mode;
- aging-driven tardiness larger than the production horizon without artificial MILP infeasibility;
- mandatory capacity shortage being reported as infeasible rather than a successful schedule.

## Interpretation

The small case remains the exact-model regression test. The stress case demonstrates that the large-instance v2 engine can improve schedule compactness while remaining extremely fast and independently validated. These synthetic/project-data benchmarks **do not replace historical plant replay**. Before production deployment, the model should be replayed on at least 4–8 weeks of actual demand, WIP, machine downtime, material readiness, realized mixing times, and planner interventions, then compared on service level, tardiness, setup/cleaning time, schedule stability, and runtime.
