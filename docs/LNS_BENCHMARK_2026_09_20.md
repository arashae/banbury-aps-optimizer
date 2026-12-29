# LNS benchmark — 2026-09-20

## Scope

This report compares the existing operational hybrid (`hierarchical_base`) with the new policy-safe large-neighborhood search profile (`hierarchical_lns`). Both use the same `hierarchical_v2` objective and the same input snapshot. LNS alternates tardy/latest, setup-boundary, product-route and machine-block destroy neighborhoods, fixes all other incumbent rows, and repairs through the existing gap-insertion constructor.

The run was executed locally from the implementation under review with Python 3 and SciPy 1.17.0. It is reproducibility/development evidence, not a production SLA or factory-performance claim.

## Results

| Scenario | Profile | Repetitions | Valid | Unscheduled batches | Tardiness (s) | Setup (s) | Makespan (s) | Wall time (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `scenario_small` | hierarchical_base | 2 | 2/2 | 0 | 0 | 1,500 | 126,910 | 0.273 median |
| `scenario_small` | hierarchical_lns | 2 | 2/2 | 0 | 0 | 1,500 | 126,910 | 0.287 median |
| `scenario_stress` | hierarchical_base | 1 | 1/1 | 0 | 0 | 6,240 | 215,669 | 6.785 |
| `scenario_stress` | hierarchical_lns | 1 | 1/1 | 0 | 0 | 6,240 | 215,669 | 7.205 |

## Interpretation

1. LNS preserved feasibility and independent-validator validity in every recorded run.
2. On these two already well-solved frozen scenarios, LNS tied the incumbent on all reported quality dimensions; it did not demonstrate a material improvement.
3. LNS added about 0.014 seconds on the small case and 0.421 seconds on the stress case. Therefore `lns_enabled` remains false by default.
4. The correct use is a time-budgeted profile for disrupted/replanning or setup-conflict cases, benchmarked against `hierarchical_base` with fixed seeds. It must be enabled only when it produces a non-worse policy key and the extra time is acceptable.

## Reproduction

```bash
python scripts/run_solver_benchmark.py \
  --scenario examples/scenario_small.yaml \
  --profiles hierarchical_base,hierarchical_lns \
  --repetitions 20 \
  --output-dir artifacts/bench-lns-small

python scripts/run_solver_benchmark.py \
  --scenario examples/scenario_stress.yaml \
  --profiles hierarchical_base,hierarchical_lns \
  --repetitions 20 \
  --output-dir artifacts/bench-lns-stress
```

For a result to support a deployment decision, record commit SHA, machine/OS, Python/dependency versions, seed, budget, validator outcome and the full lexicographic policy key. Do not use the legacy scalar objective to rank these two operational profiles.
