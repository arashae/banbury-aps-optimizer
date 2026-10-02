from copy import deepcopy
from pathlib import Path
import math
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer
from banbury_aps.preflight import validate_inputs


def _base():
    plant = optimizer.load_yaml(ROOT / "plant.yaml")
    scenario = {
        "horizon_sec": 10000,
        "default_due_sec": 10000,
        "allow_unmet": True,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 10000}],
            "B": [{"start_sec": 0, "end_sec": 10000}],
            "C": [{"start_sec": 0, "end_sec": 10000}],
        },
        "machine_downtime": {"A": [], "B": [], "C": []},
        "demand_by_product": {"HSU": 1},
        "usable_inventory": {},
        "direct_requirements": {},
        "release_by_compound_sec": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "blocked_compounds": [],
        "due_by_product_sec": {"HSU": 10000},
        "product_priority": {"HSU": 1},
        "fixed_jobs": {},
    }
    return plant, scenario


def _rules(report):
    return {item["rule"] for item in report["errors"]}


def test_v4_calendar_bounds_use_planning_horizon_before_runtime_preparation():
    plant, scenario = _base()
    scenario.update(
        objective_mode="hierarchical_v4",
        service_horizon_sec=10000,
        planning_horizon_sec=12000,
        freeze_until_sec=11000,
    )
    scenario["shifts"]["A"][0]["end_sec"] = 12000
    scenario["machine_downtime"]["A"] = [[11000, 11500]]
    assert validate_inputs(plant, scenario)["valid"]

    scenario["shifts"]["A"][0]["end_sec"] = 12001
    scenario["machine_downtime"]["A"] = [[11000, 12001]]
    scenario["freeze_until_sec"] = 12001
    assert {"shift_horizon", "downtime_horizon", "freeze_boundary"} <= _rules(
        validate_inputs(plant, scenario)
    )


def test_legacy_calendar_still_uses_legacy_horizon():
    plant, scenario = _base()
    scenario["shifts"]["A"][0]["end_sec"] = 11000
    assert "shift_horizon" in _rules(validate_inputs(plant, scenario))


def test_route_coefficient_must_reference_a_stage_in_that_route():
    plant, scenario = _base()
    plant = deepcopy(plant)
    plant.setdefault("route_stage_coefficients", {}).setdefault("HSU", {})[
        "BHLVX"
    ] = 1.0
    report = validate_inputs(plant, scenario)
    assert "coefficient_route_membership" in _rules(report)


def test_unknown_machines_in_downtime_and_eligibility_are_rejected():
    plant, scenario = _base()
    plant = deepcopy(plant)
    scenario = deepcopy(scenario)
    scenario["machine_downtime"]["TYPO"] = [[0, 10]]
    plant["rules"].setdefault("eligibility_overrides", {})["GHSUW"] = [
        "B",
        "TYPO",
    ]
    report = validate_inputs(plant, scenario)
    assert "scenario_machine" in _rules(report)
    assert "eligibility_override" in _rules(report)


def test_unknown_product_priority_key_is_rejected():
    plant, scenario = _base()
    scenario["product_priority"] = {"TYPO": 10}
    report = validate_inputs(plant, scenario)
    assert "product_priority" in _rules(report)


def test_nonfinite_master_data_is_rejected():
    plant, scenario = _base()
    plant = deepcopy(plant)
    plant["compounds"]["GHSUW"]["mix_sec"]["B"] = math.nan
    report = validate_inputs(plant, scenario)
    assert "mix_time" in _rules(report)


def test_fractional_priority_batch_limit_is_rejected():
    plant, scenario = _base()
    plant = deepcopy(plant)
    plant["rules"].setdefault("max_batches_per_priority", {})["GHSUW"] = 3.5
    report = validate_inputs(plant, scenario)
    assert "priority_limit" in _rules(report)
