from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer
from banbury_aps.exact import solve as exact_solve


def _minimal_scenario(**overrides):
    scenario = {
        "horizon_sec": 100,
        "shifts": {},
        "demand_by_product": {},
        "usable_inventory": {},
        "direct_requirements": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
    }
    scenario.update(overrides)
    return scenario


def test_solve_auto_rejects_unknown_engine_before_model_construction():
    with pytest.raises(ValueError, match="Unknown engine"):
        optimizer.solve_auto(
            {}, _minimal_scenario(engine="autoo", objective_mode="hierarchical_v3")
        )


def test_solve_auto_rejects_unknown_objective_before_model_construction():
    with pytest.raises(ValueError, match="Unknown objective_mode"):
        optimizer.solve_auto(
            {}, _minimal_scenario(engine="auto", objective_mode="hierachical_v3")
        )


def test_exact_dispatch_rejects_unknown_objective_instead_of_falling_to_legacy():
    plant = {
        "machines": {"A": {}},
        "compounds": {"X": {"type": "Final", "mix_sec": {"A": 1}}},
        "routes": {},
        "rules": {},
    }
    scenario = _minimal_scenario(
        objective_mode="weighted_typo",
        shifts={"A": [{"start_sec": 0, "end_sec": 100}]},
    )
    with pytest.raises(ValueError, match="Unknown objective_mode"):
        exact_solve(plant, scenario)
