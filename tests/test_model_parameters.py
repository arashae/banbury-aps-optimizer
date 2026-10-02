"""Contract tests for the declared model parameter surface.

These tests guard three promises:

1. the registry is internally consistent (no duplicate symbol or key, every
   registered default is itself valid),
2. a key present in the configuration always wins over the registered default,
   and an explicit ``null`` withdraws a default instead of silently keeping it,
3. the resolved runtime view reproduces the pre-parameterization behaviour for
   every rule it now owns, and honours a configured override when given one.
"""

from __future__ import annotations

import collections
import copy
from pathlib import Path

import pytest

import banbury_aps as o
from banbury_aps import model_parameters as mp
from banbury_aps import plant_rules as pr
from banbury_aps.core import Job, eligible_machines, machine_duration, transition_setup
from banbury_aps.preflight import validate_inputs

ROOT = Path(__file__).resolve().parents[1]


def _plant() -> dict:
    return o.load_yaml(ROOT / "plant.yaml")


def _scenario() -> dict:
    return o.load_yaml(ROOT / "scenario_template.yaml")


# ---------------------------------------------------------------------------
# Registry consistency
# ---------------------------------------------------------------------------


def test_registry_has_no_duplicate_symbol_or_key():
    symbols = [p.symbol for p in mp.REGISTRY]
    keys = [p.key for p in mp.REGISTRY]
    assert not [k for k, v in collections.Counter(symbols).items() if v > 1]
    assert not [k for k, v in collections.Counter(keys).items() if v > 1]


def test_every_registered_default_survives_its_own_validation():
    assert mp.validate_parameter_contract(_plant(), _scenario()) == []


def test_confirmed_parameters_all_declare_a_default_or_are_required():
    for parameter in mp.REGISTRY:
        if parameter.provenance is mp.Provenance.UNSET:
            assert parameter.default is None, parameter.key
        else:
            assert parameter.description, parameter.key


def test_provenance_report_lists_every_unconfirmed_parameter():
    rows = mp.provisional_report(_plant(), _scenario())
    by_key = {row["key"]: row for row in rows}
    assert set(by_key) == {
        p.key for p in mp.REGISTRY if p.provenance is not mp.Provenance.CONFIRMED
    }
    assert any(row["state"] == "unset" for row in rows)
    assert any(row["state"] == "provisional" for row in rows)


# ---------------------------------------------------------------------------
# Resolution semantics
# ---------------------------------------------------------------------------


def test_configured_value_overrides_the_registered_default():
    plant = _plant()
    plant["rules"]["c_zflap_clean_sec"] = 999
    scenario = _scenario()
    value, _ = mp.resolve(mp.C_ZFLAP_CLEAN_SECONDS, plant, scenario)
    assert value == 999


def test_explicit_null_withdraws_a_default_and_marks_it_unset():
    plant = _plant()
    plant["rules"]["c_zflap_clean_sec"] = None
    scenario = _scenario()
    value, provenance = mp.resolve(mp.C_ZFLAP_CLEAN_SECONDS, plant, scenario)
    assert value is None
    assert provenance is mp.Provenance.UNSET


def test_scenario_prefixed_key_is_read_from_the_scenario_document():
    plant = _plant()
    scenario = _scenario()
    scenario["weighing_lead_sec"] = 1234
    value, _ = mp.resolve(mp.WEIGHING_RELEASE_SECONDS, plant, scenario)
    assert value == 1234


def test_a_scenario_key_is_not_looked_up_inside_the_plant_document():
    plant = _plant()
    plant["scenario"] = {"allow_emergency_binvx_on_c": True}
    scenario = _scenario()
    value, _ = mp.resolve(mp.EMERGENCY_BINVX_ON_C, plant, scenario)
    assert value is False


