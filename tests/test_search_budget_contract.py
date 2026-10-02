from __future__ import annotations

from pathlib import Path
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o
from banbury_aps import heuristic_solve, search_budget
from banbury_aps.hierarchical_search import (
    improve_pair_swaps_hierarchical,
    improve_schedule_hierarchical,
)


def _small_hierarchical_base():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    scenario.update(
        {
            "engine": "milp",
            "objective_mode": "hierarchical_v3",
            "solver_time_limit_sec": 30,
        }
    )
    base = o.solve_auto(plant, scenario)
    assert base.success
    assert base.schedule
    return plant, scenario, base


@pytest.mark.parametrize(
    ("improve", "kpi_name"),
    [
        (improve_schedule_hierarchical, "hierarchical_local_search"),
        (improve_pair_swaps_hierarchical, "hierarchical_pair_swap"),
    ],
)
def test_expired_deadline_preserves_incumbent_without_initial_evaluation(
    monkeypatch, improve, kpi_name
):
    plant, scenario, base = _small_hierarchical_base()
    scenario[search_budget._INTERNAL_DEADLINE_KEY] = time.perf_counter() - 1.0

    def forbidden_evaluation(*args, **kwargs):
        raise AssertionError("no evaluation may start after the deadline")

    monkeypatch.setattr(
        "banbury_aps.hierarchical_search._policy_eval", forbidden_evaluation
    )
    result = improve(plant, scenario, base)

    assert result.schedule == base.schedule
    audit = result.kpis[kpi_name]
    assert audit["attempted"] is False
    assert audit["evaluations"] == 0
    assert audit["search_budget"]["budget_exhausted"] is True


@pytest.mark.parametrize(
    ("improve", "kpi_name"),
    [
        (improve_schedule_hierarchical, "hierarchical_local_search"),
        (improve_pair_swaps_hierarchical, "hierarchical_pair_swap"),
    ],
)
def test_expiry_during_setup_still_blocks_initial_evaluation(
    monkeypatch, improve, kpi_name
):
    plant, scenario, base = _small_hierarchical_base()
    scenario[search_budget._INTERNAL_DEADLINE_KEY] = time.perf_counter() + 10.0
    checks = {"count": 0}

    def expires_after_entry(_deadline):
        checks["count"] += 1
        return checks["count"] >= 2

    def forbidden_evaluation(*args, **kwargs):
        raise AssertionError("initial evaluation must be re-checked after setup")

    monkeypatch.setattr(
        "banbury_aps.hierarchical_search.deadline_reached", expires_after_entry
    )
    monkeypatch.setattr(
        "banbury_aps.hierarchical_search._policy_eval", forbidden_evaluation
    )
    result = improve(plant, scenario, base)

    assert result.schedule == base.schedule
    assert result.kpis[kpi_name]["evaluations"] == 0


def test_budget_admits_exactly_one_atomic_neighborhood_evaluation(
    monkeypatch,
):
    plant, scenario, base = _small_hierarchical_base()
    scenario[search_budget._INTERNAL_DEADLINE_KEY] = time.perf_counter() + 10.0
    checks = {"count": 0}
    evaluations = {"count": 0}

    def admit_then_expire(_deadline):
        checks["count"] += 1
        # Entry check + pre-initial check + three loop checks admit one move.
        return checks["count"] >= 7

    def atomic_eval(*args, **kwargs):
        evaluations["count"] += 1
        return (
            base.schedule,
            0.0,
            {},
            {},
            (0.0,),
            {},
            {},
        )

    monkeypatch.setattr(
        "banbury_aps.hierarchical_search.deadline_reached",
        admit_then_expire,
    )
    monkeypatch.setattr(
        "banbury_aps.hierarchical_search._policy_eval", atomic_eval
    )
    result = improve_schedule_hierarchical(plant, scenario, base)

    # One initial incumbent audit plus exactly one admitted atomic candidate.
    assert evaluations["count"] == 2
    assert result.kpis["hierarchical_local_search"]["evaluations"] == 1


def test_no_deadline_keeps_constructive_runs_deterministic():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    scenario.pop("solver_time_limit_sec", None)
    scenario["heuristic_restarts"] = 2

    first = heuristic_solve(plant, scenario)
    second = heuristic_solve(plant, scenario)

    assert first.schedule == second.schedule
    assert first.kpis["search_budget"]["deadline_configured"] is False
    assert second.kpis["search_budget"]["deadline_configured"] is False


def test_search_budget_uses_monotonic_deadline_and_reports_atomic_overrun(
    monkeypatch,
):
    # started_perf is explicit, so resolving the deadline does not read clock.
    clock = iter([101.25, 101.25])
    monkeypatch.setattr(search_budget.time, "perf_counter", lambda: next(clock))

    deadline = search_budget.resolve_search_deadline(
        {"solver_time_limit_sec": 1.0}, started_perf=100.0
    )
    assert deadline == 101.0
    assert search_budget.deadline_reached(deadline) is True
    snapshot = search_budget.budget_snapshot(deadline, started_perf=100.0)
    assert snapshot["atomic_overrun_seconds"] == pytest.approx(0.25)
    assert snapshot["remaining_seconds"] == 0.0


@pytest.mark.parametrize("limit", [0, -1, float("inf"), "bad"])
def test_invalid_standalone_search_limit_is_rejected(limit):
    with pytest.raises(ValueError):
        search_budget.resolve_search_deadline({"solver_time_limit_sec": limit})
