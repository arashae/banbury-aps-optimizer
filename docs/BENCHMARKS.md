# Benchmarks and Reproducibility

These benchmarks are regression/reproducibility assets. They are **not factory-performance claims** and are **not guaranteed production runtimes**.

The repository intentionally separates:

- frozen legacy-weighted exact/search benchmarks;
- current operational `hierarchical_v3` policy;
- current exact-v5 proof benchmarks;
- synthetic stress/backtest workloads;
- future real historical replay.

Do not compare scalar legacy objectives directly with hierarchical-v3 lexicographic policy keys.

Current audit/remediation status is in `AUDIT_PROGRESS_2026_09_22_FA.md`.

---

## 1. Small frozen exact benchmark

Scenario: `examples/scenario_small.yaml`

Purpose:

- legacy exact-MILP regression;
- feasibility/precedence/aging validation;
- reference for later exact formulations.

Frozen fixture uses:

```yaml
objective_mode: legacy_weighted
```

Historical established reference before current v5 work:

- jobs: 14;
- requested batches: 238;
- status: `OPTIMAL` under the then-current legacy formulation;
- MIP gap: 0;
- unscheduled batches: 0;
- tardiness: 0;
- objective: 108,603 in the recorded v3 legacy reference formulation;
- approximately 369 variables / 235 binaries / 777 constraints in the recorded tightened build;
- validator: zero errors in that recorded reference.

Earlier v1 model-size records (380 vars / 810 constraints / 2199 nonzeros) are historical and must not be mixed with later structural counts.

These numbers are **historical regression anchors**, not a current-v5 runtime/proof claim.

---

## 2. Large frozen stress benchmark

Scenario: `examples/scenario_stress.yaml`

Purpose:

- large-instance feasibility;
- lot limits/special spacing;
- machine eligibility;
- local-search regression;
- sequence-quality benchmarking.

Frozen fixture also uses `legacy_weighted`.

Recorded development reference:

- jobs: 52;
- requested batches: 1,739;
- initial gap-insertion scalar objective: 316,486;
- after insertion/relocation search: 216,142;
- after pair-swap: 215,981;
- recorded scalar-objective improvement: about 31.76%;
- heavy-A adjacencies: 2 -> 0 under the historical metric;
- sequence setup: 6,420 s -> 6,240 s;
- makespan: 216,165 s -> 215,669 s;
- unscheduled batches: 0;
- tardiness: 0;
- validator errors: 0 in the recorded run;
- development wall time roughly several seconds in that environment.

This is a historical heuristic/local-search result. No global optimality and no current-branch runtime claim is attached to it.

---

## 3. Why frozen fixtures stay legacy-weighted

Historical numbers remain useful only if their objective semantics do not move underneath them. Therefore hand-written legacy fixtures stay frozen to `legacy_weighted`.

Operational planning uses `hierarchical_v3`. Exercise current semantics through benchmark profiles or copied scenarios; do not rewrite frozen fixtures and then compare the new numbers with old scalar objectives.

---

## 4. Current hierarchical-v3 benchmark requirements

A current operational benchmark should report at least:

1. total customer-facing service shortage;
2. maximum normalized product shortage;
3. route-safe production utility when enabled;
4. total tardiness;
5. shift-extension tier/cost;
6. emergency assignment batches;
7. C-contamination metric;
8. weighing-relief and heavy-adjacency metrics with the current scope caveat clearly identified;
9. baseline machine changes;
10. baseline start-time deviation;
11. setup/cleaning seconds;
12. makespan;
13. solver engine/status;
14. exact proof ledger when applicable;
15. independent validator result;
16. whole-portfolio wall time and search-budget diagnostics.

A hierarchical candidate is compared by the documented lexicographic key, not by inventing a new weighted aggregate after the fact.

---

## 5. Current exact-v5 benchmark profile

Use `scripts/run_solver_benchmark.py` profile:

```text
hierarchical_exact
```

For an exact-v5 result, distinguish:

- `OPTIMAL_LEXICOGRAPHIC`: exact stage closure across the full hierarchy;
- `APPROXIMATE_LEXICOGRAPHIC_CLOSED`: all stages closed only under an explicitly permitted approximate criterion;
- `LEXICOGRAPHIC_LIMIT_REACHED`: feasible partial proof.

`allow_approximate_lexicographic_proof=true` is permission only. If all stages actually reach the exact criterion, the result remains exact.

Do not infer exactness from one final scalar or from the engine name. Use the stage ledger.

---

## 6. Current hybrid/LNS benchmark profiles

Profiles:

- `hierarchical_auto` — production routing behavior;
- `hierarchical_base` — forced hierarchical hybrid without LNS;
- `hierarchical_lns` — same forced hybrid path with LNS.

Base-vs-LNS comparison deliberately forces the same broad engine family so a small case does not silently route one profile to exact v5.

### Runtime contract

The hierarchical hybrid now uses one shared `solver_time_limit_sec` **phase-admission budget** across candidate generation and optional Local/Pair/LNS phases.

Benchmark output should record:

