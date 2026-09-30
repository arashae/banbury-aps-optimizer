# Constraint verification

Twenty probes, each one asking a single question about one model constraint:
**does it activate, does it hold, and can it actually be reached?**

```
python scripts/verify_model_constraints.py            # one engine, with detail
python scripts/verify_model_constraints.py --matrix   # every probe x every engine
python scripts/verify_model_constraints.py --only 14 16
```

`tests/test_constraint_verification.py` runs the same probes in CI and asserts the
outcome, so one broken constraint cannot hide behind an aggregate pass.

## The four statuses

| Status | Meaning |
|---|---|
| `enforced` | The probe made the constraint reachable, tried to break it, and the solver respected it. |
| `refused` | The engine named the missing rule and declined. Correct behaviour, but that input cannot use that engine yet. |
| `vacuous` | The precondition never occurred. **Not a pass** — the constraint is untested. |
| `absent` | The precondition occurred and the answer is wrong. Always fails the build. |

`vacuous` is separated from `enforced` on purpose. A rule that fires on no data
looks identical to a healthy rule in a pass/fail total, which is exactly how the
two findings below survived the previous test suite.

## Current matrix

| # | Constraint | v5 | v6 | heuristic |
|---|---|---|---|---|
| 1 | Batch and activation: every lot inside its physical cap | enforced | refused | enforced |
| 2 | No machine runs two jobs at once, each job once | enforced | enforced | enforced |
| 3 | Sequential activation: no idle time before a runnable priority | enforced | refused | enforced |
| 4 | Completion time: Q-1 inter-batch gaps | enforced | enforced | enforced |
| 5 | Changeover: sequence-dependent setup | enforced | enforced | enforced |
| 6 | Inventory availability: a stage starts after its feeder | enforced | refused | enforced |
| 7 | Initial inventory offsets demand | enforced | enforced | enforced |
| 8 | Ageing: full rest before the consumer | enforced | refused | enforced |
| 9 | Consumption: opening stock spent once | enforced | enforced | enforced |
| 10 | Hard downtime: no job inside an outage | enforced | enforced | enforced |
| 11 | Soft downtime rejected, not ignored | enforced | enforced | enforced |
| 12 | CIKUX/DIKUX capped at 20 batches on A | enforced | refused | enforced |
| 13 | BHLVX capped at 11 batches, A only | enforced | enforced | enforced |
| 14 | Special finals: 8-batch cap and 7200s separation | enforced | refused | enforced |
| 15 | Two ZFLAP batches between Final and Master on B | enforced | enforced | enforced |
| 16 | FCQRW cleaning before CCQRW/CKUW on B | enforced | refused | enforced |
| 17 | Line rework: 30% cap, B only by licence | enforced | enforced | enforced |
| 18 | ZFLAP cleaning after AHSUW/AHTUW on C | enforced | enforced | enforced |
| 19 | CQR/900 family reachable from a route | **absent** | **absent** | **absent** |
| 20 | Bladder route demand is schedulable | **absent** | **absent** | **absent** |

Totals: v5 `enforced=18 absent=2`, heuristic `enforced=18 absent=2`,
v6 `enforced=11 refused=7 absent=2`.

## Findings

### 1. exact v6 silently violated the 120-minute special-final separation

Constraint 14 asks for an 8-batch cap **and** a 7200-second separation between
consecutive lots of `GIKUW`. v6 enforced the cap and ignored the separation:

```
v5:  460 -> 7740 -> 15020 -> 22300     (7200s apart, correct)
v6:  380 ->  520 ->   780 ->   920     (60s apart, rule broken)
```

`milp_v6.py` and the joint-Q model it delegates to never read
`rules.special_final_min_separation_sec`. Every other engine enforces it through
precedence lag (`time_bounds.precedence_lag`), which v6 does not use because it
builds its own per-slot operations rather than a shared precedence graph. The
constraint it would need is a chain between consecutive slots of one compound.

The fix applied here is not the missing constraint. It is a refusal:
`exact_v6` now raises when a special-final compound would need more than one lot,
because returning a schedule that breaks a plant rule is worse than declining.
A single-lot case still solves, since nothing separates. Implementing the chain
constraint is the follow-up.

### 2. The CQR/900 family is in no route, so constraint 16 can never fire from demand

Ten compounds appear in `plant.yaml` but in no route:

```
CCQRW CKUW DCQRW DKUW EKUW FCQRW GCQRW GKUW GPCQRW GPKUW
```

Nothing generates a job for them, so the FCQRW-before-CCQRW cleaning rule is
unreachable on every engine. `direct_requirements` can reach it, but
`exact_v6` rejects that input. The surcharge arithmetic is correct — probe 16
verifies `qty x 360 + one 240s FCQRW cleaning per priority` — it simply has no
production path. This needs a route, which is a plant question, not a code fix.

### 3. The bladder route cannot be demanded at all

`generate_jobs` raises for any demand whose route does not end in a `Final`
compound, so `demand_by_product: {MSL: n}` fails outright:

```
demand for 'MSL' requires a Final compound; route ends with 'GMSLW' of type 'MSL'
```

The 14-day bladder maintenance cycle is therefore not merely unimplemented; the
family is unreachable. A user asking for bladder output gets an exception rather
than a plan.

Findings 2 and 3 are plant-data gaps, asserted explicitly in
`KNOWN_PLANT_GAPS` so that fixing either one fails the test on purpose and forces
the list to be updated.

### 4. The independent validator cannot audit exact v6 output

`validation.validate_result` reports 29 `coverage` / `unknown_job` errors on a
correct v6 schedule. v6 names rows `V6__IKU::S3::GIKUW__K1` where the shared job
model uses `IKU__S3__GIKUW__L1`. The result is sound but unauditable, which
removes the safety net that is supposed to catch exactly this class of problem.

## Two traps found while building this

**A false hard-downtime violation.** Calling `milp_v6.solve` directly made
`machine_downtime` disappear, because v6 reads `scenario["shifts"]` and relies on
the caller having already subtracted outages via `normalized_scenario`. The probe
reported jobs running inside a 2-hour outage. The production path is correct; the
harness was wrong. Every probe now goes through the public entry point.

**Cleaning is per priority, not per batch.** Probe 16 initially expected
`qty x (mix + FCQRW)` and flagged a correct schedule of 960s for two batches. The
model charges one FCQRW per priority, which is the right reading of "washing
before CCQRW"; the probe was wrong. Worth confirming with the plant: a 6-batch
CCQRW priority is cleaned once, not six times.

## Why probes instead of the existing suite

The suite has 374 tests and all of them passed while constraint 14 was broken in
one engine and constraints 16 and 19 were unreachable everywhere. Aggregate green
was hiding three real gaps because no test asserted *reachability*. Every probe
here therefore reports vacuity as its own outcome instead of passing silently.
