from copy import deepcopy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import banbury_aps.lns as lns
from banbury_aps.core import Job, SolveResult


def _base_result():
    return SolveResult(
        status="HEURISTIC_FEASIBLE",
        success=True,
        objective=0.0,
        mip_gap=None,
        solve_seconds=0.0,
        message="base",
        schedule=[
            {
                "job_id": "J1",
                "product": "P",
                "machine": "A",
                "start_sec": 0.0,
                "end_sec": 10.0,
                "fixed": False,
            },
            {
                "job_id": "J2",
                "product": "P",
                "machine": "A",
                "start_sec": 70.0,
                "end_sec": 80.0,
                "fixed": False,
            },
        ],
        unscheduled=[],
        kpis={},
    )


def test_lns_generates_and_repairs_against_downtime_normalized_windows(monkeypatch):
    scenario = {
        "horizon_sec": 100,
        "shifts": {"A": [{"start_sec": 0, "end_sec": 100}]},
        "machine_downtime": {"A": [{"start_sec": 40, "end_sec": 60}]},
        "fixed_jobs": {},
        "lns_enabled": True,
        "lns_iterations": 1,
        "lns_destroy_fraction": 1.0,
        "heuristic_seed": 1405,
    }
    plant = {"machines": {"A": {}}, "rules": {}}
    base = _base_result()
    seen = {}

    jobs = [
        Job(
            id="J1",
            compound="X",
            qty=1,
            product="P",
            stage_index=0,
            stage_count=1,
            compound_type="Final",
        ),
        Job(
            id="J2",
            compound="Y",
            qty=1,
            product="P",
            stage_index=0,
            stage_count=1,
            compound_type="Final",
        ),
    ]

    def fake_generate_jobs(_plant, working):
        seen["generation_shifts"] = deepcopy(working["shifts"])
        return jobs, [], {}, []

    def fake_destroy(*_args, **_kwargs):
        return "test", ["J1", "J2"]

    def fake_heuristic(_plant, working, restarts=1):
        assert restarts == 1
        seen["repair_shifts"] = deepcopy(working["shifts"])
        return deepcopy(base)

    monkeypatch.setattr(lns, "generate_jobs", fake_generate_jobs)
    monkeypatch.setattr(lns, "_destroy_set", fake_destroy)
    monkeypatch.setattr(lns, "heuristic_solve", fake_heuristic)
    monkeypatch.setattr(lns, "_policy_key", lambda *_args, **_kwargs: (0.0,))

    result = lns.improve_large_neighborhood(plant, scenario, base)

    expected = {
        "A": [
            {"start_sec": 0, "end_sec": 40},
            {"start_sec": 60, "end_sec": 100},
        ]
    }
    assert seen["generation_shifts"] == expected
    assert seen["repair_shifts"] == expected
    assert result.kpis["large_neighborhood_search"]["scenario_semantics"] == (
        "normalized downtime/freeze/job universe"
    )
