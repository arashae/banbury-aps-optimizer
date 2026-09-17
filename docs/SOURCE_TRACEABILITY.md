# Source Traceability

This document maps the supplied project material to model/configuration decisions. It is intended to make it possible to answer: **Where did this rule come from, and where is it implemented?**

When supplied sources conflict, the conflict is not silently reconciled; it is recorded in `DATA_ISSUES.md` and the selected provisional interpretation is explicit in configuration.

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

The authoritative implementation source is the repository configuration/code; source documents are evidence/rationale, not executable logic.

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
| Avoid heavy/semi-heavy consecutively on A | soft sequencing preference | `avoid_consecutive_on_A`, objective policy |
| Line rework 30% rule | capped requested rework when parent mapping exists | `line_rework_daily_fraction` |
| Shared BHLVX consumption ratios | route-stage coefficients | `route_stage_coefficients` |
| Material/weighing readiness | release-time abstraction | `release_by_compound_sec` |
| Machine unavailable periods | downtime subtraction from calendar | `machine_downtime`, preprocessing |
| Two-hour/current-plan freeze concept | baseline/fixed jobs / freeze horizon | `baseline_schedule`, `freeze_until_sec`, `fixed_jobs` |
| Daily/end-of-day demand | current demand scope | `demand_by_product`, due times |
| Shift-level demand considered future | not currently a hard checkpoint | documented scope |
| 420/440/460/480 minutes | optional capacity extension tiers | `shift_extension_policy`, `shift_capacity.py` |
| Higher shift length should cost more | tier cost KPI | shift extension policy |
| Balance deviations/shortages across compounds | normalized shortage fairness | `objective_policy.py` |
| Shortage should dominate surplus/secondary benefit | lexicographic service-first policy | `hierarchical_v2` |
| Surplus up to coverage target may have small value | accepted concept, not yet route-safe implementation | `coverage_policy` fail-fast + roadmap |
| Some restrictions can be soft | hard/soft policy separation | operational objective and emergency/sequence penalties |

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
- uncalibrated 440/460/480 shift-extension costs.

These must be resolved from plant owners before autonomous production use.

---

## 4. Objective-note traceability

The later objective note presents three broad alternatives for demand/surplus handling:

1. penalize deviation from demand with shortage more costly than surplus;
2. reward surplus up to approximately two coverage periods and penalize after;
3. continue rewarding production after the coverage point to encourage maximum Banbury utilization.

It also discusses balancing shortages among compounds, modeling some restrictions as soft constraints, and adding cost for longer shift-time options.

The repository does **not** directly implement any of those three graphs as one scalar function. Instead, v2.2 uses a safer operational interpretation:

- demand-facing shortage first;
- normalized shortage balance second;
- tardiness and operational costs later;
- surplus/coverage deferred until full-route optional production is modeled safely.

See `OBJECTIVE_POLICY_V22.md` for the full rationale.

---

## 5. Literature traceability

The external literature review is documented separately in `LITERATURE.md`. Literature is used to support modeling/algorithm-design context, not to overwrite plant-specific operating rules.

Plant documents always control plant-specific eligibility, timing and route assumptions unless explicitly superseded by confirmed factory data.

---

## 6. Traceability maintenance rule

When adding a new rule:

1. identify the plant/source basis or mark it as a research assumption;
2. document units and owner;
3. add/modify configuration or code;
4. add regression/validation coverage;
5. update this file and `DATA_ISSUES.md` if provisional;
6. update `MODEL.md` if semantics change.

No operational rule should exist only in conversation history or a code comment.