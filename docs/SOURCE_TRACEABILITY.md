# Source Traceability

This document maps the supplied project material to model/configuration decisions. It is intended to make it possible to answer: **Where did this rule come from, and where is it implemented?**

When supplied sources conflict, or when code has evolved beyond what a source explicitly states, the difference is not silently reconciled; it is recorded in `DATA_ISSUES.md` and the selected provisional interpretation is explicit.

---

## 1. Main supplied project sources

The model was built from the supplied project package, including documents covering:

- Banbury planning constraints and program-presentation rules;
- compound characteristics, machine processing times and daily consumption figures;
- answers to supplementary data questions;
- compound production stages/routes and aging requirements;
- project proposal/objective description;
- presentation material;
- Excel parameter/constraint workbook;
- later objective-function note discussing shortage, coverage, soft constraints and shift-time cost.

The repository configuration/code is the executable implementation. Source documents remain the evidence/rationale for plant-specific rules; code evolution is not proof that a changed plant rule is factual.

---

## 2. Traceability matrix

| Source topic | Model interpretation | Implementation / config |
|---|---|---|
| Three Banbury mixers A/B/C | explicit machine set | `plant.yaml: machines` |
| Priority is a production lot/job | demand split into executable priorities | `core.py`, lot splitting |
| Multi-stage compound routes | ordered technology route | `plant.yaml: routes` |
| 8h aging on routine stages | lag between upstream completion and downstream start | compound `age_after_sec`, precedence constraints |
| Processing time by compound/mixer | machine-dependent duration | `plant.yaml: compounds.*.mix_sec` |
| Final not on A | hard eligibility | eligibility policy |
| BHLVX only A | hard eligibility | eligibility policy |
| C normal/rework compound restrictions | machine policy | `rules.c_normal_compounds`, `c_line_rework_compounds` |
| Emergency BINVX on C | explicit switch, not default eligibility | scenario emergency flag |
| Emergency line-rework on B | explicit switch | scenario emergency flag |
| Final max 60 / special max 8 | lot-size generation limits | `rules.*max_batches_per_priority` |
| BHLVX max 11 | lot-size limit | `rules.max_batches_per_priority.BHLVX` |
| CIKUX/DIKUX 20 vs older 30 note | provisional 20 with documented conflict | `plant.yaml`, `DATA_ISSUES.md` |
| Special 120-min separation | precedence/separation between generated priorities | `special_final_*` rules |
| Cleaning rules | embedded and transition setup capacity | `machine_duration`, `transition_setup` |
| Avoid heavy/semi-heavy consecutively on A | supplied source is A-specific; current v3 Heavy/Master-2 state scope is under reconciliation and must not be inferred as plant-confirmed global policy | `avoid_consecutive_on_A`, `weighing_*`, `DATA_ISSUES.md` |
| Master-2 relief between heavy work | later implementation interpretation built on weighing policy; exact machine scope/semi-heavy participation still requires plant confirmation | `weighing_heavy_masters`, v3 sequence-state logic, `DATA_ISSUES.md` |
| Line rework 30% rule | capped requested rework when parent mapping exists | `line_rework_daily_fraction` |
| Shared BHLVX consumption ratios | route-stage coefficients | `route_stage_coefficients` |
| Material/weighing readiness | release-time abstraction | `release_by_compound_sec` |
| Machine unavailable periods | downtime subtraction from calendar | `machine_downtime`, preprocessing |
| Two-hour/current-plan freeze concept | baseline/fixed jobs / freeze horizon | `baseline_schedule`, `freeze_until_sec`, `fixed_jobs` |
| Daily/end-of-day demand | current demand scope | `demand_by_product`, due times |
| Shift-level demand considered future | not currently a hard checkpoint | documented scope |
| 420/440/460/480 minutes | optional capacity extension tiers | `shift_extension_policy`, capacity/exact policy modules |
| Higher shift length should cost more | tier cost KPI/objective stage | shift extension policy |
| Balance deviations/shortages across compounds | normalized shortage fairness | `objective_policy.py`, MILP v5 |
| Shortage should dominate surplus/secondary benefit | strict lexicographic service-first policy | `hierarchical_v3` |
| Surplus up to a coverage target may have positive value | implemented only through finite route-safe production expansion after service/fairness; coefficients/target remain provisional | `production_utility_policy`, scenario preparation, v5/audit |
| Some restrictions can be soft | hard/soft policy separation | operational objective and emergency/sequence penalties |
| Exact hierarchy rather than one weighted scalar | current research/engineering implementation; not a new plant fact | MILP v5 staged lexicographic solve |

