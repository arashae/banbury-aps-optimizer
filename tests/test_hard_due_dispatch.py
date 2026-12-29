from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer


def _plant():
    return {
        "machines": {"B": {}},
        "compounds": {
            "FINAL": {
                "type": "Final",
                "mix_sec": {"B": 10},
                "age_after_sec": 0,
            }
        },
        "routes": {"P": ["FINAL"]},
        "rules": {},
    }


def _scenario(engine):
    return {
        "engine": engine,
        "objective_mode": "hierarchical_v3",
        "horizon_sec": 100,
        "solver_time_limit_sec": 10,
        "hard_due_dates": True,
        "default_due_sec": 100,
        "direct_due_sec": 100,
        "due_by_product_sec": {"P": 100},
        "shifts": {"B": [{"start_sec": 0, "end_sec": 100}]},
        "machine_downtime": {"B": []},
        "demand_by_product": {"P": 1},
        "usable_inventory": {},
        "allow_unmet": True,
        "direct_requirements": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "release_by_compound_sec": {},
        "blocked_compounds": [],
        "fixed_jobs": {},
        "production_utility_policy": {"enabled": False},
        "shift_extension_policy": {"enabled": False},
    }


def test_explicit_heuristic_rejects_hard_due_contract():
    with pytest.raises(ValueError, match="hard_due_dates=true requires"):
        optimizer.solve_auto(_plant(), _scenario("heuristic"))


def test_auto_forces_exact_for_hard_due_even_beyond_thresholds():
    scenario = _scenario("auto")
    scenario["exact_job_threshold"] = 0
    scenario["exact_arc_threshold"] = 0

    result = optimizer.solve_auto(_plant(), scenario)

    assert result.success
    assert result.kpis["solver_selection"]["hard_due_forced_exact"] is True
    assert result.kpis["solver_selection"]["selected_engine"] == "highs_lexicographic_v5"
    assert result.kpis["validation"]["valid"] is True
    assert all(float(row["ready_after_age_sec"]) <= 100 for row in result.schedule)
