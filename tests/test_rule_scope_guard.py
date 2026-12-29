from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer
from banbury_aps.rule_contracts import assert_solver_rule_scope_supported


def _plant(scope):
    return {
        "machines": {"A": {}, "B": {}},
        "compounds": {
            "X": {
                "type": "Master 1",
                "mix_sec": {"A": 10, "B": 10},
                "age_after_sec": 0,
            }
        },
        "routes": {},
        "rules": {
            "eligibility_overrides": {"X": ["A", "B"]},
            "weighing_heavy_masters": ["X"],
            "weighing_policy_machines": scope,
        },
    }


def _scenario(engine, objective_mode):
    return {
        "engine": engine,
        "objective_mode": objective_mode,
        "horizon_sec": 100,
        "default_due_sec": 100,
        "allow_unmet": True,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 100}],
            "B": [{"start_sec": 0, "end_sec": 100}],
        },
        "machine_downtime": {"A": [], "B": []},
        "demand_by_product": {},
        "usable_inventory": {},
        "direct_requirements": {"X": 1},
        "fixed_jobs": {},
    }


def test_restricted_weighing_scope_fails_fast_in_public_heuristic_path():
    with pytest.raises(ValueError, match="weighing_policy_machines"):
        optimizer.solve_auto(
            _plant(["A"]),
            _scenario("heuristic", "hierarchical_v3"),
        )


def test_restricted_weighing_scope_fails_fast_in_public_exact_path():
    with pytest.raises(ValueError, match="weighing_policy_machines"):
        optimizer.solve_auto(
            _plant(["A"]),
            _scenario("milp", "legacy_weighted"),
        )


def test_full_machine_scope_is_equivalent_to_current_implementation():
    # The guard is about silent narrowing. Explicitly requesting every configured
    # machine is equivalent to the current all-path implementation and is allowed.
    assert_solver_rule_scope_supported(_plant(["A", "B"]))
