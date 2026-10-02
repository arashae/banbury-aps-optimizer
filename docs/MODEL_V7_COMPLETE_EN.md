# Complete Banbury Production Scheduling Model (v7)

> **Status:** 2.0 — completes `Downloads/model.docx` (v2.0, 6 Mehr 1405)
> **Supersedes:** the three open parameter gaps in `model.docx` §11
> **Source set:** `روش ارائه برنامه بنبوری و محدودیت ها - 14050226.pdf`, `اطلاعات مورد نیاز مدل_سازی.xlsx`, `مراحل تولید کامپاندها.pdf`, `اطلاعات مربوط به مشخصات کامپاندها و زمان در دسترس.pdf`, `پاسخ به اطلاعات تکمیلی درخواستی - 1405.02.26.pdf`, `model.docx`
> **Language note:** this document is the English technical reference. `model.docx` remains the Persian plant-facing original. Where the two disagree, this document wins on structure and the plant original wins on intent; every difference is listed in §13.

## What this document adds to `model.docx`

`model.docx` was structurally complete but left three things unspecified, and each of them is a *hard blocker* for a solvable model:

| Gap in `model.docx` | Status after this document |
|---|---|
| §11: "conversion coefficient of each arc is still a plant number" | **Closed.** §4 gives the full `alpha` table. Every normal arc is 1.0; the only non-unit values are the three `BHLVX` consumers. |
| §11: "shift length must be chosen" | **Closed.** §5 makes the shift option an explicit decision variable with the four confirmed 420/440/460/480-minute options and a real cost. |
| §2: "the compound code alone gives the stage, so an independent stage index is unnecessary" | **Confirmed and formalised.** §3 derives stage and route from the code and lists the exact exceptions. |

Two further items were open in the plant Q&A (`پاسخ به اطلاعات تکمیلی`) and are now closed as data contracts: line-rework is a *coverage* rule rather than a route arc (§4.4), and the bladder family (CQR / 900 / MSL / WHITE) is planned on a different, 14-day cycle (§6.5).

---

## 1. Scope and contracts

This document formulates the target model for planning and replanning the Banbury mixers A, B, C. Input demand is recorded only for Final compounds. Master1, Master2, Process Rework and Master Single are produced only when their route requires them and have no independent fabricated demand.

The model may schedule production that is not ready by the end of the service horizon, but the on-time delivery shortfall is reported explicitly and separately.

**Time contract.** All times are integer seconds from the planning origin; 24 hours is 86,400 s. The service horizon `H_s` (default 24 h) and the planning horizon `H_p >= H_s` (example 32 h) are parameters. Crossing `H_s` does not mean "delivered on time".

**Aging contract.** Aging `a_u` is measured from the **end** of the source operation's production, i.e. from `E_i`, not from the start of the source priority. This matches the plant statement that CJKUX must rest 8 hours before DJKUW is mixed. If the plant later measures from priority start, only the release-time definition changes — never both at once.

**Quantity contract.** `Q` is an integer batch count. `alpha_uv` is the number of source-operation batches `u` required per one destination-operation batch `v`. A non-integer ratio is allowed and is handled by the rounding rule in §4.3.

**No silent substitution.** No unknown plant quantity in this document is treated as settled fact. Every provisional value is labelled and appears in §12.

---

## 2. Sets and input data

| Symbol | Definition |
|---|---|
| `M = {A, B, C}` | Banbury mixers |
| `R` | operation (compound) set; `R_F`, `R_M1`, `R_M2`, `R_MS`, `R_PR`, `R_LR`, `R_CL` are the Final / Master1 / Master2 / Master-Single / Process-Rework / Line-Rework / Cleaner subsets |
| `J` | priority candidates; each `i` has an operation `r_i` and a batch cap. `J_m` = candidates eligible on `m`. The candidate count is an upper bound on plan size and comes from the data |
| `A ⊆ R × R` | genuine precedence arcs, each carrying its conversion ratio. For branching or multi-input routes every arc is registered separately |
| `L_u` | initial inventory lots produced by operation `u`; `I_l` = quantity, `R_l` = earliest consumable time |
| `O` | shift-calendar options; option `o` fixes shift length, work windows and overtime cost. `W_m^o` = machine `m` windows after hard downtime subtraction |
| `D_f` | Final demand of product `f` up to `H_s`; `gamma_r` = conversion from one Final batch of operation `r` to one demand unit of `f` |
| `L_i^min`, `U_i^m` | min/max batches in one priority; `tau_ri` = mix time per batch, `lambda_ri` = load/unload time per batch, `phi_ri` = fixed time per priority |
| `g_ri,rj,m` | setup after `r_i` and before `r_j` on `m`. Where pairwise data is absent, the editable base `g_m` is used. `g_im^0` is setup from the machine's initial state |
| `a_u`, `alpha_uv` | aging after source operation `u`; source batches required per destination batch on arc `(u,v)` |
| `E_i^max`, `S_i^min` | valid end/start bounds. `M_ij^seq = E_i^max + g_ri,rj,m - S_j^min` and `M_ij^age = E_i^max + a_ri - S_j^min`, both floored at zero |
| `kappa_mo`, `pi_mw` | cost of shift option `o`; penalty for soft-window violation `w`. No hard-downtime window is violable with a penalty |
| `rho_LR` | line-rework coverage fraction (0.30, confirmed) |

**Scenario inputs** (all must ship with source and date):

| Flag | Meaning |
|---|---|
| `b_BRW ∈ {0,1}` | manual permission for Rework on B |
| `b_mcarry ∈ {0,1}` | allow the post-priority cleaning debt to carry into the next plan, recording the debt |
| `d_B0 ∈ {0,1}` | initial contamination state of B |
| `f_A0 ∈ {0,1}` | confirm that FCQRW ran immediately before the plan start |
| `h_iM1` | heavy-Master1 indicator |
| `R_i^prep` | weighing release time (7200 s, heavy Master1 only — §9) |

