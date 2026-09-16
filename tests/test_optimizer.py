from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


@lru_cache(maxsize=None)
def load_case(name: str):
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / name)
    result = o.solve_auto(plant, scenario)
    validation = o.validate_result(result, plant, scenario)
    assert validation["valid"], validation["errors"]
    return result, validation


def test_small_exact_case_is_optimal():
    result, _ = load_case("scenario_small.yaml")
    assert result.status == "OPTIMAL"
    assert result.kpis["engine"] == "highs_milp_v2"
    assert result.kpis["unscheduled_batches"] == 0


def test_stress_case_is_feasible_and_on_time():
    result, _ = load_case("scenario_stress.yaml")
    assert result.success
    assert result.kpis["solver_selection"]["selected_engine"] == "hybrid_local_search"
    assert result.kpis["engine"] in {
        "hybrid_gap_insertion_v2",
        "hybrid_local_search_v2",
    }
    assert result.kpis["unscheduled_batches"] == 0
    assert result.kpis["total_tardiness_sec"] == 0


def test_local_search_improves_stress_incumbent():
    result, _ = load_case("scenario_stress.yaml")
    local = result.kpis.get("local_search")
    assert local and local["attempted"]
    assert local["final_score"] <= local["initial_score"] + 1e-6
    assert local.get("improvement", 0) > 0
    assert result.kpis["heavy_adjacencies"] == 0


def test_special_final_priority_limits_and_spacing():
    result, _ = load_case("scenario_stress.yaml")
    rows = sorted(
        [r for r in result.schedule if r["compound"] == "GIKUW"],
        key=lambda r: r["start_sec"],
    )
    assert all(r["qty_batches"] <= 8 for r in rows)
    for left, right in zip(rows, rows[1:]):
        assert right["start_sec"] >= left["end_sec"] + 7200 - 1e-6


def test_machine_eligibility_rules():
    result, _ = load_case("scenario_stress.yaml")
    assert all(
        not (r["machine"] == "A" and r["type"] == "Final")
        for r in result.schedule
    )
    assert all(
        r["machine"] == "A"
        for r in result.schedule
        if r["compound"] == "BHLVX"
    )


def _direct_two_final_scenario():
    return {
        "horizon_sec": 25200,
        "default_due_sec": 25200,
        "allow_unmet": False,
        "engine": "heuristic",
        "heuristic_restarts": 10,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 25200}],
            "B": [{"start_sec": 0, "end_sec": 25200}],
            "C": [{"start_sec": 0, "end_sec": 25200}],
        },
        "demand_by_product": {},
        "usable_inventory": {},
        "due_by_product_sec": {},
        "direct_requirements": {"GHSUW": 10, "GHTUW": 10},
        "direct_due_sec": 25200,
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
    }


def test_gap_insertion_uses_space_before_frozen_job():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _direct_two_final_scenario()
    scenario["fixed_jobs"] = {
        "DIRECT__GHSUW__L1": {"machine": "B", "start_sec": 5000}
    }

    result = o.heuristic_solve(plant, scenario)
    validation = o.validate_result(result, plant, scenario)
    assert validation["valid"], validation["errors"]

    inserted = next(
        row for row in result.schedule if row["job_id"] == "DIRECT__GHTUW__L1"
    )
    assert inserted["end_sec"] <= 5000


def test_machine_downtime_is_removed_from_effective_calendar():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _direct_two_final_scenario()
    scenario["machine_downtime"] = {
        "B": [{"start_sec": 1000, "end_sec": 8000}]
    }

    result = o.heuristic_solve(plant, scenario)
    validation = o.validate_result(result, plant, scenario)
    assert validation["valid"], validation["errors"]

    for row in result.schedule:
        if row["machine"] == "B":
            assert not (row["start_sec"] < 8000 and row["end_sec"] > 1000)


