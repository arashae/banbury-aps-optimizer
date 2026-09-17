# Benchmarks and Reproducibility

These benchmarks are regression/reproducibility assets. They are **not factory-performance claims** and are **not guaranteed production runtimes**.

The repository intentionally separates:

- frozen legacy-weighted exact/search benchmarks;
- operational `hierarchical_v2` policy;
- synthetic stress/backtest workloads;
- future real historical replay.

Do not compare scalar legacy objectives directly with hierarchical-v2 lexicographic policy keys.

---

## 1. Small exact benchmark

Scenario: `examples/scenario_small.yaml`

Purpose:

- exact-MILP regression;
- feasibility/precedence/aging validation;
- reference for future exact formulations.

Frozen configuration uses:

`objective_mode: legacy_weighted`

Historical established reference before MILP v4 changes:

- jobs: 14;
- requested batches: 238;
- status: `OPTIMAL`;
- MIP gap: 0;
- unscheduled batches: 0;
- tardiness: 0;
- objective: 108,603 in the v3 reference formulation;
- approximately 369 variables / 235 binaries / 777 constraints in the v3 tightened build;
- validator: zero errors.

Earlier v1 model-size records (380 vars / 810 constraints / 2199 nonzeros) are historical and should not be mixed with the v3/v4 structural counts.

Exact v4 introduces additional precedence-bound pruning; its runtime/model-size should be reported only after a trusted full benchmark run.

---

## 2. Large stress benchmark

Scenario: `examples/scenario_stress.yaml`

Purpose:

- large-instance feasibility;
- lot limits/special spacing;
- machine eligibility;
- local-search regression;
- sequence-quality benchmarking.

Frozen configuration also uses:

`objective_mode: legacy_weighted`

Established development reference:

- jobs: 52;
- requested batches: 1,739;
- initial gap-insertion objective: 316,486;
- after insertion/relocation search: 216,142;
- after pair-swap: 215,981;
- total scalar-objective improvement: about 31.76%;
- heavy A adjacencies: 2 -> 0;
- sequence setup: 6,420 s -> 6,240 s;
- makespan: 216,165 s -> 215,669 s;
- unscheduled batches: 0;
- tardiness: 0;
- validator errors: 0;
- development wall time for the complete post-optimization pass was roughly several seconds (about 5 s in the recorded development run).

This is a heuristic/local-search result. No global optimality is claimed.

---

## 3. Why benchmark scenarios stay legacy-weighted

Historical benchmark numbers are useful only if their objective semantics remain stable. The repository therefore freezes the hand-written exact/stress scenarios to `legacy_weighted`.

Operational planning should use `hierarchical_v2`, but its output must be compared with a lexicographic KPI tuple rather than old scalar objective values.

---

## 4. Hierarchical-v2 benchmark requirements

A proper operational benchmark should report at least:

1. total demand-facing shortage batches;
2. maximum normalized product shortage;
3. total tardiness;
4. shift-extension tier/cost;
5. emergency assignment batches;
6. heavy/semi-heavy adjacency count;
7. baseline machine changes;
8. baseline start-time deviation;
9. setup/cleaning seconds;
10. makespan;
11. validator error count;
12. solve time.

A candidate is better only according to the documented lexicographic policy, not by inventing a new weighted aggregate after the fact.

---

## 5. Synthetic 42-day suite

The deterministic suite uses seed `1405` and six repeating regimes:

- normal;
- peak;
- downtime;
- tight due dates;
- shared BHLVX inventory;
- material-release delay.

It also supports disruption/replanning replay.

Archived compatibility reference results are intentionally named `legacy_compat` because they were generated through the archived compatibility runner, not the current full v2.2 operational stack.

Recorded compatibility reference:

- valid baseline schedules: 42/42;
- valid deeper-search schedules: 42/42;
- deeper search better on 41/42 days, one tie;
- mean legacy composite-score improvement: about 30.50%;
- total unscheduled batches: 32 -> 2;
- mean service level: 99.9577% -> 99.9976%;
- mean tardiness: 148,557 s/day -> 95,807 s/day;
- mean makespan: 197,102 s -> 189,427 s;
- mean setup: 5,890 s -> 5,934 s (slightly worse and intentionally documented).

These numbers are **regression evidence only**, not current-v2.2 results and not factory savings.

See `SYNTHETIC_BACKTESTING.md` and `SYNTHETIC_BACKTESTING_FA.md`.

---

## 6. Replanning negative control

The archived compatibility runner preserved all frozen jobs in only 1/6 disruption replays despite producing otherwise valid schedules. This negative result is preserved intentionally because it demonstrates the defect that the v2 freeze/fixed-job semantics were designed to eliminate.

A current replanning benchmark must require:

- 100% frozen-job preservation;
- zero downtime overlap;
- zero validator errors;
- no silent loss of mandatory/fixed work.

---

## 7. Runtime reporting rules

Whenever reporting runtime, include:

- hardware/OS;
- Python/dependency versions;
- commit SHA;
- objective mode;
- engine;
- seed/restart/local-search settings;
- scenario size;
- whether time includes preprocessing/validation.

Development-machine timing is not an SLA.

---

## 8. Current CI caveat

The private hosted GitHub runner has repeatedly produced failed jobs with no allocated visible steps (`steps=null`). Therefore the repository does not claim a full current v2.2 CI pass until pytest executes on a trusted runner.

This infrastructure problem does not invalidate established local/reference results, but it prevents treating the hosted CI badge alone as release evidence.

---

## 9. Next benchmark milestones

1. full trusted 27-test run on the v2.2 branch/main;
2. frozen exact v3 vs v4 comparison on model size/runtime/gap;
3. staged lexicographic MILP v5 comparison against hierarchical hybrid;
4. route-safe coverage-policy benchmarks;
5. event-driven simulator policy benchmarks (greedy/look-ahead/beam/MCTS/RL);
6. 4–8 weeks of real historical replay against actual planner schedules.