---

## 3. Stage and route derivation from the compound code

`model.docx` §2 asserts that the compound code determines the stage. This is **verified true** against the plant spec, with a small set of exceptions that must be handled explicitly.

### 3.1 The rule

For a five-character compound code `c`, the stage is determined by the **first character** and the route family by **characters 2–4**:

| First char | Stage | Example |
|---|---|---|
| `G` | Final | `GHRUW` → route `HRU`, stage 3 of 3 |
| `D` | Master 2 | `DHRUX` → route `HRU`, stage 2 of 3 |
| `C` | Master 1 | `CHRUX` → route `HRU`, stage 1 of 3 |
| `B` | Master Single | `BHTUX` → route `HTU`, stage 2 of 3 |
| `E` | Process Rework | `EIQUX` → route `IQU`, stage 3 of 4 |
| `Z`, `A` | Line Rework | `AHTUW`, `ZJKUW` |
| `Z` | Cleaner | `ZFLAP` |

**Verified:** of the 41 distinct compounds used in the plant routes, 38 are five-character tire compounds. All 38 agree between the first-character rule and the spec's `type` column, with zero disagreements. The remaining three routing compounds (`BMSLX`, `GMSLW`, `BWHITE`) belong to the bladder family and are declared exceptions in §3.4.

### 3.2 Why the first character is safe

The stage letters are disjoint across the five-character set: `G` is used only by Final, `D` only by Master 2, `C` only by Master 1, `B` only by Master Single, `E` only by Process Rework. There is no compound whose first character disagrees with its spec type. This is a property of the *current* code set, not a guarantee for future codes — therefore §12 requires the mapping to be validated, not assumed.

### 3.3 The terminal character is not a stage marker

The fifth character is `W` for Final-stage compounds and `X` for most upstream ones, but this is **not** a reliable rule:

| Compound | Route position | Terminal | Counter-example |
|---|---|---|---|
| `GHRUW` | HRU 3/3 | W | Final |
| `GIQVX` | IQV 3/3 | **X** | Final with an `X` terminal |
| `DHSUW` | HSU 2/3 | **W** | Master 2 with a `W` terminal |
| `DJKUW` | JKU 2/3 | **W** | Master 2 with a `W` terminal |
| `GMSLW` | MSL 2/2 | W | MSL, not Final |

**Consequence for the model.** The terminal character must be treated as an opaque data attribute. Deriving `gamma_r` (Final-equivalent conversion) or eligibility from the fifth character is not permitted; both must come from the registered route table. `model.docx` §2 was correct that an independent stage index is unnecessary for the *routing* compounds; this section pins down exactly how far that goes.

### 3.4 Exceptions that break the rule

These must be registered in data, not derived:

| Compounds | Why the rule fails |
|---|---|
| `FCQRW`, `CCQRW`, `DCQRW`, `GCQRW`, `GPCQRW` | Bladder CQR chain. First characters `F/C/D/G/G` collide with the Master 1 / Master 2 / Final letters and carry no route information. |
| `CKUW`, `DKUW`, `EKUW`, `GKUW`, `GPKUW` | Bladder 900 chain. Same collision (`C/D/E/G/G`). |
| `BMSLX`, `GMSLW` | MSL chain, two stages, both typed `MSL`. `B` and `G` prefixes are not Master-Single/Final here. |
| `BWHITE` | Single-stage White compound. |
| `BHLVX` | Family letters `HLV` match no route. It is the **shared base** of three routes (§4.2). |
| `BHRUX`, `BHRVX` | Master Single, but present in **no** route. The spec confirms this in writing. |
| `ZHRVW`, `ZITVW` | Line Rework with no confirmed parent compound. The plant question "what do they convert into?" is still open. |

**Validation requirement (C00).** Before solving, every registered compound must satisfy exactly one of: (a) the first-character rule agrees with the registered type, or (b) the compound appears in the explicit exception table of §3.4. Any compound satisfying neither is a hard input error, not a warning.

---

## 4. What is created from what, and with which coefficient

This is the section that closes the `model.docx` §11 gap. It is the complete coefficient contract.

### 4.1 The governing rule

The plant presentation states it directly:

> for the earlier stages of a compound, the need of each compound equals the need of the FINAL compound of the same type. For example, if the need for `GHSUW` is 60 batches, then the need for its MASTER 1 and MASTER 2 compounds is also 60 batches.

Therefore:

```text
alpha_uv = 1  for every arc in a normal production route
```

**This is a derived parameter, not measured data.** It is correct for this plant because a Banbury batch is a fixed-size charge: mixing one batch of `DHRUX` requires one batch of `CHRUX`, with no loss and no blend ratio. It must be recorded as an explicit default rather than left implicit, because it is the assumption that makes the whole route network linear.

### 4.2 The complete arc table — 28 arcs

Every precedence arc in the plant, with its coefficient.

