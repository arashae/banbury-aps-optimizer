import pytest

from banbury_aps import solve


def _base_plant(two_stage=False):
    compounds = {
        "F": {"type": "Final", "mix_sec": {"A": 10}, "age_after_sec": 0},
        "ZFLAP": {"type": "Cleaner", "mix_sec": {"A": 10}, "age_after_sec": 0},
    }
    routes = {"P": ["F"]}
    eligibility_overrides = {"F": ["A"]}
    if two_stage:
        compounds["M"] = {
            "type": "Master 1",
            "mix_sec": {"A": 10},
            "age_after_sec": 100,
        }
        routes = {"P": ["M", "F"]}
        eligibility_overrides["M"] = ["A"]
    return {
        "machines": {"A": {}},
        "compounds": compounds,
        "routes": routes,
        "rules": {
            "between_priority_sec": {"A": 0},
            "default_inter_batch_gap_sec": 0,
            "default_max_batches_per_priority": 20,
            "final_default_max_batches_per_priority": 20,
            "weighing_heavy_masters": [],
            "avoid_consecutive_on_A": [],
            "eligibility_overrides": eligibility_overrides,
        },
    }


def _scenario(*, service=100, planning=200, demand=3, checkpoints=None):
    return {
        "horizon_sec": service,
        "service_horizon_sec": service,
        "planning_horizon_sec": planning,
        "recovery_checkpoints_sec": checkpoints or [planning],
        "default_due_sec": service,
        "objective_mode": "hierarchical_v4",
        "engine": "exact_v6",
        "allow_unmet": True,
        "solver_time_limit_sec": 20,
        "shifts": {"A": [{"start_sec": 0, "end_sec": planning}]},
        "demand_by_product": {"P": demand},
        "usable_inventory": {},
        "due_by_product_sec": {},
        "direct_requirements": {},
        "line_rework_requested": {},
        "fixed_jobs": {},
        "production_utility_policy": {"enabled": False},
    }


def test_public_solve_routes_explicit_exact_v6_and_optimizes_joint_quantity():
    result = solve(_base_plant(), _scenario())

    assert result.success
    assert result.status == "OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6"
    assert result.kpis["engine"] == "highs_checkpoint_joint_q_v6"
    assert result.kpis["checkpoint_exact"] is True
    assert result.kpis["continuous_recovery_exact"] is False
    assert result.kpis["eod_shortage_by_product"]["P"] == pytest.approx(0.0)
    assert sum(row["qty_batches"] for row in result.schedule if row["compound"] == "F") == 3
    final_row = next(row for row in result.schedule if row["compound"] == "F")
    assert final_row["start_sec"] == pytest.approx(0.0)
    assert final_row["end_sec"] == pytest.approx(30.0)
    assert final_row["tardiness_sec"] == pytest.approx(0.0)

    stage_names = [row["name"] for row in result.kpis["lexicographic_stages"]]
    assert stage_names == [
        "total_service_shortage_batches",
        "max_shortage_ratio",
        "checkpoint_recovery_right_endpoint_batch_seconds",
        "negative_production_utility",
        "total_tardiness_sec",
        "extension_cost",
        "emergency_batches",
        "c_contamination_batches",
        "weighing_relief_violations",
        "heavy_adjacencies",
        "baseline_machine_changes",
        "baseline_start_deviation_sec",
        "sequence_setup_sec",
        "makespan_sec",
    ]
    assert result.kpis["total_tardiness_sec"] == pytest.approx(0.0)


def test_exact_v6_records_eod_shortage_then_recovers_after_master_aging():
    result = solve(
        _base_plant(two_stage=True),
        _scenario(service=50, planning=200, demand=1, checkpoints=[150, 200]),
    )

    assert result.success
    shortages = result.kpis["service_shortage_by_checkpoint"]
    assert shortages[50]["P"] == pytest.approx(1.0)
    assert shortages[150]["P"] == pytest.approx(0.0)
    assert shortages[200]["P"] == pytest.approx(0.0)

    master = next(row for row in result.schedule if row["compound"] == "M")
    final = next(row for row in result.schedule if row["compound"] == "F")
    assert final["start_sec"] >= master["end_sec"] + 100 - 1e-7
    assert final["ready_after_age_sec"] <= 150 + 1e-7
    # Earliest feasible path is M 0-10, 100s aging, F 110-120: 70s late vs H_service=50.
    assert final["tardiness_sec"] == pytest.approx(70.0)
    assert result.kpis["total_tardiness_sec"] == pytest.approx(70.0)


def test_exact_v6_rejects_unimplemented_direct_service_instead_of_silently_ignoring_it():
    scenario = _scenario()
    scenario["direct_requirements"] = {"F": 1}
    with pytest.raises(ValueError, match="direct_requirements"):
        solve(_base_plant(), scenario)


def test_v4_without_exact_v6_opt_in_still_preserves_old_exact_boundary():
    scenario = _scenario()
    scenario.pop("engine")
    with pytest.raises(ValueError, match="intentionally not routed"):
        solve(_base_plant(), scenario)
