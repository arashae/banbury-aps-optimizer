from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.preflight import validate_inputs


def _plant():
    return {
        "machines": {"A": {}},
        "compounds": {
            "SHARED": {
                "type": "Master Single",
                "mix_sec": {"A": 10},
                "age_after_sec": 0,
            },
            "FP": {"type": "Final", "mix_sec": {"A": 10}, "age_after_sec": 0},
            "FQ": {"type": "Final", "mix_sec": {"A": 10}, "age_after_sec": 0},
        },
        "routes": {
            "P": ["SHARED", "FP"],
            "Q": ["SHARED", "FQ"],
        },
        "rules": {},
    }


def _scenario():
    return {
        "horizon_sec": 1000,
        "default_due_sec": 1000,
        "direct_due_sec": 1000,
        "solver_time_limit_sec": 10,
        "shifts": {"A": [{"start_sec": 0, "end_sec": 1000}]},
        "machine_downtime": {"A": []},
        "_service_demand_by_product": {"P": 10, "Q": 10},
        # Prepared production target: P has optional surplus, Q does not.
        "demand_by_product": {"P": 15, "Q": 10},
        "usable_inventory": {"SHARED": 5},
        "production_utility_policy": {"enabled": True},
        "direct_requirements": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "due_by_product_sec": {},
        "blocked_compounds": [],
    }


def test_surplus_cannot_preallocate_shared_inventory_away_from_service():
    report = validate_inputs(_plant(), _scenario())
    assert not report["valid"]
    violation = next(
        row for row in report["errors"] if row["rule"] == "surplus_shared_inventory"
    )
    assert violation["compound"] == "SHARED"
    assert violation["consumers"] == ["P", "Q"]
    assert violation["surplus_products"] == ["P"]


def test_shared_inventory_without_surplus_expansion_remains_supported():
    scenario = _scenario()
    scenario["demand_by_product"] = {"P": 10, "Q": 10}
    report = validate_inputs(_plant(), scenario)
    assert not any(
        row["rule"] == "surplus_shared_inventory" for row in report["errors"]
    )


def test_negative_due_and_nonpositive_time_limit_fail_fast():
    scenario = _scenario()
    scenario["production_utility_policy"] = {"enabled": False}
    scenario["usable_inventory"] = {}
    scenario["default_due_sec"] = -1
    scenario["direct_due_sec"] = -2
    scenario["solver_time_limit_sec"] = 0
    report = validate_inputs(_plant(), scenario)
    rules = [row["rule"] for row in report["errors"]]
    assert rules.count("due_time") >= 2
    assert "solver_time_limit" in rules
