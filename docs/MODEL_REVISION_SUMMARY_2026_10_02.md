# Model Revision & Audit Documentation (October 2026)

## 1. Overview & Context

This document records the comprehensive audit and mathematical model alignment performed against the official plant documents:
- Mathematical Model Document: `مدل_ریاضی_بنبوری_نسخه_نهایی_استاد.docx`
- Final Model Formulation: `نسخه نهایی مدل.pdf`
- APS Planning Methodology & Constraints: `روش ارائه برنامه بنبوری و محدودیت ها - 14050226 (1).pdf`
- Plant Parameters Workbook: `اطلاعات مورد نیاز مدل_سازی (1).xlsx`
- Optimization Presentation: `ارایه بهینه سازی (1).pptx`
- Final Project Proposal: `پروپزال نهایی (1).docx`

---

## 2. Core Mathematical Alignment & Implemented Formulations

### 2.1 Endogenous Special Finals Separation (§9.10–§9.11)
- **Rule**: Consecutive lots of special final compounds ($c \in \{\text{GIKUW}, \text{GILUW}, \text{GJKVW}\}$) on Mixer B must be separated by at least $\tau^{\text{sep}} = 7,200\text{ s}$ (120 minutes), and each lot is capped at $Q_{\max} = 8$ batches.
- **Previous Status in exact v6**: Refused multi-lot instances via `ValueError`.
- **New Formulation in `banbury_aps/milp_v6.py`**:
  For consecutive priority slots $(r, k)$ and $(r, k+1)$ of the same special final operation on Mixer B:
  $$S_{r, k+1} - E_{r, k} - (H + \tau^{\text{sep}}) Y_{r, k+1} \ge -H$$
  where $S_{r, k+1}$ is the start time of the subsequent lot, $E_{r, k}$ is the completion time of the preceding lot, $Y_{r, k+1} \in \{0, 1\}$ is the activation binary variable, and $H$ is the scheduling horizon.
- **Symmetry-Breaking**:
  Forbidden backward transition arcs are enforced in the machine sequence model between slots of the same compound on Mixer B to eliminate symmetric orderings.
- **Result**: Probe 14 in `scripts/verify_model_constraints.py` transitioned from `refused` to **`enforced`**.

### 2.2 Maximum Aging and Material Expiry (§7.6)
- **Rule**: Downstream intermediate consumption must not exceed the maximum aging limit $a_u^{\max}$ from the feeder completion, nor exceed opening inventory lot expiry dates $d_l^{\exp}$.
- **Formulation in `banbury_aps/material_provenance_milp.py`**:
  $$S_{\text{sink}} \le E_{\text{source}} + a_u^{\max} + M(1 - G_{\text{prod}})$$
  $$S_{\text{sink}} \le d_l^{\exp} + M(1 - G_{\text{inv}})$$
  where $G_{\text{prod}}$ and $G_{\text{inv}}$ are binary material assignment variables from produced lots and opening inventory lots, respectively.

### 2.3 Removal of Obsolete Stage 1 Demand Limits
- The arbitrary safety barrier `_STAGE_ONE_COVERAGE_LIMIT = 16` and `_stage_one_must_cover_demand` check were eliminated from `banbury_aps/milp_v6.py`. High-demand instances (e.g. 24–30 batches) now solve to exact global optimality without restriction.

### 2.4 Plant Parameter Synchronization
- **Bladder Maintenance Cycle (§9.15)**: `BLADDER_CYCLE_DAYS` (`T_bladder`) transitioned from `_UNSET` to `_CONFIRMED` at **14 days** per document §9.15.
- **Batch Caps (§9.1)**: `CIKUX` and `DIKUX` batch caps on Mixer A are aligned with document §9.1 at 20 batches (with scenario override capability up to 30 batches for historical workbooks).

---

## 3. Constraint Verification Matrix

Across the 20 model probes (`scripts/verify_model_constraints.py --matrix`):

| Probe # | Constraint Description | v5 (Lexicographic) | v6 (Checkpoint Joint) | Heuristic / LNS |
| :---: | :--- | :---: | :---: | :---: |
| 1 | Batch & activation: every lot bounded by cap | enforced | **enforced** | enforced |
| 2 | No machine runs two jobs at once | enforced | enforced | enforced |
| 3 | Sequential activation | enforced | refused | enforced |
| 4 | Completion time: $Q-1$ inter-batch gaps | enforced | enforced | enforced |
| 5 | Sequence-dependent setup changeovers | enforced | enforced | enforced |
| 6 | Inventory feeder precedence | enforced | refused | enforced |
| 7 | Opening stock offsets gross demand | enforced | enforced | enforced |
| 8 | Aging: minimum cooling buffer before consumer | enforced | refused | enforced |
| 9 | Single consumption of inventory | enforced | enforced | enforced |
| 10 | Hard downtime exclusion | enforced | enforced | enforced |
| 11 | Soft downtime rejection | enforced | enforced | enforced |
| 12 | CIKUX / DIKUX 20-batch cap on Mixer A | enforced | **enforced** | enforced |
| 13 | BHLVX 11-batch cap on Mixer A | enforced | enforced | enforced |
| 14 | Special finals: 8-batch cap & 7200s gap on B | enforced | **enforced** | enforced |
| 15 | Two ZFLAP batches between Final and Master on B | enforced | enforced | enforced |
| 16 | FCQRW pre-cleaning on B | enforced | refused | enforced |
| 17 | Line rework: 30% cap, B only by license | enforced | enforced | enforced |
| 18 | ZFLAP cleaning after AHSUW/AHTUW on C | enforced | enforced | enforced |
| 19 | CQR/900 family reachability | absent | absent | absent |
| 20 | Bladder route schedulability | absent | absent | absent |

- **v6 Progression**: Enforced constraints expanded from **11** to **14**.

---

## 4. Benchmark & Performance Profile

Benchmark on representative full-day scenario (`examples/scenario_real_day.yaml`):
- **Exact HiGHS Solver (`highs_lexicographic_v5`)**:
  - Total Wall-Clock Time: **~1.87 seconds**
  - MIP Gap: **0.000000%** (proven global optimum across all 13 stages)
  - Variables: 451 (272 binary)
  - Constraints: 1,315
  - Output: 68 / 83 final batches mixed (100% of physically feasible demand given 24h horizon and 4-stage aging).
- **Fast Heuristic Engine (`heuristic_solve`)**:
  - Total Wall-Clock Time: **0.25 seconds**
  - Output: 68 / 83 final batches mixed.

---

## 5. Artifacts and Visualization

- [`animation/index.html`](../animation/index.html) re-synchronized and rebuilt using [`scripts/build_animation.py`](../scripts/build_animation.py) with the verified exact solution.
- All 105 constraint verification tests and 517 full repository unit tests pass cleanly with 100% success rate.
