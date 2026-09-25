from banbury_aps import solve_v4_heuristic


def _plant():
    return {
        "machines": {"B": {"label": "Banbury B"}},
        "rules": {
            "between_priority_sec": {"B": 0},
            "default_inter_batch_gap_sec": 0,
            "default_max_batches_per_priority": 999999,
            "final_default_max_batches_per_priority": 60,
            "weighing_heavy_masters": [],
            "special_final_120min_compounds": [],
        },
        "compounds": {
            "F": {
                "type": "Final",
                "mix_sec": {"B": 100},
                "age_after_sec": 0,
            }
        },
        "routes": {"P": ["F"]},
        "route_stage_coefficients": {},
    }


def _scenario():
    return {
        "horizon_sec": 1000,
        "service_horizon_sec": 1000,
        "planning_horizon_sec": 2000,
        "recovery_checkpoints_sec": [1500, 2000],
        "objective_mode": "hierarchical_v4",
        "engine": "heuristic",
        "allow_unmet": True,
        "solver_time_limit_sec": 10,
        "hierarchical_v4_candidates": 2,
        "heuristic_seed": 7,
        "shifts": {"B": [{"start_sec": 0, "end_sec": 2000}]},
        "demand_by_product": {"P": 1},
        "usable_inventory": {},
        "release_by_compound_sec": {"F": 1200},
        "production_utility_policy": {"enabled": False},
    }


def test_v4_schedules_late_final_in_planning_horizon_without_calling_it_on_time():
    result = solve_v4_heuristic(_plant(), _scenario())

    assert result.success
    assert len(result.schedule) == 1
    row = result.schedule[0]
    assert row["start_sec"] == 1200.0
    assert row["end_sec"] == 1300.0
    assert row["ready_after_age_sec"] == 1300.0

    audit = result.kpis["policy_objective_v4"]
    assert audit["shortage_by_product"] == {"P": 1.0}
    assert audit["total_service_shortage_batches"] == 1.0
    assert audit["recovery_area_batch_seconds"] == 300.0
    assert audit["recovery_shortage_by_checkpoint"][1500] == {"P": 0.0}
    assert result.kpis["v4_runtime"]["exact_optimality_claimed"] is False
    assert result.kpis["validation"]["release_eligible"] is True


def test_v4_due_defaults_to_service_horizon_even_with_longer_planning_horizon():
    scenario = _scenario()
    scenario["release_by_compound_sec"] = {"F": 0}
    result = solve_v4_heuristic(_plant(), scenario)

    assert result.success
    assert result.schedule[0]["due_sec"] == 1000
    assert result.kpis["service_horizon_sec"] == 1000
    assert result.kpis["planning_horizon_sec"] == 2000