- requested candidate maximum;
- actually evaluated candidates;
- per-candidate/per-phase timing;
- whether budget was exhausted;
- final-phase overrun if an admitted phase finished after the configured budget;
- total `SolveResult.solve_seconds` for the whole portfolio.

This is not yet a preemptive hard deadline inside a running neighborhood.

---

## 7. Single-validation timing rule

`solve_auto(...)` already executes the independent release validator and stores the result under `kpis.validation`.

The benchmark runner reuses that embedded validation. It does **not** execute the full validator a second time after solve.

Therefore current benchmark wall time means one complete `solve_auto` execution including its internal policy audit and release validation; it is not inflated by duplicate validation.

---

## 8. Service-accounting benchmark guard

Canonical independent policy auditing now correctly handles:

- shared positive Final inventory without double-crediting it across products;
- non-unit Final-stage route coefficients in final-equivalent units;
- canonical direct/rework shortage quantities.

Native exact-v5 and heuristic search are still guarded for the first two edge domains. A current benchmark must **not bypass those guards**. The next service-accounting milestone is a crafted exact/heuristic/audit agreement suite followed by guard removal.

Intermediate shared inventory such as the documented BHLVX routes remains a separate supported generator/preprocessing concept.

---

## 9. Hard-due benchmark contract

`hard_due_dates:true` currently forces exact MILP under `engine:auto`; explicit heuristic/hybrid/local usage is rejected.

A hard-due benchmark should therefore report:

- exact feasibility/infeasibility;
- due bound after aging;
- exact proof state if feasible;
- validator hard-due result;
- runtime under the forced exact path.

Do not compare that with a heuristic that merely has high tardiness weight; those are different feasibility contracts.

---

## 10. Synthetic 42-day suite

The deterministic suite uses seed `1405` and six repeating regimes:

- normal;
- peak;
- downtime;
- tight due dates;
- shared BHLVX inventory;
- material-release delay.

It also supports disruption/replanning replay.

Archived compatibility results are intentionally named `legacy_compat` because they were generated through an archived compatibility runner, not the current v2.4.1/v5 operational stack.

Recorded compatibility reference:

- valid baseline schedules: 42/42;
- valid deeper-search schedules: 42/42;
- deeper search better on 41/42 days, one tie;
- mean legacy composite-score improvement: about 30.50%;
- total unscheduled batches: 32 -> 2;
- mean service level: 99.9577% -> 99.9976%;
- mean tardiness: 148,557 s/day -> 95,807 s/day;
- mean makespan: 197,102 s -> 189,427 s;
- mean setup: 5,890 s -> 5,934 s.

These are **archived regression evidence only**. They are not current-v5 benchmark results and not factory savings.

See `SYNTHETIC_BACKTESTING.md` and `SYNTHETIC_BACKTESTING_FA.md`.

---

## 11. Replanning negative control

The archived compatibility runner preserved all frozen jobs in only 1/6 disruption replays despite producing otherwise valid schedules. This negative result is intentionally preserved because it demonstrates the freeze defect that later semantics were designed to eliminate.

A current replanning benchmark must require:

- 100% frozen-job preservation;
- zero downtime overlap;
- zero validator errors on a solver-success result;
- no silent loss of mandatory/fixed work;
- explicit service/stability impact.

---

## 12. Heavy/Master-2 evidence caveat

Supplied source traceability describes the original consecutive heavy/semi-heavy preference as mixer-A-specific. Parts of current v3 exact/audit implementation use a broader Heavy-since-Master-2 state.

Until plant scope and semi-heavy semantics are confirmed:

- report the metric as an implementation diagnostic;
- do not claim it is a verified plant-wide KPI;
- do not use cross-version Heavy metric changes as a headline benchmark without stating which semantics were active.

---

## 13. Runtime reporting rules

Whenever reporting runtime, include:

- hardware/OS;
- Python/dependency versions;
- commit SHA;
- objective mode;
- engine/profile;
- seed/restart/local/LNS settings;
- scenario size;
- exact proof controls when applicable;
- timing scope;
- whether hybrid budget exhaustion/overrun occurred;
- validator outcome.

Development-machine timing is not an SLA.

---

## 14. Current CI evidence boundary

At the 2026-09-22 audit snapshot, observed private GitHub Actions jobs failed before allocating a runner/visible workflow step (`steps=[]`, `runner_id=0`) and produced no pytest log.

Therefore:

- this is not evidence that pytest failed;
- it is also not evidence that pytest passed;
- no current full-suite pass count should be published from those runs.

A trusted executed full regression suite on the benchmark/release commit is required before treating current branch benchmark outputs as release evidence.

---

## 15. Next benchmark milestones

1. trusted full regression execution on the current audited commit;
2. current small exact-v5 proof benchmark with commit/environment ledger;
3. current stress hierarchical-hybrid benchmark with shared-budget diagnostics;
4. current equal-path base-vs-LNS benchmark;
5. crafted service-accounting parity benchmarks followed by guard removal;
6. hard-due exact feasibility/runtime cases;
7. disruption/freeze benchmarks on current code;
8. Heavy/Master-2 benchmark only after rule scope is confirmed;
9. event-driven simulator policy benchmarks when the environment contract is stable;
10. 4–8 weeks of real historical replay against actual/planner schedules.