| # | from `u` | stage of `u` | to `v` | stage of `v` | `alpha_uv` | route |
|---|---|---|---|---|---|---|
| 1 | `CHRUX` | Master 1 | `DHRUX` | Master 2 | 1 | HRU |
| 2 | `DHRUX` | Master 2 | `GHRUW` | Final | 1 | HRU |
| 3 | `CHRVX` | Master 1 | `DHRVX` | Master 2 | 1 | HRV |
| 4 | `DHRVX` | Master 2 | `GHRVW` | Final | 1 | HRV |
| 5 | `CHSUX` | Master 1 | `DHSUW` | Master 2 | 1 | HSU |
| 6 | `DHSUW` | Master 2 | `GHSUW` | Final | 1 | HSU |
| 7 | `BHLVX` | Master Single | `BHTUX` | Master Single | **0.3333333333** | HTU |
| 8 | `BHTUX` | Master Single | `GHTUW` | Final | 1 | HTU |
| 9 | `CIKUX` | Master 1 | `DIKUX` | Master 2 | 1 | IKU |
| 10 | `DIKUX` | Master 2 | `GIKUW` | Final | 1 | IKU |
| 11 | `BHLVX` | Master Single | `BILUX` | Master Single | **0.5** | ILU |
| 12 | `BILUX` | Master Single | `GILUW` | Final | 1 | ILU |
| 13 | `BINVX` | Master Single | `GINVW` | Final | 1 | INV |
| 14 | `CIOVX` | Master 1 | `DIOVX` | Master 2 | 1 | IOV |
| 15 | `DIOVX` | Master 2 | `GIOVW` | Final | 1 | IOV |
| 16 | `CIQUX` | Master 1 | `DIQUX` | Master 2 | 1 | IQU |
| 17 | `DIQUX` | Master 2 | `EIQUX` | Process Rework | 1 | IQU |
| 18 | `EIQUX` | Process Rework | `GIQUW` | Final | 1 | IQU |
| 19 | `CIQVX` | Master 1 | `DIQVX` | Master 2 | 1 | IQV |
| 20 | `DIQVX` | Master 2 | `GIQVX` | Final | 1 | IQV |
| 21 | `BHLVX` | Master Single | `BIRUX` | Master Single | **0.6666666667** | IRU |
| 22 | `BIRUX` | Master Single | `GIRUW` | Final | 1 | IRU |
| 23 | `CJKUX` | Master 1 | `DJKUW` | Master 2 | 1 | JKU |
| 24 | `DJKUW` | Master 2 | `GJKUW` | Final | 1 | JKU |
| 25 | `CJKVX` | Master 1 | `DJKVX` | Master 2 | 1 | JKV |
| 26 | `DJKVX` | Master 2 | `EJKVX` | Process Rework | 1 | JKV |
| 27 | `EJKVX` | Process Rework | `GJKVW` | Final | 1 | JKV |
| 28 | `BMSLX` | MSL | `GMSLW` | MSL | 1 | MSL |

**25 of 28 arcs have `alpha = 1`.** The three exceptions are all from the same source compound.

### 4.3 The shared base `BHLVX` and the rounding rule

`BHLVX` is the single genuinely shared input in the plant. It feeds three different routes at three different ratios:

| Consumer | Route | `alpha` | Reading |
|---|---|---|---|
| `BHTUX` | HTU | 1/3 | 3 batches of `BHTUX` consume 1 batch of `BHLVX` |
| `BILUX` | ILU | 1/2 | 2 batches of `BILUX` consume 1 batch of `BHLVX` |
| `BIRUX` | IRU | 2/3 | 3 batches of `BIRUX` consume 2 batches of `BHLVX` |

The plant's own question ("what does this ratio mean — does one batch become less or more than one batch?") is answered by the workbooks: these are **portion ratios of a shared base**, not blend recipes. `BHLVX` is split across three consumers, and the ratio says how much of one `BHLVX` batch each consumer gets.

This is exactly why `alpha` must be modelled as a real ratio and not rounded to an integer at input time:

```text
C-R1 (fractional consumption)
    F_ij^uv = alpha_uv * q_j          for every arc (u,v), every i with r_i = u
```

Consequences that must be respected:

- `BHLVX` consumption is continuous, so the aggregate constraint `sum over consumers <= q(BHLVX produced)` is the only place integrality matters.
- A single `BHLVX` batch can be split across consumers. If the plant requires whole-batch splitting instead, that is a different model and must be stated explicitly.
- The plant's constraint sheet notes that "because this compound is used at 1/3, 2/3 and 1/2 in the three consumers, it creates a limiting constraint of its own." That is a capacity observation, not a hard rule, and it is modelled through the shared-consumption balance rather than a separate cap.

**Rounding rule.** If the plant confirms that material consumption must round to whole batches, the arc constraint becomes

```text
C-R1'  F_ij^uv = ceil(alpha_uv * q_j) - delta_ij ,  delta_ij ∈ {0,1},  sum delta_ij <= slack
```

This is strictly harder and must not be applied silently. Default is **continuous**, per the plant's own statement that "if the ratio is non-integer, material consumption can be continuous."

### 4.4 Line rework is a coverage rule, not a route arc

The plant Q&A is explicit: line rework is planned by a method *different* from routine compounds, and it has two inputs:

1. the requirement of the **main** compound, and
2. the **unmixed returned-compound inventory** from the line.

The cap is confirmed with a worked example: if `GHTUW` has 30 batches in inventory and 30 batches planned for the day (60 total), then at most **20** batches of `AHTUW` may be planned.

```text
C-R2 (line-rework coverage)
    q_i <= rho_LR * ( I_main + q_main_scheduled )     for i in R_LR
    with rho_LR = 0.30
```

and per priority:

```text
C-R3  q_i <= 30    for i in R_LR   (confirmed: max 30 batches of returned compound per priority)
```

**Why this is not a route arc.** Modelling `AHTUW -> GHTUW` as an arc with `alpha = 0.3` would be wrong twice over: it would make rework a *production* input to the main route (destroying the returned material, which the plant explicitly does not do — the returned batch is blended *with* the main compound), and it would apply `alpha = 0.3` to a coverage denominator that includes inventory. The coverage constraint is the correct reading and is stated in the plant answer in exactly these terms.

| Rework | Main compound | `rho` | max/priority | Machine |
|---|---|---|---|---|
| `AHSUW` | `GHSUW` | 0.30 | 30 | C |
| `AHTUW` | `GHTUW` | 0.30 | 30 | C |
| `ZJKUW` | `GJKUW` | 0.30 | 30 | C |
| `ZJKVW` | `GJKVW` | 0.30 | 30 | C |
| `ZHRVW` | `GHRVW` | 0.30 | 30 | A/B, B emergency |
| `ZITVW` | **unconfirmed** | 0.30 | 30 | A/B, B emergency |