---

## 3. Source conflicts intentionally preserved

Important unresolved/conflicting points are maintained in `DATA_ISSUES.md`, including:

- 20 vs 30 batch cap for CIKUX/DIKUX;
- scope of routine Master production on B;
- missing C-specific times for some line rework;
- exact BHLVX ratio interpretation;
- written 30% rework rule vs conflicting numerical example;
- missing/uncertain daily GJKVW demand in supplied table;
- unknown parent for ZITVW;
- missing detailed inter-batch times;
- uncalibrated 440/460/480 shift-extension costs;
- exact machine scope and semi-heavy interpretation of the Heavy/Master-2 weighing rule;
- whether hard due dates require a future native heuristic implementation or remain exact-only operationally.

These must be resolved from plant owners before autonomous production use when they affect the actual operating domain.

---

## 4. Objective-note traceability

The later objective note presents three broad alternatives for demand/surplus handling:

1. penalize deviation from demand with shortage more costly than surplus;
2. reward surplus up to approximately two coverage periods and penalize after;
3. continue rewarding production after the coverage point to encourage maximum Banbury utilization.

It also discusses balancing shortages among compounds, modeling some restrictions as soft constraints, and adding cost for longer shift-time options.

The repository does **not** collapse those ideas into one weighted scalar. Current `hierarchical_v3` uses a stricter operational interpretation:

1. customer-facing shortage first;
2. normalized shortage fairness second;
3. only then finite, route-safe surplus utility;
4. tardiness, shift-extension and lower operational/stability/setup/makespan terms afterward.

Route-safe surplus is generated through the ordinary full route, so upstream work/aging/precedence are preserved. Utility coefficients and coverage targets are still provisional until calibrated with the plant.

The 2026-09-22 audit also identified two service-accounting edge domains—shared positive Final inventory across products and non-unit Final-stage coefficients—where the independent audit is correct but native exact/heuristic parity is still pending. Public solver entry points fail fast for those domains until the implementation is unified.

See `OBJECTIVE_POLICY_V22.md` and `AUDIT_PROGRESS_2026_09_22_FA.md`.

---

## 5. Literature traceability

The external literature review is documented separately in `LITERATURE.md`. Literature is used to support modeling/algorithm-design context, not to overwrite plant-specific operating rules.

Plant documents always control plant-specific eligibility, timing and route assumptions unless explicitly superseded by confirmed factory data.

---

## 6. Implementation-vs-source rule

A software feature may be stricter, safer or more general than the original note. That does not automatically make the broader interpretation a plant fact.

In particular:

- validator/preflight hardening is an engineering safety choice;
- exact lexicographic proof machinery is a solver-design choice;
- phase-admission wall budgeting is an operational-compute choice;
- a broader Heavy/Master-2 scope requires plant evidence before it can be treated as an authoritative production rule.

Where implementation and source scope differ, `DATA_ISSUES.md` must remain explicit until confirmed.

---

## 7. Traceability maintenance rule

When adding a new rule:

1. identify the plant/source basis or mark it as a research/engineering assumption;
2. document units and owner;
3. add/modify configuration or code;
4. add regression/validation coverage;
5. update this file and `DATA_ISSUES.md` if provisional;
6. update `MODEL.md` if semantics change.

No operational rule should exist only in conversation history or a code comment.
