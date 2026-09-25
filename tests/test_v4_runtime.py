from types import SimpleNamespace

import pytest

from banbury_aps.core import SolveResult
from banbury_aps.v4_runtime import (
    prepare_v4_runtime_scenario,
    solve_v4_heuristic,
)


def _plant():
    return {
        "rules": {
            "weighing_heavy_masters": ["M1H"],
        },
        "compounds": {
            "M1H": {"type": "Master 1"},
            "M2H": {"type": "Master 2"},
            "M1L": {"type": "Master 1"},
        },
    }


def test_v4_runtime_separates_service_and_planning_horizons():
    scenario = {
        "horizon_sec": 86400,
        "service_horizon_sec": 86400,
        "planning_horizon_sec": 115200,
        "objective_mode": "hierarchical_v4",
    }
    out = prepare_v4_runtime_scenario(_plant(), scenario)

    assert out["service_horizon_sec"] == 86400
    assert out["planning_horizon_sec"] == 115200
    assert out["horizon_sec"] == 115200
    assert out["default_due_sec"] == 86400
    assert out["direct_due_sec"] == 86400


def test_weighing_pending_delays_only_heavy_master1():
    scenario = {
        "horizon_sec": 86400,
        "service_horizon_sec": 86400,
        "planning_horizon_sec": 115200,
        "objective_mode": "hierarchical_v4",
        "replan_time_sec": 1000,
        "weighing_pending_compounds": ["M1H", "M2H", "M1L"],
        "release_by_compound_sec": {"M1H": 500, "M2H": 700, "M1L": 900},
    }
    out = prepare_v4_runtime_scenario(_plant(), scenario)

    assert out["release_by_compound_sec"]["M1H"] == 8200
    assert out["release_by_compound_sec"]["M2H"] == 700
    assert out["release_by_compound_sec"]["M1L"] == 900


def test_explicit_remaining_weighing_time_overrides_default_lead():
    scenario = {
        "horizon_sec": 86400,
        "service_horizon_sec": 86400,
        "planning_horizon_sec": 115200,
        "objective_mode": "hierarchical_v4",
        "replan_time_sec": 1000,
        "weighing_remaining_sec_by_compound": {"M1H": 1800},
    }
    out = prepare_v4_runtime_scenario(_plant(), scenario)
    assert out["release_by_compound_sec"]["M1H"] == 2800


def test_v4_runtime_rejects_exact_milp_claim_until_matching_formulation_exists():
    scenario = {
        "horizon_sec": 86400,
        "service_horizon_sec": 86400,
        "planning_horizon_sec": 115200,
        "objective_mode": "hierarchical_v4",
        "engine": "milp",
    }
    with pytest.raises(ValueError, match="not yet supported"):
        solve_v4_heuristic(_plant(), scenario)


@pytest.mark.parametrize("engine", ["hybrid", "matheuristic", "local"])
def test_v4_runtime_rejects_unimplemented_native_improvement_engines(engine):
    scenario = {
        "horizon_sec": 86400,
        "service_horizon_sec": 86400,
        "planning_horizon_sec": 115200,
        "objective_mode": "hierarchical_v4",
        "engine": engine,
    }
    with pytest.raises(ValueError, match="not yet a native hierarchical_v4"):
        solve_v4_heuristic(_plant(), scenario)


def test_v4_portfolio_selects_candidate_by_v4_key(monkeypatch):
    import banbury_aps.v4_runtime as runtime

    plant = {
        "rules": {"weighing_heavy_masters": []},
        "compounds": {},
    }
    scenario = {
        "horizon_sec": 100,
        "service_horizon_sec": 100,
        "planning_horizon_sec": 200,
        "objective_mode": "hierarchical_v4",
        "engine": "heuristic",
        "heuristic_seed": 10,
        "hierarchical_v4_candidates": 3,
        "solver_time_limit_sec": 30,
    }

    fake_job = SimpleNamespace(id="J")
    monkeypatch.setattr(runtime, "generate_jobs", lambda p, s: ([fake_job], [], {}, []))

    scores = iter([30.0, 10.0, 20.0])

    def fake_heuristic(plant, candidate_scenario, restarts=1):
        score = next(scores)
        return SolveResult(
            "HEURISTIC_FEASIBLE",
            True,
            score,
            None,
            0.01,
            "ok",
            [{"job_id": "J"}],
            [],
            {"raw_score": score},
        )

    monkeypatch.setattr(runtime, "heuristic_solve", fake_heuristic)
    monkeypatch.setattr(
        runtime,
        "_audit_candidate",
        lambda result, plant, scenario, jobs: (0.0, float(result.objective)),
    )
    monkeypatch.setattr(
        runtime,
        "validate_result",
        lambda result, plant, scenario: {"valid": True, "error_count": 0},
    )

    result = solve_v4_heuristic(plant, scenario)

    assert result.objective == 10.0
    assert result.kpis["engine"] == "hierarchical_v4_heuristic_portfolio"
    runtime_kpis = result.kpis["v4_runtime"]
    assert runtime_kpis["selected_engine"] == "hierarchical_v4_heuristic_portfolio"
    assert runtime_kpis["evaluated_candidates"] == 3
    assert runtime_kpis["exact_optimality_claimed"] is False
    assert runtime_kpis["native_local_search_available"] is False
    assert runtime_kpis["budget_overrun_sec"] >= 0.0
    assert runtime_kpis["budget_semantics"].startswith("phase-admission budget")
    assert len(runtime_kpis["candidates"]) == 3
    assert all("wall_seconds" in row for row in runtime_kpis["candidates"])
