# Model parameter contract

Every parameter of the reviewed model is declared exactly once, with its
mathematical symbol, its configuration key, and how much the plant has actually
confirmed about it. This document explains the contract; the registry itself
lives in code and is the source of truth.

- `banbury_aps/model_parameters.py` — the register: one `Parameter` per model
  symbol, resolution, validation, and a sign-off report.
- `banbury_aps/plant_rules.py` — the resolved runtime view that solver code reads
  instead of literals.
- `plant.yaml` / `scenario_template.yaml` — the data files, where every key is
  present as an explicit commented slot.

## Why a register instead of `.get(key, fallback)`

The previous code read operational rules with inline fallbacks. A missing key
therefore produced a plausible number with no record that the number was
invented: `compounds[].age_after_sec` defaulted to `0`, which silently deleted
eight hours of ageing, and `ZFLAP.mix_sec.B` defaulted to `180`. The register
makes the distinction explicit and machine-readable, so a run can report its own
gaps instead of the code hiding them.

## Provenance levels

| Level | Meaning | Behaviour when the key is absent |
|---|---|---|
| `confirmed` | Backed by a plant-signed source document. | The registered default is used and is itself the signed value. |
| `provisional` | A real number that reproduces current behaviour, but the plant has not signed it. | The registered default is used, and the parameter is reported in the sign-off sheet. |
| `unset` | No value and no safe placeholder exists. | The matching constraint is switched off. This is a modelling gap, not a data gap. |

An explicit `null` in a data file withdraws any default: the parameter resolves
to `unset` regardless of its registered level. That is how a caller says "do not
guess on my behalf".

## Current state

85 declared parameters across 17 sections: 34 confirmed, 35 provisional,
16 unset.

```python
from banbury_aps.model_parameters import provisional_report

for row in provisional_report(plant, scenario):
    print(row["symbol"], row["key"], row["state"], row["default"])
```

`validate_inputs()["parameter_provenance"]` returns the same information as a
count, so a run can log it:

```python
{"unset": 16, "provisional": 35, "configured": 46}
```

Validation runs at every public solve entry point through
`preflight.validate_inputs`, and reports each problem under the configuration key
that caused it (`parameter_seconds`, `parameter_fraction`, `parameter_integer`,
`parameter_enum`, `parameter_flag`, `parameter_compound_set`,
`parameter_machine_set`, `parameter_compound_map`, `parameter_seconds_map`,
`parameter_batch_cap`, `parameter_setup_matrix`, `parameter_freeze_scope`).

Two rules keep the checks honest:

- Machine-name validation only runs against a value the user actually wrote. A
  registered default such as `between_priority_sec: {A,B,C}` names the production
  plant and must not fail a model that defines a single mixer.
- A registered default that is not itself valid is an import-time error, so the
  registry cannot drift away from its own contract.

## Declared but not implemented

Three parameters are declared because the model defines them, and they reject
rather than degrade, because silently treating them as something else would be a
semantic mismatch rather than a default:

| Key | Declared value | Why it is rejected |
|---|---|---|
| `shift_extension_policy.selection: milp_decision` | `t_o` as a decision variable | The shift option is a fixed calendar; there is no selection binary in any engine. |
| `machine_downtime[].kind: soft` | `k_mw` | A soft outage needs a `V_imw` violation variable and the `pi_mw` penalty term. Neither exists, so every interval is hard. |
| `rules.soft_downtime_penalty` | `pi_mw` | Same reason; setting it does not create the mechanism. |

The remaining `unset` parameters are data gaps rather than behaviour switches:
`a_c^max` (expiry, needs QA), `b_mcarry` (cleaning debt), `d_B0` and `f_A0`
(initial B contamination, FCQRW before start), `b_BRW` (rework-on-B licence, which
the model needs as a quantity rather than a flag), `g_0vm` and `g_im^0` (initial
and first-priority setup), `E_i^max`, `Q_l` and `d_l` (opening inventory as
discrete lots with release and expiry), `Q_p^base` (line-rework denominator), and
the 14-day bladder cycle.

## What the runtime view changed

`core.py` no longer hardcodes a compound or a number. Each rule it owns is
resolved from the register and shared with the batch-cap fit, so the two cannot
drift:

| Was | Is now |
|---|---|
| `t not in {"CQR","900","MSL","White"}` and `not type_is_final(t)` | `rules.a_excluded_types` |
| `type_is_final(t) or t in {...}` | `rules.b_included_types` |
| `t == "Process Rework"`, `compound == "BHLVX"`, `t in {"CQR","900"}` | `rules.forced_machines_by_type`, `rules.forced_machines_by_compound` |
| `rules.get("b_extra_masters", ["DJKUW","DHSUW"])` and the other inline lists | the same keys, now registered with their fallback declared in one place |
| `{"CCQRW","CKUW"}` plus `FCQRW.mix_sec.B` default `240` | `rules.b_pre_clean_compounds_900`, `rules.pre_clean_compound_900` |
| `{"AHSUW","AHTUW"}` plus `c_zflap_clean_sec` default `180` | `rules.c_cleaning_trigger_compounds`, `rules.c_zflap_clean_sec` |
| `2 * ZFLAP.mix_sec.B` in the B changeover | `rules.cleaning_batch_multiplier`, `rules.cleaner_compound` |
| `max(0, qty - 1) * inter_batch_gap` | `rules.load_unload_sec` with `rules.load_unload_counts_per_batch` deciding `(q-1)` versus `q` |
| `60` / `30` / `999999` batch-cap defaults | the three registered keys, with `rules.max_batches_per_compound_machine` added |
| `["GIKUW","GILUW","GJKVW"]` duplicated across six modules | `rules.special_final_120min_compounds`, read once |
| `line_rework_daily_fraction` default `0.30` | registered, plus `scenario.line_rework_base_by_compound` for the denominator the plant text leaves undefined |

`rules.setup_sec_by_transition` already existed but only the v4 engines read it.
It is now resolved through the shared view, so every engine that calls
`core.transition_setup` honours an explicitly configured pair.

## Caching

The machine-sequencing loops ask for durations and setups millions of times, so
the full validation cannot run per call. `resolved_plant_rules` keys a bounded
cache on the identity of `plant.rules` plus the content of the three scenario
keys that feed it, and re-checks the entry with plain `dict` equality against the
snapshot taken at resolve time. Any in-place edit therefore forces a fresh
resolution, and a shallow plant copy stays on the cache path. On the stress
benchmark this keeps the layer within roughly 20% of the pre-parameterization
runtime.

## Adding a parameter

1. Declare a `Parameter` with its symbol, key, description, provenance, default
   and section, and add it to `REGISTRY`. The symbol and key must both be unique;
   a duplicate raises at import.
2. Give it an explicit value in `plant.yaml` or `scenario_template.yaml` with a
   comment stating what the number is and where it came from.
3. If solver code needs it, add it to the relevant dataclass in `plant_rules.py`
   and read it from there. Do not call `rules.get(...)` with a new fallback.
4. Add the value to the validation switch in `validate_parameter_contract`.
5. Cover both the default and an override in `tests/test_model_parameters.py`.