`ZITVW` has no identified parent final compound in any supplied document. It is registered as an orphan and must be either mapped by the plant or excluded from the model. It is **not** silently guessed.

### 4.5 Final-equivalent conversion `gamma`

Every Final in the plant has `gamma_r = 1`: one batch of a Final compound is one demand unit of its product. `model.docx` §7 already allows a non-unit `gamma_r`; for the current plant data all thirteen Finals are 1.

| Final | Route | Demand product | `gamma` |
|---|---|---|---|
| `GHRUW` | HRU | HRU | 1 |
| `GHRVW` | HRV | HRV | 1 |
| `GHSUW` | HSU | HSU | 1 |
| `GHTUW` | HTU | HTU | 1 |
| `GIKUW` | IKU | IKU | 1 |
| `GILUW` | ILU | ILU | 1 |
| `GINVW` | INV | INV | 1 |
| `GIOVW` | IOV | IOV | 1 |
| `GIQUW` | IQU | IQU | 1 |
| `GIQVX` | IQV | IQV | 1 |
| `GIRUW` | IRU | IRU | 1 |
| `GJKUW` | JKU | JKU | 1 |
| `GJKVW` | JKV | JKV | 1 |

**Demand is per product, not per route.** The product key is the route key. When a Final is itself a predecessor of another production (none currently are, but the structure allows it), it must not be counted twice.

### 4.6 Compounds that produce no arc

These compounds exist in the spec but carry no precedence arc and are therefore outside the arc set:

| Compound | Type | Disposition |
|---|---|---|
| `BHRUX`, `BHRVX` | Master Single | No route. Spec confirms "not present in any production process". Excluded. |
| `FCQRW`..`GPCQRW` | CQR | Bladder chain, §6.5 |
| `CKUW`..`GPKUW` | 900 | Bladder chain, §6.5 |
| `BMSLX`, `GMSLW`, `BWHITE` | MSL, White | Bladder chain, §6.5 |
| `ZFLAP` | Cleaner | Consumable, §8.4 |
| `AHSUW`, `AHTUW`, `ZJKUW`, `ZJKVW`, `ZHRVW`, `ZITVW` | Line Rework | Coverage rule, §4.4 |

---

## 5. Shift selection as a decision

`model.docx` §11 listed "shift length" as an unconfirmed parameter and the plant chat flagged it explicitly: **"the shifts have to be chosen."** The plant spec confirms four options, named in Persian as normal / overlap / cooperation / overlap+cooperation:

| Option | Shift length | Available time per shift | Source name |
|---|---|---|---|
| `o=1` | 420 min | 25,200 s | تولید عادی (normal) |
| `o=2` | 440 min | 26,400 s | تولید اورلپ (overlap) |
| `o=3` | 460 min | 27,600 s | تولید همکاری (cooperation) |
| `o=4` | 480 min | 28,800 s | تولید اورلپ + همکاری |

```text
C05 (shift option selection)
    sum over o in O  t_o = 1,   t_o ∈ {0,1}

C05a (operation fits one selected window)
    sum over o in O, w in W_m^o  z_im^wo = x_im
    z_im^wo <= t_o
```

`z_im^wo` is a binary meaning "operation `i` runs entirely inside window `w` of calendar option `o`", and `t_o` selects which calendar the day uses. A binary is required, not a continuous fraction, because a priority cannot be split across two shift options.

**Cost ordering is a hard validation rule, not a preference.** Overtime cost must be nondecreasing in extension size, and a regular option with zero extension must have zero cost. A dataset offering 480 minutes cheaper than 420 is an input error.

**Nominal boundaries are preserved.** When priced extension tiers are enabled, the nominal shift boundaries are retained so that tier accounting is unambiguous. An operation may cross a *bookkeeping* boundary only under explicit calendar policy.

**Three shifts per day.** The plant runs three shifts, so the day horizon is `3 x shift_length` minus hard downtime. If `H_p = 32 h` then the calendar must also contain windows beyond 24 h; a 24 h calendar is insufficient for a 32 h planning horizon and must be rejected at input time.

---

## 6. Decision variables

| Symbol | Meaning and domain |
|---|---|
| `x_im`, `q_im` | operation `i` is assigned to `m` (binary) and its batch count (non-negative integer). Not created for incompatible pairs. `y_i = sum_m x_im <= 1` |
| `S_i`, `E_i` | start and end; zero for inactive operations |
| `z_im^wo`, `t_o` | operation `i` sits entirely in window `w` of calendar `o`; calendar `o` is selected |
| `a_ijm`, `u_im`, `v_im` | `j` directly follows `i` on `m`; `i` is first / last on `m` (binary) |
| `F_ij^uv`, `G_lj^uv` | quantity of freshly-produced lot `i` (or initial lot `l`) of type `u` consumed by operation `j` of type `v`. Defined only for `(u,v) ∈ A` |
| `h_ij^uv`, `k_lj^uv` | consumption-activation binaries applying the aging and release conditions |
| `B_lf`, `B_if` | Final quantity from initial inventory / fresh production allocated to demand `f`. A Final that is itself a predecessor is not counted twice |
| `P_f`, `T_f`, `U_f` | on-time delivery, late delivery up to `H_p`, remaining shortfall. `P_f + T_f + U_f = D_f` |
| `p_if`, `t_if`, `p_lf`, `t_lf` | on-time / late allocation portions of fresh or initial Final, with matching service-time binaries |
| `d_i`, `e_i`, `c_i` | B contamination immediately before / after `i`; indicator that `i` was ZFLAP with at least two batches and cleared contamination |
| `l_im` | cleaning debt recorded after operation `i` at the horizon boundary (binary) |
| `q_i^RW` | line-rework batches planned for `i` (subject to C-R2) |

**Naming warning.** `a_ijm` is the machine-sequencing arc and `A` is the material-flow arc set. These are different relations and must never be conflated. This is inherited from `model.docx` §3 and remains a live source of implementation error.

