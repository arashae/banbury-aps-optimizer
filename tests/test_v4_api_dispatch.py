from banbury_aps.core import SolveResult


def test_public_heuristic_dispatches_v4_to_native_constructor(monkeypatch):
    import banbury_aps.api as api

    plant = {
        "machines": {"A": {}},
        "compounds": {
            "F": {"type": "Final", "mix_sec": {"A": 100}, "age_after_sec": 0}
        },
        "routes": {"P": ["F"]},
        "rules": {
            "between_priority_sec": {"A": 0},
            "weighing_heavy_masters": [],
        },
    }
    scenario = {
        "horizon_sec": 1000,
        "objective_mode": "hierarchical_v4",
        "allow_unmet": True,
        "shifts": {"A": [{"start_sec": 0, "end_sec": 1000}]},
        "demand_by_product": {"P": 1},
        "usable_inventory": {},
    }

    called = {}

    def fake_v4(plant_arg, scenario_arg, *, seed=None):
        called["seed"] = seed
        called["objective_mode"] = scenario_arg["objective_mode"]
        return SolveResult(
            "HEURISTIC_V4_FEASIBLE",
            True,
            0.0,
            None,
            0.0,
            "ok",
            [],
            [],
            {"engine": "v4_gap_insertion_native_setup"},
        )

    monkeypatch.setattr(api, "_heuristic_solve_v4", fake_v4)
    result = api.heuristic_solve(plant, scenario, restarts=99)

    assert result.kpis["engine"] == "v4_gap_insertion_native_setup"
    assert called["objective_mode"] == "hierarchical_v4"
    assert called["seed"] == 1405


def test_public_local_search_fails_fast_for_v4():
    import banbury_aps.api as api

    plant = {
        "machines": {"A": {}},
        "compounds": {
            "F": {"type": "Final", "mix_sec": {"A": 100}, "age_after_sec": 0}
        },
        "routes": {"P": ["F"]},
        "rules": {
            "between_priority_sec": {"A": 0},
            "weighing_heavy_masters": [],
        },
    }
    scenario = {
        "horizon_sec": 1000,
        "objective_mode": "hierarchical_v4",
        "allow_unmet": True,
        "shifts": {"A": [{"start_sec": 0, "end_sec": 1000}]},
        "demand_by_product": {"P": 1},
        "usable_inventory": {},
    }
    base = SolveResult("X", True, 0.0, None, 0.0, "", [], [], {})

    import pytest

    with pytest.raises(ValueError, match="does not yet have a native hierarchical_v4"):
        api.improve_schedule(plant, scenario, base)
