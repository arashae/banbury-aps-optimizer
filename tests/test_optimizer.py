from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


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
    assert result.kpis["unscheduled_batches"] == 0


def test_stress_case_is_feasible_and_on_time():
    result, _ = load_case("scenario_stress.yaml")
    assert result.success
    assert result.kpis["unscheduled_batches"] == 0
    assert result.kpis["total_tardiness_sec"] == 0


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