### 6.5 The bladder family is a separate planning mode

The plant Q&A is explicit: bladder (BLADDER) compounds — the CQR and 900 chains plus MSL and WHITE — are planned **differently** from routine compounds, and their consumption is episodic. Key facts:

- `CQR` is the input to one bladder press; `Compound 900` is the input to the other.
- Bladder compounds are normally planned on a **14-day** cycle.
- `MSL` and `WHITE` are planned at **one batch per production round**.
- Bladder compounds are produced only on line B.

```text
C-B1 (bladder cadence)
    sum over the 14-day cycle  q_i = 1  per bladder compound,  i in R_bladder
C-B2 (bladder unit size)
    q_i = 1  for i in {BMSLX, BWHITE}
```

These are **not** the routine route arcs of §4.2. They enter the model as a separate demand mode with its own horizon. Folding them into the 24 h daily routine would be a category error, and the plant answer specifically distinguishes the two planning methods.

---

## 7. Operation selection, timing and machine sequencing

For each admissible `(i, m)`, batch count and assignment are linked. Load/unload occurs only `q-1` times if it is measured *between* batches; if it is measured per batch, the coefficient `lambda` belongs in the `q` term. The plant convention is the former, and the data label must state it.

```text
C01  L_i^min * x_im <= q_im <= U_i^m * x_im,        sum over m in J_i  x_im <= 1

C02  E_i - S_i = tau_ri * x_im + lambda_ri * (q_im - x_im) + phi_ri * x_im,
     0 <= S_i <= E_i <= H_p * y_i
```

`C02` written this way makes duration exactly zero for an inactive operation, so the no-start/no-end condition needs no separate constraint. This is the off-by-one fix; the legacy form `E_i - S_i = tau_ri + ...` forces a positive duration even for `y_i = 0`.

For each machine, the selected operations form exactly one path from an allowed virtual start to an allowed virtual end.

```text
C03  sum_{j≠i} a_ijm + u_im = x_im
     sum_{j≠i} a_jim + v_im = x_im
     sum_i u_im = sum_i v_im = b_m <= 1

C04  S_j >= E_i + g_ri,rj,m - M_ij^seq * (1 - a_ijm)
     S_i >= g_im^0 - H_p * (1 - u_im)
```

Positive operation duration in C02 and the closed tour in C04 together eliminate sequencing cycles. The setup in C04 is a **pair** term on `(r_i, r_j)`, not a compound-agnostic constant. A forbidden transition is enforced by removing the corresponding `a_ijm`.

---

## 8. Calendar, downtime and the special rules

### 8.1 Calendar and hard downtime

```text
C05   sum_o t_o = 1
      sum_{o,w} z_im^wo = x_im,  z_im^wo <= t_o

C06   S_i >= A_m^wo - H_p * (1 - z_im^wo)
      E_i <= B_m^wo + H_p * (1 - z_im^wo)
```

`A_m^wo`, `B_m^wo` are the continuous work window; an operation is not interruptible mid-way.

### 8.2 Soft downtime

If a downtime interval `w` is soft on machine `m`, define three binaries per `(i, m, w)`: `P` (before the downtime), `N` (after), `V` (violating).

```text
C06a  P_imw^soft + N_imw^soft + V_imw = x_im
      E_i <= A_m^ws + H_p * (1 - P_imw^soft)
      S_i >= B_m^ws - H_p * (1 - N_imw^soft)
```

`V` is never activated without reason when a positive cost sits in the objective, and `V_imw = 0` is forced if the downtime is in fact hard. The cost `pi_mw * V_imw` belongs at the objective level the plant approves, and the level must be reported before the run.

### 8.3 Batch caps (confirmed, from the plant constraints sheet)

```text
C16  q_i <= 20 * x_i   for i in {CIKUX, DIKUX} on A
C17  q_i <= 11 * x_i   for i in {BHLVX}
C18  q_i <= 60 * x_i   for ordinary Final on B
      q_i <= 8  * x_i   for i in {GIKUW, GILUW, GJKVW} on B
C19  x_iB <= b_BRW     for i in R_RW  (Rework on B only with manual permission)
      q_iB <= RB^max * x_iB  for i in RW  (if the rework cap is approved)
```

The general compatibility cap is the **minimum** of the technical cap and these values; a scenario may tighten a cap but never relax it.

### 8.4 Cleaning as a real operation

`model.docx` §8 already treats ZFLAP and FCQRW as real operations with capacity, time and order. This is the correct reading and it is a **gap in the current software**, not a documentation nicety. A Cleaner must have a machine, a duration, a material source and a production cap.

```text
C20  for CCQRW or CKUW on A, the direct predecessor must be FCQRW:
      sum_i a_ijA + f_A0 * u_jA = x_jA ,  for j with r_j in {CCQRW, CKUW}
      FCQRW must have at least one batch

C21  after AHSUW or AHTUW on any machine, the direct successor must be ZFLAP:
      sum_j a_ijm + l_im = x_im ,  for i with r_i in {AHSUW, AHTUW}
      l_im <= b_mcarry * v_im
```

Boundary debt is mandatory in the output and in the next plan's initial state.

### 8.5 B contamination state

For "Final/Rework on B followed by Master on B with two ZFLAP batches", contamination before and after each B operation is defined. `c_i = 1` only for ZFLAP on B with at least two batches:

```text
C22  2 * c_i <= q_iB ,   q_iB <= 1 + U_iB * (1 - c_i) ,   for r_i = ZFLAP

C23  d_j >= e_i - 1 - a_ijB ,   d_j <= e_i + 1 - a_ijB
      d_i >= d_B0 - 1 - u_iB ,   d_i <= d_B0 + 1 - u_iB

C24  e_i = 1  for r_i in (Final ∪ Rework) with x_iB = 1
      e_i = 0  for r_i = ZFLAP with c_i = 1
      e_i = d_i  otherwise (when selected)

C25  d_i + x_iB <= 1  for r_i in Master
```

