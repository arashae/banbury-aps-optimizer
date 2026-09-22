from copy import deepcopy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


def _scheduled_case():
    scenario = {
        "horizon_sec": 40000,
        "default_due_sec": 40000,
        "direct_due_sec": 40000,
        "allow_unmet": True,
        "engine": "heuristic",
        "objective_mode": "hierarchical_v3",
        "heuristic_restarts": 1,
        "shifts": {
            "A": [],
            "B": [{"start_sec": 0, "end_sec": 40000}],
            "C": [],
        },
        "machine_downtime": {"A": [], "B": [], "C": []},
        "demand_by_product": {},
        "usable_inventory": {},
        "direct_requirements": {"GHSUW": 1},
        "release_by_compound_sec": {},
        "blocked_compounds": [],
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
        "production_utility_policy": {"enabled": False},
        "shift_extension_policy": {"enabled": False},
    }
    return scenario


def _optional_unscheduled_case():
    scenario = _scheduled_case()
    scenario["blocked_compounds"] = ["GHSUW"]
    return scenario


def test_validator_rejects_nonfinite_times_without_crashing():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _scheduled_case()
    result = o.solve_auto(plant, scenario)
    assert result.success

    tampered = deepcopy(result)
    tampered.schedule[0]["start_sec"] = float("nan")

    validation = o.validate_result(tampered, plant, scenario)
    assert not validation["valid"]
    assert any(error["rule"] == "row_numeric" for error in validation["errors"])


def test_validator_checks_reported_identity_and_derived_fields():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _scheduled_case()
    result = o.solve_auto(plant, scenario)
    assert result.success

    tampered = deepcopy(result)
    row = tampered.schedule[0]
    row["type"] = "WRONG"
    row["source"] = "wrong_source"
    row["duration_sec"] = float(row["duration_sec"]) + 10
    row["ready_after_age_sec"] = float(row["ready_after_age_sec"]) + 10
    row["tardiness_sec"] = float(row["tardiness_sec"]) + 10

    validation = o.validate_result(tampered, plant, scenario)
    rules = {error["rule"] for error in validation["errors"]}
    assert {
        "row_type",
        "row_source",
        "reported_duration",
        "ready_after_age",
        "tardiness_accounting",
    } <= rules


def test_validator_rejects_duplicate_and_tampered_unscheduled_rows():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _optional_unscheduled_case()
    result = o.solve_auto(plant, scenario)
    assert result.success
    assert result.unscheduled

    tampered = deepcopy(result)
    tampered.unscheduled[0]["qty"] = 999
    tampered.unscheduled[0]["product"] = "WRONG"
    tampered.unscheduled.append(deepcopy(tampered.unscheduled[0]))

    validation = o.validate_result(tampered, plant, scenario)
    rules = {error["rule"] for error in validation["errors"]}
    assert "duplicate_unscheduled_job_id" in rules
    assert "unscheduled_row_quantity" in rules
    assert "unscheduled_row_product" in rules
