from banbury_aps.core import SolveResult
from banbury_aps.local_search_v4 import _evaluate_v4_sequences, improve_schedule_v4


def _plant():
    return {
        "machines": {"A": {}},
        "compounds": {
            "D1": {
                "type": "Master 1",
                "mix_sec": {"A": 100},
                "age_after_sec": 0,
            },
            "D2": {
                "type": "Master 1",
                "mix_sec": {"A": 100},
                "age_after_sec": 0,
            },
        },
        "routes": {},
        "route_stage_coefficients": {},
        "rules": {
            "between_priority_sec": {"A": 0},
            "setup_sec_by_transition": {
                "A": {
                    "D1": {"D2": 50},
                    "D2": {"D1": 0},
                }
            },
            "weighing_heavy_masters": [],
            "default_max_batches_per_priority": 10,
        },
    }


def _scenario():
    return {
        "horizon_sec": 500,
        "service_horizon_sec": 500,
        "planning_horizon_sec": 500,
        "objective_mode": "hierarchical_v4",
        "engine": "local",
        "allow_unmet": True,
        "solver_time_limit_sec": 5,
        "local_search_radius": 4,
        "local_search_passes": 3,
        "local_search_cross_machine": False,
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


def test_v4_sequence_evaluator_uses_explicit_transition_setup():
    plant = _plant()
    scenario = _scenario()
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
    rows, key, metrics, _, _ = evaluated
    by_id = {row["job_id"]: row for row in rows}
    assert by_id["DIRECT__D1__L1"]["start_sec"] == 0
    assert by_id["DIRECT__D1__L1"]["end_sec"] == 100
    assert by_id["DIRECT__D2__L1"]["start_sec"] == 150
    assert by_id["DIRECT__D2__L1"]["end_sec"] == 250
    assert metrics["sequence_setup_sec"] == 50
    assert key[-2] == 50
    assert key[-1] == 250


def test_v4_local_search_can_remove_avoidable_transition_setup():
    plant = _plant()
    scenario = _scenario()
    ids = {"DIRECT__D1__L1", "DIRECT__D2__L1"}
    initial = _evaluate_v4_sequences(
        plant,
        scenario,
        ids,
        {"A": ["DIRECT__D1__L1", "DIRECT__D2__L1"]},
        {"DIRECT__D1__L1": "A", "DIRECT__D2__L1": "A"},
        [],
    )
    assert initial is not None
    rows, _, metrics, _, _ = initial
    base = SolveResult(
        "HEURISTIC_V4_FEASIBLE",
        True,
        0.0,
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

    improved = improve_schedule_v4(plant, scenario, base)

    assert improved.success is True
    assert improved.status == "HEURISTIC_V4_LOCAL_IMPROVED"
    ordered = sorted(improved.schedule, key=lambda row: row["start_sec"])
    assert [row["compound"] for row in ordered] == ["D2", "D1"]
    assert improved.objective == 0.2
    assert improved.kpis["sequence_setup_sec"] == 0
    assert improved.kpis["makespan_sec"] == 200
    assert improved.kpis["policy_objective_v4"]["sequence_setup_sec"] == 0
    assert improved.kpis["policy_objective_v4"]["makespan_sec"] == 200
    assert improved.kpis["v4_local_search"]["accepted_moves"] >= 1