# ---------------------------------------------------------------------------
# Validation of the declared surface
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda p, s: p["rules"].__setitem__("c_zflap_clean_sec", -1), "parameter_seconds"),
        (lambda p, s: p["rules"].__setitem__("line_rework_daily_fraction", 1.5), "parameter_fraction"),
        (lambda p, s: p["rules"].__setitem__("cleaning_batch_multiplier", 0), "parameter_integer"),
        (lambda p, s: p["rules"].__setitem__("ageing_reference", "priority_middle"), "parameter_enum"),
        (lambda p, s: p["rules"].__setitem__("load_unload_counts_per_batch", "per_banana"), "parameter_enum"),
        (lambda p, s: p["rules"].__setitem__("max_batches_per_priority", {"NOPE": 5}), "parameter_compound_map"),
        (lambda p, s: p["rules"].__setitem__("load_unload_sec", {"NOPE": {"A": 1}}), "parameter_seconds_map"),
        (lambda p, s: p["rules"].__setitem__("between_priority_sec", {"Z": 5}), "parameter_seconds"),
        (lambda p, s: p["rules"].__setitem__("heavy_master_machines", ["Z"]), "parameter_machine_set"),
        (lambda p, s: s.__setitem__("freeze_scope", {"Z": ["Final"]}), "parameter_freeze_scope"),
        (lambda p, s: s["shift_extension_policy"].__setitem__("selection", "milp_decision"), "parameter_enum"),
    ],
)
def test_malformed_parameter_is_reported_under_its_own_key(mutate, expected):
    plant, scenario = _plant(), _scenario()
    mutate(plant, scenario)
    report = validate_inputs(plant, scenario)
    assert not report["valid"]
    assert any(error["rule"] == expected for error in report["errors"]), report["errors"]


def test_valid_plant_reports_no_parameter_error():
    report = validate_inputs(_plant(), _scenario())
    assert report["valid"]
    assert report["error_count"] == 0


def test_soft_downtime_is_rejected_instead_of_being_treated_as_hard():
    plant, scenario = _plant(), _scenario()
    scenario["machine_downtime"]["C"] = [
        {"start_sec": 0, "end_sec": 600, "kind": "soft"}
    ]
    report = validate_inputs(plant, scenario)
    assert not report["valid"]
    assert any(
        "machine_downtime" in error["detail"] and "kind" in error["detail"]
        for error in report["errors"]
    ), report["errors"]


def test_provenance_summary_counts_state_and_configured_columns():
    report = validate_inputs(_plant(), _scenario())
    summary = report["parameter_provenance"]
    assert summary["unset"] > 0
    assert summary["provisional"] > 0
    assert summary["configured"] > 0


# ---------------------------------------------------------------------------
# Runtime view: defaults reproduce the previous behaviour
# ---------------------------------------------------------------------------


def test_resolved_rules_are_unchanged_for_the_shipped_plant():
    plant = _plant()
    rules = pr.resolved_plant_rules(plant, _scenario())
    assert rules.processing.inter_batch_gap_default_sec == 0
    assert rules.setup.base_sec_by_machine == {"A": 120, "B": 120, "C": 300}
    assert rules.setup.cleaning_batches() == 2
    assert rules.caps.default_max == 999999
    assert rules.caps.final_max == 60
    assert rules.caps.line_rework_max == 30
    assert rules.special_final_compounds == ("GIKUW", "GILUW", "GJKVW")
    assert rules.special_final_separation_sec == 7200
    assert rules.line_rework_fraction == pytest.approx(0.30)
    assert rules.eligibility.forced_by_compound["BHLVX"] == ("A",)
    assert rules.eligibility.forced_by_type["Process Rework"] == ("A",)


def test_resolved_rules_survive_a_shallow_plant_copy():
    """The local-search loops pass a shallow copy on every candidate."""
    plant = _plant()
    rules = pr.resolved_plant_rules(plant, _scenario())
    assert pr.resolved_plant_rules(dict(plant), _scenario()) is rules


def test_resolved_rules_are_recomputed_after_an_in_place_rule_edit():
    plant = _plant()
    before = pr.resolved_plant_rules(plant, _scenario())
    plant["rules"]["c_zflap_clean_sec"] = 42
    after = pr.resolved_plant_rules(plant, _scenario())
    assert after is not before
    assert after.setup.c_cleaning_trigger_sec == 42


def test_resolved_rules_are_recomputed_after_a_scenario_flag_edit():
    plant = _plant()
    scenario = _scenario()
    assert pr.resolved_plant_rules(plant, scenario).eligibility.allow_emergency_on_c is False
    scenario["allow_emergency_binvx_on_c"] = True
    assert pr.resolved_plant_rules(plant, scenario).eligibility.allow_emergency_on_c is True


# ---------------------------------------------------------------------------
# Runtime view: configuration actually changes behaviour
# ---------------------------------------------------------------------------


def test_configured_pairwise_setup_wins_over_the_base_and_cleaning_rule():
    plant = _plant()
    plant["rules"]["setup_sec_by_transition"] = {"B": {"GJKUW": {"DJKUW": 111}}}
    rules = pr.resolved_plant_rules(plant, _scenario())
    final = Job("f", "GJKUW", 1, "JKU", 0, 1, "Final")
    master = Job("d", "DJKUW", 1, "JKU", 1, 1, "Master 2")
    assert rules.setup.pairwise_sec("B", "GJKUW", "DJKUW") == 111
    # Without the override the legacy 2xZFLAP rule plus the base gap applies.
    assert transition_setup(final, master, "B", plant) == 111
    del plant["rules"]["setup_sec_by_transition"]
    assert transition_setup(final, master, "B", plant) == 120 + 2 * 180


