from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer
from banbury_aps.core import SolveResult


def _result(seed: int) -> SolveResult:
    return SolveResult(
        status="HEURISTIC_FEASIBLE",
        success=True,
        objective=float(seed),
        mip_gap=None,
        solve_seconds=0.0,
        message="test",
        schedule=[],
        unscheduled=[],
        kpis={"seed": seed},
    )


def test_hierarchical_candidate_search_ranks_every_restart_directly(monkeypatch):
    seen = []

    def fake_heuristic(_plant, scenario, restarts=80):
        assert restarts == 1
        assert scenario["heuristic_restarts"] == 1
        seed = int(scenario["heuristic_seed"])
        seen.append(seed)
        return _result(seed)

    def fake_key(result, _plant, _scenario):
        # Make the final sampled seed the lexicographic winner. If restarts were
        # internally collapsed before this layer, the test would not see all six.
        return (0.0, -float(result.kpis["seed"]))

    monkeypatch.setattr(optimizer, "heuristic_solve", fake_heuristic)
    monkeypatch.setattr(optimizer, "_annotate_policy_objective", fake_key)

    scenario = {
        "heuristic_seed": 10,
        "hierarchical_candidate_runs": 2,
        "hierarchical_restarts_per_candidate": 3,
        "local_search_enabled": False,
        "pair_swap_enabled": False,
    }

    result = optimizer._hierarchical_hybrid({}, scenario)

    assert len(seen) == 6
    assert result.kpis["seed"] == seen[-1]
    meta = result.kpis["hierarchical_candidate_search"]
    assert meta["evaluated_candidates"] == 6
    assert meta["candidate_runs"] == 2
    assert meta["restarts_per_candidate"] == 3