def test_freeze_window_preserves_baseline_jobs_exactly():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    scenario["engine"] = "heuristic"
    scenario["heuristic_restarts"] = 10

    baseline_result = o.heuristic_solve(plant, scenario)
    baseline = {
        row["job_id"]: {
            "machine": row["machine"],
            "start_sec": row["start_sec"],
        }
        for row in baseline_result.schedule
    }

    replanning = deepcopy(scenario)
    replanning["baseline_schedule"] = baseline
    replanning["freeze_until_sec"] = 1000

    result = o.heuristic_solve(plant, replanning)
    validation = o.validate_result(result, plant, replanning)
    assert validation["valid"], validation["errors"]

    frozen = {
        job_id: spec
        for job_id, spec in baseline.items()
        if spec["start_sec"] < replanning["freeze_until_sec"]
    }
    assert frozen
    by_id = {row["job_id"]: row for row in result.schedule}
    for job_id, spec in frozen.items():
        assert by_id[job_id]["machine"] == spec["machine"]
        assert by_id[job_id]["start_sec"] == spec["start_sec"]


def test_exact_engine_respects_machine_downtime():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    scenario["machine_downtime"] = {
        "A": [{"start_sec": 0, "end_sec": 3000}]
    }
    scenario["solver_time_limit_sec"] = 30

    result = o.solve(plant, scenario)
    validation = o.validate_result(result, plant, scenario)
    assert result.status == "OPTIMAL"
    assert result.kpis["engine"] == "highs_milp_v2"
    assert validation["valid"], validation["errors"]

    for row in result.schedule:
        if row["machine"] == "A":
            assert not (row["start_sec"] < 3000 and row["end_sec"] > 0)


def test_exact_engine_preserves_valid_freeze_window():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    heuristic_scenario = deepcopy(scenario)
    heuristic_scenario["heuristic_restarts"] = 10

    baseline_result = o.heuristic_solve(plant, heuristic_scenario)
    baseline = {
        row["job_id"]: {
            "machine": row["machine"],
            "start_sec": row["start_sec"],
        }
        for row in baseline_result.schedule
    }
    replanning = deepcopy(scenario)
    replanning["baseline_schedule"] = baseline
    replanning["freeze_until_sec"] = 1000
    replanning["solver_time_limit_sec"] = 30

    result = o.solve(plant, replanning)
    validation = o.validate_result(result, plant, replanning)
    assert result.status == "OPTIMAL"
    assert validation["valid"], validation["errors"]

    frozen = {
        job_id: spec
        for job_id, spec in baseline.items()
        if spec["start_sec"] < replanning["freeze_until_sec"]
    }
    assert frozen
    by_id = {row["job_id"]: row for row in result.schedule}
    for job_id, spec in frozen.items():
        assert by_id[job_id]["machine"] == spec["machine"]
        assert by_id[job_id]["start_sec"] == spec["start_sec"]


def test_downtime_fragmentation_changes_lot_splitting():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = {
        "horizon_sec": 5000,
        "default_due_sec": 5000,
        "allow_unmet": False,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 5000}],
            "B": [{"start_sec": 0, "end_sec": 5000}],
            "C": [{"start_sec": 0, "end_sec": 5000}],
        },
        "machine_downtime": {
            "A": [{"start_sec": 3500, "end_sec": 5000}]
        },
        "demand_by_product": {},
        "usable_inventory": {},
        "due_by_product_sec": {},
        "direct_requirements": {"CIKUX": 20},
        "direct_due_sec": 5000,
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
    }
    jobs, _, _, _ = o.generate_jobs(plant, scenario)
    quantities = [job.qty for job in jobs if job.compound == "CIKUX"]
    assert quantities == [16, 4], quantities


def test_preflight_rejects_bad_master_data_before_solving():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    scenario["demand_by_product"]["UNKNOWN_PRODUCT"] = 1
    scenario["shifts"]["A"].append({"start_sec": 100, "end_sec": 200})

    try:
        o.generate_jobs(plant, scenario)
    except ValueError as exc:
        message = str(exc)
        assert "Invalid Banbury APS input" in message
        assert "demand_product" in message or "overlapping_shifts" in message
    else:
        raise AssertionError("invalid inputs must fail before job generation/solve")