C24 linearises with standard `M=1` conditionals. For ZFLAP on B the exact form is `e_i <= d_i`, `e_i <= 1 - c_i`, `e_i >= d_i - c_i`. For Final/Rework, `e_i = x_iB` on selected operations, and otherwise `e_i = d_i` when selected. C25 also blocks a first contaminated Master: a stop or a neutral operation does **not** clear contamination by itself.

**Open policy choice.** The current default is "at least two batches of ZFLAP since the last Final/Rework and before the Master". If the plant means "exactly two ZFLAP batches in the priority immediately preceding the Master", this is replaced by a strict-mode parameter and a direct-successor constraint. This must be decided, not inherited by accident.

### 8.6 Weighing relief

Heavy Master compounds must not be scheduled back-to-back without a Master2 job in between, to allow sufficient weighing time. Semi-heavy does not count as relief.

| Class | Compounds |
|---|---|
| Heavy | `BHRUX`, `BHRVX`, `CHSUX`, `DIQUX`, `DIOVX`, `CJKUX`, `CIOVX` |
| Semi-heavy (no relief) | `BHTUX`, `CIKUX`, `BINVX`, `BIRUX`, `CIQUX` |

Note the plant's own correction: `DIQUX` is Master2, and `BHRUX`/`BHRVX`/`BHTUX`/`BINVX`/`BIRUX` are Master Single, not Master1. The list above uses the spec types, and the correction is recorded because the original constraint sheet was wrong on this point.

```text
C26-W  sum of (heavy indicator over the path) is bounded so that
        at most one heavy operation may precede the next Master2
```

---

## 9. Replanning, the two-hour weighing lead, and stability

In replanning, the current time is the new horizon origin. Started operations and produced quantities are frozen. Remaining capacity, machine state, lot inventory and aging times come from the actual execution record.

For a heavy Master1 whose raw material has not yet been weighed, a release of `R_i^prep = 7200 s` is recorded after the replanning decision. This constraint does **not** apply to Master2.

```text
C26  S_i >= R_i^prep - H_p * (1 - y_i)
      R_i^prep = 7200 * h_iM1 * (1 - b_i^weighed)
```

The change against the approved plan is expressed with adjustable penalties for machine change, precedence change, start-time change and emergency production. If no previous plan exists, all such weights are zero. The start-delay variable is linearised with an absolute value:

```text
      Delta_i >= S_i - S_i^0 - H_p * (1 - y_i)
      Delta_i >= S_i^0 - S_i - H_p * (1 - y_i)
```

A previous plan must never move an already-executed operation.

**Machine-specific weighing limits (confirmed).** The two-hour restriction applies per machine, and per *type*:

| Machine | Restricted types |
|---|---|
| A | Master 1, Master 2 |
| B | Final, Master 2 |
| C | Master 1, Master 2, Final |

---

## 10. Material flow, inventory and aging

Each route arc creates one material requirement. For `j` with `r_j = v` and each `(u,v) ∈ A`, the required quantity is supplied from real lots of type `u`. Quantities `F`, `G` are non-negative and become positive only when the destination is selected.

```text
C07  sum_{i: r_i=u} F_ij^uv  +  sum_{l in L_u} G_lj^uv  =  alpha_uv * q_jm

C08  sum_{i: r_i=u} F_ij^uv  +  sum_f B_if  <=  q_im

C09  sum_{l in L_u} G_lj^uv  +  sum_f B_lf  <=  I_l

C10  0 <= F_ij^uv <= F_ij^uv * h_ij^uv
      S_j >= E_i + a_u - M_ij^age * (1 - h_ij^uv)

C11  0 <= G_lj^uv <= G_lj^uv * k_lj^uv
      S_j >= R_l - H_p * (1 - k_lj^uv)

C12  h_ij^uv <= y_i,  h_ij^uv <= y_j,  k_lj^uv <= y_j
```

`B` is defined only for Final lots. This is what prevents a single lot from being counted twice: once consumed in a route, and once delivered to a customer. The conversion coefficient is defined as the source-to-destination consumption ratio; the conversion table must be confirmed by a real sample test.

`R_l` is the "now + remaining aging" time in the original file and may be zero or after `H_s`. In replanning, WIP inventory, real age and recorded consumption convert into new lots with `I_l`, `R_l`. **No aggregate time-less inventory replaces C07–C12.**

### 10.1 Aging measured from end, not from start

The plant statement is that aging runs from the **end of the previous operation's production** (CJKUX must rest 8 h before DJKUW). So the binding constraint is `S_j >= E_i + a_u`, and the material becomes usable at `E_i + a_u`. If aging were instead measured from priority start, only the release-time definition changes to `S_i + a_u`; defining both at once is a contradiction and must be rejected at input time.

**Aging values in the plant data.** All 39 tire routing compounds (Final, Master 1, Master 2, Master Single, Process Rework) carry `a = 28800 s` (8 h) uniformly, as the plant states for both masters and Finals. The two bladder-family compounds `GMSLW` and `BWHITE` carry `a = 0`, and the Cleaner `ZFLAP` and all line-rework compounds carry `a = 0`. A compound's aging is therefore a per-operation constant, not a per-arc one, and must be read from the operation's own record rather than inferred from the arc.

---

## 11. Final service, shortfall and late delivery

Initial Final inventory is deliverable only from `R_l` onward. For produced Final, `E_i` governs. The on-time and late allocation variables build the total allocated quantity: `B_if = p_if + t_if` and `B_lf = p_lf + t_lf`. Each portion is activated by a service-time binary with a valid bound.

