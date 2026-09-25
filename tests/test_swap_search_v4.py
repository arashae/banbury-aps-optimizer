from banbury_aps.core import SolveResult
from banbury_aps.local_search_v4 import _evaluate_v4_sequences
from banbury_aps.swap_search_v4 import improve_pair_swaps_v4


def _case():
    plant = {
        "machines": {"A": {}},
        "compounds": {
            "D1": {"type": "Master 1", "mix_sec": {"A": 100}, "age_after_sec": 0},
            "D2": {"type": "Master 1", "mix_sec": {"A": 100}, "age_after_sec": 0},
        },
        "routes": {},
        "route_stage_coefficients": {},
        "rules": {
            "between_priority_sec": {"A": 0},
            "setup_sec_by_transition": {
                "A": {"D1": {"D2": 50}, "D2": {"D1": 0}}
            },
            "weighing_heavy_masters": [],
            "default_max_batches_per_priority": 10,
        },
    }
    scenario = {
        "horizon_sec": 500,
        "service_horizon_sec": 500,
        "planning_horizon_sec": 500,
        "objective_mode": "hierarchical_v4",
        "engine": "hybrid",
        "allow_unmet": True,
        "solver_time_limit_sec": 5,
        "pair_swap_passes": 2,
        "shifts": {"A": [{"start_sec": 0, "end_sec": 500}]},
        "machine_downtime": {},
        "demand_by_product": {},
        "usable_inventory": {},
        "direct_requirements": {"D1": 1, "D2": 1},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
        "production_utility_policy": {"enabled": False},
    }
    ids = {"DIRECT__D1__L1", "DIRECT__D2__L1"}
    evaluated = _evaluate_v4_sequences(
        plant,
        scenario,
        ids,
        {"A": ["DIRECT__D1__L1", "DIRECT__D2__L1"]},
        {"DIRECT__D1__L1": "A", "DIRECT__D2__L1": "A"},
        [],
    )
    assert evaluated is not None
    rows, _, metrics, _, _ = evaluated
    base = SolveResult(
        "HEURISTIC_V4_FEASIBLE",
        True,
        50.25,
        None,
        0.0,
        "base",
        rows,
        [],
        {
            "sequence_setup_sec": metrics["sequence_setup_sec"],
            "makespan_sec": metrics["makespan_sec"],
        },
    )
    return plant, scenario, base


def test_v4_pair_swap_removes_avoidable_setup():
    plant, scenario, base = _case()
    improved = improve_pair_swaps_v4(plant, scenario, base)

    assert improved.success is True
    assert improved.status == "HEURISTIC_V4_PAIR_SWAP_IMPROVED"
    ordered = sorted(improved.schedule, key=lambda row: row["start_sec"])
    assert [row["compound"] for row in ordered] == ["D2", "D1"]
    assert improved.objective == 0.2
    assert improved.kpis["sequence_setup_sec"] == 0
    assert improved.kpis["makespan_sec"] == 200
    assert improved.kpis["v4_pair_swap"]["accepted_moves"] >= 1
    assert improved.kpis["v4_pair_swap"]["cached_evaluation_context"] is True
