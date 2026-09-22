# Documentation Map

This file is the entry point for repository documentation and identifies the current authoritative sources for model, objective, solver and deployment semantics.

## Historical correctness audit — 2026-09-18

The September 18 audit and remediation remain useful historical records:

- [Model and solver audit (فارسی)](AUDIT_MODEL_SOLVER_2026_09_18_FA.md)
- [Remediation record](AUDIT_REMEDIATION_2026_09_18_FA.md)

They describe defects/fixes at that point in repository history. They do **not** override current v2.4/v5 semantics documented below.

## Quick navigation

| Question | Current document |
|---|---|
| What problem/model is currently implemented? | `MODEL.md`, `MODEL_FA.md` |
| What is the current operational objective? | `OBJECTIVE_POLICY_V22.md` (filename retained; content is v3) |
| How do exact v5 and large-instance search work? | `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md` |
| How is the code structured? | `ARCHITECTURE.md` |
| Which config field controls what? | `CONFIGURATION.md` |
| Which data must be collected from the plant? | `DATA_REQUIREMENTS_FA.md` |
| Which plant values are ambiguous/provisional? | `DATA_ISSUES.md` |
| How do I run it operationally? | `OPERATIONS.md` |
| How is correctness tested? | `VALIDATION.md` |
| What must be true before production deployment? | `DEPLOYMENT_CHECKLIST.md` |
| What benchmark numbers are reproducible? | `BENCHMARKS.md`, `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md` |
| How do we validate a real one-day run? | `REAL_DAY_VALIDATION_AND_SOLVER_PROTOCOL_FA.md` |
| What did the earlier LNS comparison show? | `LNS_BENCHMARK_2026_09_20.md` |
| How was the synthetic suite created? | `SYNTHETIC_BACKTESTING.md`, `SYNTHETIC_BACKTESTING_FA.md` |
| What changed over versions? | `CHANGELOG.md` |
| What is the simulator/agent/RL direction? | `SIMULATOR_AGENT_ROADMAP_FA.md` |
| Which source/rule motivated an implementation? | `SOURCE_TRACEABILITY.md`, `LITERATURE.md` |
| Where is the presentation? | `presentations/banbury_aps_mathematical_model.pdf` |

The presentation is explanatory material. When presentation wording and current code documentation differ, use the authoritative documents below.

---

## Authoritative semantics — current version

Use these sources in this order when resolving disagreement:

1. **Model/constraint/solver semantics:** `MODEL.md`
2. **Operational objective accounting/order:** `OBJECTIVE_POLICY_V22.md`
3. **Exact/hybrid portfolio and proof semantics:** `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`
4. **Configuration contract:** `CONFIGURATION.md`
5. **Code architecture:** `ARCHITECTURE.md`
6. **Independent validation behavior:** `VALIDATION.md`
7. **Unresolved plant facts:** `DATA_ISSUES.md`
8. **Plant data acquisition:** `DATA_REQUIREMENTS_FA.md`
9. **Production release gate:** `DEPLOYMENT_CHECKLIST.md`

Historical benchmark/audit documents never override current model semantics.

---

## Current solver split

### Operational objective

```yaml
objective_mode: hierarchical_v3
```

The operational tuple is service shortage → shortage fairness → route-safe production utility → tardiness → shift-extension cost → emergency/C/weighing/heavy policy terms → stability → setup → makespan.

### Exact operational mode

Small/medium hierarchical instances can use staged **MILP v5**. It fixes each proved lexicographic stage before solving the next one.

- `OPTIMAL_LEXICOGRAPHIC` = every stage proved under configured proof criteria.
- `LEXICOGRAPHIC_LIMIT_REACHED` = valid incumbent/partial proof only.

### Large-instance operational mode

Large cases use hierarchical multi-start gap insertion followed by policy-native relocation/cross-machine search, policy-native pair swaps and optional policy-safe LNS.

### Frozen legacy benchmark mode

```yaml
objective_mode: legacy_weighted
```

MILP v4 remains frozen for reproducibility. Its `OPTIMAL` status proves only the legacy scalar objective.

---

## Important current safety guards

- Route-safe surplus generation currently requires `allow_unmet: true`; otherwise scenario preparation fails fast so optional surplus cannot silently become mandatory demand.
- Shift-extension tiers share one validated definition across exact and heuristic accounting: zero-cost regular tier, increasing unique extension sizes and nondecreasing costs.
- Exact service accounting enforces true shortage-vs-surplus complementarity per product; a product cannot simultaneously carry both in the v5 model.
- Every returned plan must pass the independent validator before operational release.

---

## Recommended reading order — technical reviewer

1. `README.md`
2. `MODEL.md`
3. `OBJECTIVE_POLICY_V22.md`
4. `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`
5. `ARCHITECTURE.md`
6. `CONFIGURATION.md`
7. `VALIDATION.md`
8. `BENCHMARKS.md`
9. `DATA_ISSUES.md`
10. `DATA_REQUIREMENTS_FA.md`
11. `DEPLOYMENT_CHECKLIST.md`

## Recommended reading order — Persian project/plant team

1. `MODEL_FA.md`
2. `OBJECTIVE_POLICY_V22.md`
3. `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md`
4. `DATA_REQUIREMENTS_FA.md`
5. `DATA_ISSUES.md`
6. `OPERATIONS.md`
7. `VALIDATION.md`
8. `DEPLOYMENT_CHECKLIST.md`
9. `SYNTHETIC_BACKTESTING_FA.md`
10. `SIMULATOR_AGENT_ROADMAP_FA.md`

---

## Benchmark/reproducibility rule

Frozen example scenarios may intentionally retain `legacy_weighted` so historical values remain comparable. Do not silently rewrite them. Use benchmark profiles such as `hierarchical_exact`, `hierarchical_auto`, `hierarchical_base` and `hierarchical_lns` to exercise current operational semantics.

Never compare engine-native scalar objective values across different objective modes. Hierarchical plans are compared by their lexicographic policy key and, for exact v5, by the per-stage proof ledger.

---

## Test/CI reporting rule

Do not infer a test pass from a solver implementation or from a GitHub workflow that failed before executing visible steps. A hosted run with `steps=null`/no logs is an infrastructure failure, not pytest evidence.

When reporting current regression status, cite an actually executed trusted test run and its commit. Historical audit test counts remain historical evidence only.

---

## Versioning rule

When model semantics change, update together:

- code;
- `scenario_template.yaml`;
- `MODEL.md` / `MODEL_FA.md`;
- `OBJECTIVE_POLICY_V22.md` when objective semantics change;
- `SOLVER_PORTFOLIO_AND_BENCHMARK_PROTOCOL.md` when solver/proof behavior changes;
- `CONFIGURATION.md`;
- regression tests;
- `CHANGELOG.md`;
- benchmark documentation when comparability changes.

Do not silently change the meaning of an existing benchmark. Freeze old behavior explicitly when reproducibility matters.

---

## Documentation quality rule

Every future feature should document:

1. plant/business meaning;
2. source or rationale;
3. configuration interface;
4. mathematical/algorithmic behavior;
5. validation/test coverage;
6. known limitations;
7. deployment/data requirements.

No operational rule should exist only in conversation history or an undocumented code path.