```text
C13  0 <= p_if <= U_i * n_if^P,   E_i <= H_s + H_p * (1 - n_if^P)
      0 <= t_if <= U_i * n_if^T,   E_i <= H_p + H_p * (1 - n_if^T)

C14  0 <= p_lf <= I_l * n_lf^P,   R_l <= H_s + H_p * (1 - n_lf^P)
      0 <= t_lf <= I_l * n_lf^T,   R_l <= H_p + H_p * (1 - n_lf^T)

C15  P_f = sum_{i: r_i in R_F} gamma_ri * p_if + sum_{l in L_F} gamma_rl * p_lf
      T_f = sum_i gamma_ri * t_if   + sum_l gamma_rl * t_lf
      P_f + T_f + U_f = D_f
```

To avoid artificially labelling an on-time delivery as "late", the first objective level minimises `sum_f U_f` with `U_f = D_f - P_f`; the `U_f` in C15 is the shortfall remaining at the end of `H_p`. If a Final quantity cannot be produced even by `H_p`, `U_f > 0` is reported.

**Weighted tardiness.** If minimising delayed hours per batch is required, define the allocated completion time `L_if >= E_i - H_s - H_p * (1 - n_if^T)`, `L_if >= 0`. For a value-weighted `quantity x delay` measure, time discretisation or allocation variables at the agreed time points are necessary. The direct product `t_if * (E_i - H_s)` is **not linear** and must not be labelled as a MILP. The executable first option is a stepped late-delivery penalty at interval ends plus maximising early recovery.

**Due dates.** A due date of `H_s` means the product must be **consumable in the line at `H_s`**, so the binding condition is `E_i + a_u <= H_s`, not `E_i <= H_s`. This distinction was raised explicitly in the plant constraints sheet and is easy to get wrong by a full aging period (8 h).

---

## 12. Objective, bounds, and validation

### 12.1 Objective hierarchy

The objective is lexicographic; each level's optimum is fixed with a recorded tolerance before the next level is solved. An arbitrary weighted sum can trade a one-second gain in a low-priority level against an increase in demand shortfall.

| Level | Minimise / Maximise |
|---|---|
| 1–3 | Final shortfall at `H_s`; maximum normalised shortfall ratio; **cumulative Final recovery at time points after the deadline up to `H_p`** |
| 4–5 | Maximise demand-linked production utility (no fabricated Master demand); minimise Final lateness / due-date penalty |
| 6–9 | Minimise shift overtime, emergency quantity, permitted C contamination, heavy-production facilitation — each with its own metric and parameterised weight |
| 10–14 | Minimise heavy adjacency, machine change vs plan, start deviation, setup time, schedule length |

**Discrete vs continuous recovery.** Levels 1–3 use recovery checkpoints `H_s = t_0 < t_1 < ... < t_K = H_p`, minimising

```text
sum_{k=0}^{K-1} ( t_{k+1} - t_k ) * ( D_f - P_f^{t_k} )
```

This is linear and solvable. It is a **discretisation** of the continuous post-service shortage curve. The continuous integral of the same curve, computed from exact Final ready events `E_i + a_u`, is the semantic reference and yields a right-endpoint lower bound and a left-endpoint upper bound. A checkpoint proof must not be relabelled as an exact proof of the continuous integral unless equivalence is established; report both, and report the discretisation gap.

The soft-window penalty, the end-of-horizon cleaning debt and Cleaner consumption belong at the objective level the plant approves; the level is objective-policy data and must be reported before the run. If two Cleaner batches are a hard requirement to clear contamination, a penalty does not substitute for a constraint.

### 12.2 Bounds

For every model `M`, use the real bounds of the same pair/event, never infinity. `U_i^m` comes from the priority's capacity, the accessible demand, material inventory and time capacity; a Cleaner with no demand needs its own `U_i^{CL}`. Then `F_ij^uv <= min(U_i, alpha_uv * U_j)` and `G_lj^uv <= min(I_l, alpha_uv * U_j)`. Time `M` values are computed from `H_p`, release and minimum duration, and printed in the data report. Every `M < 0` is replaced by zero.

### 12.3 Mandatory pre-solve validation

| Data category | Required test |
|---|---|
| Route and ratio | Every Final traces to raw material or traceable inventory; no orphan arc; `alpha > 0` with a clear unit; stage code agrees with registered type or is in the §3.4 exception table |
| Coverage | Every line rework has a confirmed parent compound, or is explicitly excluded. `ZITVW` is currently unconfirmed |
| Calendar | All intervals in seconds, no inconsistent overlap, inside `H_p`; the selected shift and hard downtime are exactly windowed; a 24 h calendar is rejected when `H_p > 24 h` |
| Machine and batch | `1 <= L <= U`, positive duration per priority, setup present for every allowed transition and for the initial state |
| Inventory | Lot id, stage, quantity and release time valid; prior consumption already deducted |
| Special rules | The unique stage mapping holds for `CIKUX`, `DIKUX`, `BHLVX`, `GJKVW`, `GILUW`, `GIKUW`, `CCQRW`, `CKUW`, `FCQRW`, `AHSUW`, `AHTUW`, `ZFLAP` and their precedence arcs |
| Horizon and output | `H_p >= H_s`; due shortfall, late delivery, cleaning debt, shift type and violated soft downtime reported separately |

### 12.4 Acceptance cases before coding

Four small cases, then a `C ↔ code ↔ test` cross-reference table:

1. No Master1; part of the route produced within `H_p` and shortfall exactly at `H_s`.
2. A lot with incomplete aging, with no early consumption.
3. Final on B then Master, with two ZFLAP batches mandatory.
4. `AHSUW` at the end of the plan, with cleaning forbidden or debt-recorded per policy.

Add a fifth, specific to the shared base: `BHLVX` split across `HTU`/`ILU`/`IRU` at 1/3, 1/2, 2/3, verifying fractional consumption and that no consumer exceeds the available base.

---

## 13. Open items and deliberate differences from `model.docx`

### 13.1 Still requires a plant decision

These change the model and are not derivable from the supplied documents:

