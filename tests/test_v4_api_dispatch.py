from banbury_aps.core import SolveResult


def _plant_and_scenario():
    plant = {
        "machines": {"A": {}},
        "compounds": {
            "F": {"type": "Final", "mix_sec": {"A": 100}, "age_after_sec": 0}
        },
        "routes": {"P": ["F"]},
        "route_stage_coefficients": {},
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
        "machine_downtime": {},
        "demand_by_product": {"P": 1},
        "usable_inventory": {},
        "direct_requirements": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
        "production_utility_policy": {"enabled": False},
    }
    return plant, scenario


def test_public_heuristic_dispatches_v4_to_native_constructor(monkeypatch):
    import banbury_aps.api as api

    plant, scenario = _plant_and_scenario()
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


def test_public_improve_schedule_dispatches_to_native_v4_local_search(monkeypatch):
    import banbury_aps.api as api

    plant, scenario = _plant_and_scenario()
    base = SolveResult("X", True, 0.0, None, 0.0, "", [], [], {})
    called = {}

    def fake_local(plant_arg, scenario_arg, base_arg):
        called["objective_mode"] = scenario_arg["objective_mode"]
        called["base"] = base_arg
        return SolveResult(
            "HEURISTIC_V4_LOCAL_IMPROVED",
            True,
            0.0,
            None,
            0.1,
            "improved",
            [],
            [],
            {},
        )

    monkeypatch.setattr(api, "_improve_schedule_v4", fake_local)
    result = api.improve_schedule(plant, scenario, base)

    assert called["objective_mode"] == "hierarchical_v4"
    assert called["base"] is base
    assert result.kpis["engine"] == "hierarchical_v4_local_search"
    assert "by_machine" in result.kpis


def test_public_pair_swap_dispatches_to_native_v4_search(monkeypatch):
    import banbury_aps.api as api

    plant, scenario = _plant_and_scenario()
    base = SolveResult("X", True, 0.0, None, 0.0, "", [], [], {})
    called = {}

    def fake_pair(plant_arg, scenario_arg, base_arg):
        called["objective_mode"] = scenario_arg["objective_mode"]
        called["base"] = base_arg
        return SolveResult(
            "HEURISTIC_V4_PAIR_SWAP_IMPROVED",
            True,
            0.0,
            None,
            0.1,
            "improved",
            [],
            [],
            {},
        )

    monkeypatch.setattr(api, "_improve_pair_swaps_v4", fake_pair)
    result = api.improve_pair_swaps(plant, scenario, base)

    assert called["objective_mode"] == "hierarchical_v4"
    assert called["base"] is base
    assert result.kpis["engine"] == "hierarchical_v4_pair_swap"
    assert "by_machine" in result.kpis


def test_public_v4_search_rejects_hard_due_until_exact_backend_exists():
    import pytest
    import banbury_aps.api as api

    plant, scenario = _plant_and_scenario()
    scenario["hard_due_dates"] = True
    base = SolveResult("X", True, 0.0, None, 0.0, "", [], [], {})

    with pytest.raises(ValueError, match="matching exact v4/checkpoint backend"):
        api.improve_schedule(plant, scenario, base)
    with pytest.raises(ValueError, match="matching exact v4/checkpoint backend"):
        api.improve_pair_swaps(plant, scenario, base)
