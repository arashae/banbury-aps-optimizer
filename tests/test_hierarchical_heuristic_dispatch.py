from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


def _result(sample: int) -> o.SolveResult:
    return o.SolveResult(
        status="HEURISTIC_FEASIBLE",
        success=True,
        objective=float(sample),
        mip_gap=None,
        solve_seconds=0.001,
        message="fake constructive candidate",
        schedule=[],
        unscheduled=[],
        kpis={"sample": sample},
    )


def test_constructive_hierarchical_portfolio_ranks_each_restart_by_policy(monkeypatch):
    calls = []

    def fake_heuristic(_plant, scenario, restarts=80):
        assert restarts == 1
        sample = len(calls)
        calls.append((scenario["heuristic_seed"], scenario["heuristic_restarts"]))
        return _result(sample)

    # Candidate 1 is lexicographically best even though the low-level scalar
    # objective would prefer candidate 0. The wrapper must therefore select 1.
    keys = {
        0: (0.0, 0.0, 3.0),
        1: (0.0, 0.0, 1.0),
        2: (0.0, 0.0, 2.0),
    }

    def fake_annotate(result, _plant, _scenario):
        key = keys[result.kpis["sample"]]
        result.kpis["policy_objective"] = {
            "available": True,
            "lexicographic_key": list(key),
        }
        return key

    monkeypatch.setattr(o, "heuristic_solve", fake_heuristic)
    monkeypatch.setattr(o, "_annotate_policy_objective", fake_annotate)

    scenario = {
        "heuristic_seed": 1405,
        "heuristic_restarts": 3,
        "solver_time_limit_sec": 60,
        # These must be ignored/disabled for an explicit constructive-only request.
        "local_search_enabled": True,
        "pair_swap_enabled": True,
        "lns_enabled": True,
    }

    result = o._hierarchical_constructive_portfolio({}, scenario)

    assert result.kpis["sample"] == 1
    assert len(calls) == 3
    assert [seed for seed, _ in calls] == [1405, 106134, 210863]
    assert all(internal_restarts == 1 for _, internal_restarts in calls)
    search = result.kpis["hierarchical_candidate_search"]
    assert search["mode"] == "constructive_only"
    assert search["requested_engine"] == "heuristic"
    assert search["requested_heuristic_restarts"] == 3
    assert all(not phase["admitted"] for phase in search["phases"])
