from copy import deepcopy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o
from banbury_aps.core import machine_duration, transition_setup


def _cross_window_case():
    return {
        "horizon_sec": 3000,
        "default_due_sec": 3000,
        "allow_unmet": True,
        "engine": "heuristic",
        "heuristic_restarts": 1,
        "shifts": {
            "A": [],
            "B": [
                {"start_sec": 0, "end_sec": 1000},
                {"start_sec": 1000, "end_sec": 3000},
            ],
            "C": [],
        },
        "demand_by_product": {},
        "direct_requirements": {"GHSUW": 1, "GHTUW": 1},
        "fixed_jobs": {},
    }


def test_heuristic_enforces_setup_across_adjacent_shift_windows():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _cross_window_case()
    jobs, *_ = o.generate_jobs(plant, scenario)
    first = next(job for job in jobs if job.compound == "GHSUW")
    second = next(job for job in jobs if job.compound == "GHTUW")
    scenario["fixed_jobs"] = {
        first.id: {
            "machine": "B",
            "start_sec": 1000 - machine_duration(first, "B", plant),
        }
    }
    scenario["release_by_compound_sec"] = {"GHTUW": 1000}

    result = o.solve_auto(plant, scenario)
    validation = o.validate_result(result, plant, scenario)
    assert result.success, result.message
    assert validation["valid"], validation["errors"]
    rows = {row["compound"]: row for row in result.schedule}
    assert rows["GHTUW"]["start_sec"] >= (
        rows["GHSUW"]["end_sec"] + transition_setup(first, second, "B", plant)
    )


def test_validator_rejects_tampered_output_row_fields():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _cross_window_case()
    scenario["shifts"]["B"] = [{"start_sec": 0, "end_sec": 3000}]
    scenario["fixed_jobs"] = {}
    result = o.solve_auto(plant, scenario)
    tampered = deepcopy(result)
    tampered.schedule[0]["qty_batches"] = 99999
    tampered.schedule[0]["compound"] = "WRONG"
    validation = o.validate_result(tampered, plant, scenario)
    rules = {error["rule"] for error in validation["errors"]}
    assert {"row_quantity", "row_compound"} <= rules


def test_freeze_rejects_changed_lot_identity_and_unknown_job():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _cross_window_case()
    scenario["shifts"]["B"] = [{"start_sec": 0, "end_sec": 3000}]
    scenario["direct_requirements"] = {"GHSUW": 10}
    baseline = o.solve_auto(plant, scenario)
    assert baseline.success

    changed = deepcopy(scenario)
    changed["baseline_schedule"] = deepcopy(baseline.schedule)
    changed["freeze_until_sec"] = 2000
    changed["direct_requirements"] = {"GHSUW": 1}
    changed_result = o.solve_auto(plant, changed)
    assert not changed_result.success

    unknown = deepcopy(scenario)
    unknown["fixed_jobs"] = {"DOES_NOT_EXIST": {"machine": "B", "start_sec": 0}}
    unknown_result = o.solve_auto(plant, unknown)
    assert not unknown_result.success
    validation = o.validate_result(unknown_result, plant, unknown)
    assert any(error["rule"] == "frozen_job_unknown" for error in validation["errors"])


def test_exact_hard_due_preserves_solver_infeasible_status():
    plant = deepcopy(o.load_yaml(ROOT / "plant.yaml"))
    plant["compounds"]["GHSUW"]["mix_sec"] = {"A": 100, "B": 200}
    plant["compounds"]["GHSUW"]["age_after_sec"] = 0
    plant["rules"].setdefault("eligibility_overrides", {})["GHSUW"] = ["A", "B"]
    scenario = {
        "horizon_sec": 2000,
        "default_due_sec": 150,
        "direct_due_sec": 150,
        "allow_unmet": False,
        "engine": "milp",
        "objective_mode": "legacy_weighted",
        "hard_due_dates": True,
        "shifts": {
            "A": [{"start_sec": 1000, "end_sec": 1500}],
            "B": [{"start_sec": 0, "end_sec": 1000}],
            "C": [],
        },
        "demand_by_product": {},
        "direct_requirements": {"GHSUW": 1},
    }
    result = o.solve_auto(plant, scenario)
    assert not result.success
    assert result.status != "VALIDATION_FAILED"
    assert "INFEASIBLE" in result.status
    assert result.kpis["validation"]["diagnostic_only"] is True
    assert result.kpis["validation"]["release_eligible"] is False
    assert result.kpis["policy_objective"]["available"] is False
