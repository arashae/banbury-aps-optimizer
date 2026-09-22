from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


def test_v5_stage_fix_tolerance_is_absolute_not_scaled_by_objective_value():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    scenario.update(
        {
            "engine": "milp",
            "objective_mode": "hierarchical_v3",
            "allow_unmet": True,
            "solver_time_limit_sec": 60,
            "lexicographic_mip_rel_gap": 0.0,
            "lexicographic_fix_tolerance": 1e-6,
        }
    )

    result = o.solve_auto(plant, scenario)

    assert result.success
    assert result.status == "OPTIMAL_LEXICOGRAPHIC"
    for stage in result.kpis["lexicographic_stages"]:
        if stage["status"] == "TRIVIAL_ZERO":
            assert stage["fix_tolerance_abs"] == 0.0
        else:
            assert stage["fix_tolerance_abs"] == pytest.approx(1e-6)

    # At least one time-valued objective should be much larger than the tolerance;
    # the recorded fixing tolerance must nevertheless remain 1e-6 rather than
    # tolerance * abs(objective_value).
    large_stage = next(
        stage
        for stage in result.kpis["lexicographic_stages"]
        if stage["name"] in {"total_tardiness_sec", "makespan_sec"}
        and abs(float(stage.get("objective_value", 0.0))) > 1.0
    )
    assert large_stage["fix_tolerance_abs"] == pytest.approx(1e-6)