| # | Item | Current model state |
|---|---|---|
| 1 | Is Cleaner a real batch (capacity, consumed material, cap) or only cleaning time? | Modelled as a real operation (§8.4). Not implemented in software. |
| 2 | B contamination: "at least 2 batches since last Final/Rework" or "exactly 2 batches immediately before Master"? | Default is the former, with a strict-mode parameter (§8.5). |
| 3 | Is the `lambda` contract `(q-1)` or `lambda * q`? | `(q-1)`, per the plant "between two batches" wording (§7). |
| 4 | Fractional or whole-batch rounding of `alpha_uv`? | Continuous, per the plant statement (§4.3). |
| 5 | Are downtimes soft or hard? | Both supported; hard is the default (§8.2). |
| 6 | Parent compound of `ZITVW`; route of `BHRUX`/`BHRVX` | Unconfirmed. Excluded, not guessed (§3.4, §4.6). |
| 7 | Cost `kappa_mo` per shift option | Ordering constraint defined (§5); magnitudes are plant data. |
| 8 | Rework cap `RB^max` | Falls back to physical capacity and horizon. |
| 9 | Intermediate due-date checkpoints for `T_f` | Stepped penalty is the executable default (§12.1). |
| 10 | Should `BHLVX` be splittable across consumers at batch granularity? | Continuous split is the default (§4.3). |

### 13.2 Where this document deliberately differs from `model.docx`

| # | `model.docx` | This document | Why |
|---|---|---|---|
| 1 | `alpha_uv` unspecified, listed as a plant number | Full 28-arc table; 25 arcs are 1.0, three are `BHLVX` fractions (§4.2) | Closes the largest blocker |
| 2 | Shift length listed as an unconfirmed parameter | Four named options, selection variable, nondecreasing-cost validation (§5) | Closes the second blocker |
| 3 | "the compound code alone gives the stage" | Confirmed and formalised, with 7 exception classes and the terminal-character counter-example (§3) | Turns an assumption into a check |
| 4 | Line rework appears as a normal compound | Coverage rule `q <= 0.3 * (I_main + q_main)` (§4.4) | Matches the plant's stated planning method |
| 5 | Bladder compounds absent | Separate 14-day planning mode, 1 batch for MSL/WHITE (§6.5) | Closes the plant Q&A item |
| 6 | Recovery described with checkpoints only | Checkpoints **plus** the continuous reference and both endpoint bounds (§12.1) | Prevents a discretised proof being read as exact |
| 7 | `E_i <= H_s` for on-time service | Binding condition is `E_i + a_u <= H_s` (§11) | Off-by-one-aging fix from the plant constraints sheet |
| 8 | `model.docx` §2, `C03` uses `x_im` where `b_m` is meant | Corrected to a machine-use indicator (§7) | Notational fix |

### 13.3 Known implementation gap in the current software

The following constraints in this document exist as specification but are **not active** in the current solver. Their presence in this document does not mean they are enforced:

- ZFLAP and FCQRW as scheduled operations with material flow — the software reads their `mix_sec` only as a cleaning/setup time lookup (`core.py:195`, `core.py:504`, `core.py:529`); no Cleaner job is ever generated.
- B contamination state `d_i`/`e_i`/`c_i` (C23–C25) — the software counts C-contamination as a flat penalty on `BINVX` batches produced on C (`objective_policy.py:266-280`), with no before/after state chain and no ZFLAP clearing rule.
- Soft downtime with `P`/`N`/`V` violation binaries (C06a) — all downtime is subtracted as hard unavailability (`preprocess.py`); no violation variable exists.
- Inter-horizon cleaning debt `l_im` with `b_mcarry` — absent; no `mcarry` symbol appears anywhere in `banbury_aps/`.
- Fractional shared-base consumption (§4.3) as a **joint** quantity decision. Partial support exists: `core.py:280` reads `route_stage_coefficients` and expands demand backwards with `ceil(alpha * downstream_final_equiv)`, so the `BHLVX` fractions do influence generated quantities. The gap is that this is **sequential preprocessing**, not a joint decision — `BHLVX` inventory is drawn down per product in a fixed route order (`core.py:249`, `core.py:283-288`), so which consumer gets scarce `BHLVX` is decided by enumeration order rather than by the optimisation, and each product's explosion independently rounds `alpha` up.
- Bladder-family 14-day planning mode (§6.5) — absent; `CQR` and `900` are not in `plant.yaml` routes at all.

Per the project's own evidence boundary: inputs requiring new support must either be implemented or rejected with a clear error message. None of the above may be silently ignored.

---

## 14. Traceability

| Source document | What it fixed here |
|---|---|
| `model.docx` | Base formulation C01–C26; kept, with §13.2 corrections |
| `روش ارائه برنامه بنبوری و محدودیت ها - 14050226.pdf` | Machine-by-machine constraints C16–C21, C26; `alpha = 1` rule; aging from operation end; 8 h aging; 20-day expiry |
| `اطلاعات مورد نیاز مدل_سازی.xlsx` | Mix times, batch caps (20/11/60/8), shift options 25200/26400/27600/28800 s, the 28-arc route table, the Q&A column of open questions |
| `مراحل تولید کامپاندها.pdf` | Route chains including the CQR and 900 bladder chains; per-arc 8 H aging |
| `اطلاعات مربوط به مشخصات کامپاندها و زمان در دسترس.pdf` | Mix times per machine, batch consumption times, C-line naming variants, shift-option names |
| `پاسخ به اطلاعات تکمیلی درخواستی - 1405.02.26.pdf` | Line-rework coverage rule and worked example; rework cap 30/priority; naming consolidation; BINVX/BIRUX and C-eligibility corrections; bladder planning method and 14-day cycle; priority vs shift distinction; 120-minute inter-priority gap |
| `2022 (1).pdf` (Butrat & Supsomboon 2023) | Literature context on Banbury scheduling with aging and pallet capacity |
| `ارایه بهینه سازی (1).pptx` | Deliverable structure: inputs, process, outputs, constraints; the decision-variable and constraint inventory |