def test_configured_cleaning_multiplier_changes_the_b_changeover():
    plant = _plant()
    final = Job("f", "GJKUW", 1, "JKU", 0, 1, "Final")
    master = Job("d", "DJKUW", 1, "JKU", 1, 1, "Master 2")
    assert transition_setup(final, master, "B", plant) == 120 + 2 * 180
    plant["rules"]["cleaning_batch_multiplier"] = 3
    assert transition_setup(final, master, "B", plant) == 120 + 3 * 180


def test_load_unload_time_extends_the_priority_duration():
    plant = _plant()
    scenario = _scenario()
    job = Job("j", "CJKUX", 3, "JKU", 0, 1, "Master 1")
    before = machine_duration(job, "A", plant)
    plant["rules"]["load_unload_sec"] = {"CJKUX": {"A": 60}}
    after = machine_duration(job, "A", plant)
    # three batches => two inter-batch gaps
    assert after - before == 120
    plant["rules"]["load_unload_counts_per_batch"] = "every_batch"
    assert machine_duration(job, "A", plant) - before == 180


def test_fixed_inside_priority_time_applies_once_per_priority():
    plant = _plant()
    plant["rules"]["fixed_inside_priority_sec"] = {"CJKUX": {"A": 500}}
    one = machine_duration(Job("j", "CJKUX", 1, "JKU", 0, 1, "Master 1"), "A", plant)
    four = machine_duration(Job("j", "CJKUX", 4, "JKU", 0, 1, "Master 1"), "A", plant)
    assert four - one == 3 * 305


def test_machine_specific_batch_cap_overrides_the_compound_cap():
    plant = _plant()
    scenario = _scenario()
    job = Job("j", "CIKUX", 1, "IKU", 0, 1, "Master 1")
    before = machine_duration(job, "A", plant)
    plant["rules"]["max_batches_per_compound_machine"] = {"CIKUX": {"A": 7}}
    after = machine_duration(job, "A", plant)
    assert before == after  # duration is independent of the cap
    rules = pr.resolved_plant_rules(plant, scenario)
    assert rules.caps.cap("CIKUX", "Master 1", "A") == 7
    assert rules.caps.cap("CIKUX", "Master 1", "B") == 20


def test_forced_machines_by_type_replaces_the_hardcoded_restriction():
    plant = _plant()
    scenario = _scenario()
    assert eligible_machines("BHLVX", plant, scenario) == ["A"]

    # Master Single is not in b_included_types, so a "B" restriction removes every
    # candidate: a forced list restricts, it never grants eligibility.
    plant["rules"]["forced_machines_by_compound"] = {}
    plant["rules"]["forced_machines_by_type"] = {"Master Single": ["B"]}
    assert eligible_machines("BHLVX", plant, scenario) == []

    plant["rules"]["b_included_types"] = ["Final", "CQR", "900", "MSL", "White", "Master Single"]
    assert eligible_machines("BHLVX", plant, scenario) == ["B"]


def test_a_excluded_types_controls_which_machines_a_type_may_use():
    plant = _plant()
    scenario = _scenario()
    assert "A" not in eligible_machines("GJKUW", plant, scenario)
    plant["rules"]["a_excluded_types"] = ["CQR", "900", "MSL", "White"]
    assert "A" in eligible_machines("GJKUW", plant, scenario)


def test_line_rework_base_can_be_overridden_explicitly():
    scenario = _scenario()
    scenario["usable_inventory"] = {"GJKUW": 10}
    scenario["line_rework_requested"] = {"ZJKUW": 100}
    plain = o.generate_jobs(_plant(), copy.deepcopy(scenario))
    assert any("rework rule" in warning for warning in plain[3])

    scenario["line_rework_base_by_compound"] = {"GJKUW": 1000}
    overridden = o.generate_jobs(_plant(), copy.deepcopy(scenario))
    assert not any("rework rule" in warning for warning in overridden[3])


def test_special_final_set_comes_from_the_plant_register():
    plant = _plant()
    scenario = _scenario()
    scenario["demand_by_product"] = {"IKU": 1}
    scenario["due_by_product_sec"] = {}
    plant["rules"]["special_final_120min_compounds"] = ["GIKUW"]
    rules = pr.resolved_plant_rules(plant, scenario)
    assert rules.special_final_compounds == ("GIKUW",)
