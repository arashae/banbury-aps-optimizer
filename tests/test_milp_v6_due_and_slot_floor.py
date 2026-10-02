import pytest

from banbury_aps import solve


def _plant():
    return {
        "machines": {"A": {}},
        "compounds": {
            "F": {
                "type": "Final",
                "mix_sec": {"A": 10},
                "age_after_sec": 0,
            },
            "ZFLAP": {
                "type": "Cleaner",
                "mix_sec": {"A": 10},
                "age_after_sec": 0,
            },
        },
        "routes": {"P": ["F"]},
        "rules": {
            "between_priority_sec": {"A": 0},
            "default_inter_batch_gap_sec": 0,
            "default_max_batches_per_priority": 20,
            "final_default_max_batches_per_priority": 20,
            "weighing_heavy_masters": [],
            "avoid_consecutive_on_A": [],
            "eligibility_overrides": {"F": ["A"]},
        },
    }


def _scenario(demand=1):
    return {
        "horizon_sec": 200,
        "service_horizon_sec": 100,
        "planning_horizon_sec": 200,
        "recovery_checkpoints_sec": [200],
        "default_due_sec": 100,
        "objective_mode": "hierarchical_v4",
        "engine": "exact_v6",
        "allow_unmet": True,
        "solver_time_limit_sec": 20,
        "shifts": {"A": [{"start_sec": 0, "end_sec": 200}]},
        "demand_by_product": {"P": demand},
        "usable_inventory": {},
        "due_by_product_sec": {},
        "direct_requirements": {},
        "line_rework_requested": {},
        "fixed_jobs": {},
        "production_utility_policy": {"enabled": False},
    }


def test_product_specific_due_changes_tardiness_but_not_service_deadline():
    scenario = _scenario(demand=1)
    scenario["due_by_product_sec"] = {"P": 5}

    result = solve(_plant(), scenario)

    assert result.success
    assert result.kpis["service_horizon_sec"] == 100
    assert result.kpis["due_by_product_sec"] == {"P": 5.0}
    assert result.kpis["eod_shortage_by_product"]["P"] == pytest.approx(0.0)

    final = next(row for row in result.schedule if row["compound"] == "F")
    assert final["due_sec"] == pytest.approx(5.0)
    assert final["end_sec"] == pytest.approx(10.0)
    assert final["tardiness_sec"] == pytest.approx(5.0)
    assert result.kpis["total_tardiness_sec"] == pytest.approx(5.0)


def test_legacy_fixed_l2_enlarges_joint_q_slot_universe_before_build():
    scenario = _scenario(demand=4)
    scenario["fixed_jobs"] = {
        "P__S1__F__L2": {
            "machine": "A",
            "start_sec": 50,
            "qty_batches": 1,
        }
    }

    result = solve(_plant(), scenario)

    assert result.success
    assert result.kpis["model_size"]["priority_slots"] >= 2
    assert result.kpis["fixed_priority_slots"] == 1

    fixed = next(row for row in result.schedule if row["job_id"] == "V6__P::S1::F__K2")
    assert fixed["fixed"] is True
    assert fixed["start_sec"] == pytest.approx(50.0)
    assert fixed["qty_batches"] == 1
    assert result.kpis["eod_shortage_by_product"]["P"] == pytest.approx(0.0)


def test_replanning_slot_reference_outside_modeled_product_fails_explicitly():
    scenario = _scenario(demand=1)
    scenario["baseline_schedule"] = {
        "OTHER__S1__F__L2": {"machine": "A", "start_sec": 20}
    }

    with pytest.raises(ValueError, match="outside the modeled exact_v6 production target"):
        solve(_plant(), scenario)
