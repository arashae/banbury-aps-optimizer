from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer
from banbury_aps import SolveResult, validate_inputs
from banbury_aps.lot_policy_validation import (
    validate_lot_sizing_policy,
    validate_result_lot_bounds,
)


def _base():
    plant = optimizer.load_yaml(ROOT / "plant.yaml")
    scenario = {
        "horizon_sec": 100000,
        "default_due_sec": 100000,
        "allow_unmet": True,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 100000}],
            "B": [{"start_sec": 0, "end_sec": 100000}],
            "C": [{"start_sec": 0, "end_sec": 100000}],
        },
        "machine_downtime": {"A": [], "B": [], "C": []},
        "demand_by_product": {},
        "usable_inventory": {},
        "direct_requirements": {},
        "release_by_compound_sec": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "blocked_compounds": [],
        "due_by_product_sec": {},
        "product_priority": {},
        "fixed_jobs": {},
    }
    return plant, scenario


def _rules(report):
    return {row["rule"] for row in report["errors"]}


def test_public_preflight_rejects_truthy_string_enabled_flag():
    plant, scenario = _base()
    scenario["lot_sizing_policy"] = {
        "enabled": "false",
        "default_min_batches_per_job": 1,
    }
    report = validate_inputs(plant, scenario)
    assert not report["valid"]
    assert "lot_sizing_policy_enabled" in _rules(report)


def test_lot_policy_rejects_unknown_compound_and_fractional_bound():
    plant, scenario = _base()
    scenario["lot_sizing_policy"] = {
        "enabled": True,
        "by_compound": {
            "TYPO": {"min_batches_per_job": 3},
            "BHLVX": {"max_batches_per_job": 3.5},
        },
    }
    errors = validate_lot_sizing_policy(plant, scenario)
    rules = {row["rule"] for row in errors}
    assert "lot_sizing_policy_compound" in rules
    assert "lot_sizing_policy_bound" in rules


def test_merged_plant_scenario_bounds_are_checked_before_generation():
    plant, scenario = _base()
    plant = deepcopy(plant)
    plant["rules"]["lot_sizing_policy"] = {
        "enabled": True,
        "default_min_batches_per_job": 2,
        "default_max_batches_per_job": 10,
    }
    scenario["lot_sizing_policy"] = {
        "default_min_batches_per_job": 12,
    }
    errors = validate_lot_sizing_policy(plant, scenario)
    assert any(row["rule"] == "lot_sizing_policy_bounds" for row in errors)


def test_explicit_output_lot_bound_audit_reports_undersized_row():
    plant, scenario = _base()
    scenario["lot_sizing_policy"] = {
        "enabled": True,
        "default_min_batches_per_job": 5,
        "default_max_batches_per_job": 10,
    }
    result = SolveResult(
        status="HEURISTIC_FEASIBLE",
        success=True,
        objective=0.0,
        mip_gap=None,
        solve_seconds=0.0,
        message="fixture",
        schedule=[
            {
                "job_id": "fake",
                "compound": "BHLVX",
                "qty_batches": 2,
                "machine": "A",
                "start_sec": 0,
                "end_sec": 1,
            }
        ],
        unscheduled=[],
        kpis={},
    )
    errors = validate_result_lot_bounds(result, plant, scenario)
    assert errors
    assert errors[0]["rule"] == "lot_sizing_bounds"
    assert errors[0]["minimum"] == 5
    assert errors[0]["maximum"] == 10


def test_valid_policy_has_no_structural_errors():
    plant, scenario = _base()
    scenario["lot_sizing_policy"] = {
        "enabled": True,
        "default_min_batches_per_job": 3,
        "default_max_batches_per_job": 15,
        "by_compound": {
            "BHLVX": {"min_batches_per_job": 4, "max_batches_per_job": 10}
        },
    }
    assert validate_lot_sizing_policy(plant, scenario) == []
