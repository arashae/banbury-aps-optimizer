import pytest

from banbury_aps import solve


def _plant():
    return {
        "machines": {"A": {}},
        "compounds": {
            "F": {"type": "Final", "mix_sec": {"A": 10}, "age_after_sec": 0},
            "ZFLAP": {"type": "Cleaner", "mix_sec": {"A": 10}, "age_after_sec": 0},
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


def _scenario():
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
        "demand_by_product": {"P": 2},
        "usable_inventory": {},
        "due_by_product_sec": {},
        "direct_requirements": {},
        "line_rework_requested": {},
        "fixed_jobs": {},
        "production_utility_policy": {"enabled": False},
        "freeze_until_sec": 60,
        "baseline_schedule": {
            "P__S1__F__L1": {
                "machine": "A",
                "start_sec": 30,
                "qty_batches": 2,
            }
        },
    }


def test_freeze_preprocessing_materializes_legacy_baseline_as_hard_v6_fixed_slot():
    result = solve(_plant(), _scenario())

    assert result.success
    row = next(item for item in result.schedule if item["job_id"] == "V6__P::S1::F__K1")
    assert row["fixed"] is True
    assert row["machine"] == "A"
    assert row["start_sec"] == pytest.approx(30.0)
    assert row["qty_batches"] == 2
    assert result.kpis["fixed_priority_slots"] == 1
    assert result.kpis["baseline_machine_changes"] == pytest.approx(0.0)
    assert result.kpis["baseline_start_deviation_sec"] == pytest.approx(0.0)


def test_second_priority_baseline_slot_is_preserved_through_public_solve():
    scenario = _scenario()
    scenario["horizon_sec"] = 100
    scenario["demand_by_product"] = {"P": 3}
    scenario["baseline_schedule"] = {
        "V6__P::S1::F__K2": {
            "machine": "A", "start_sec": 50, "qty_batches": 1,
        }
    }

    result = solve(_plant(), scenario)

    assert result.success
    row = next(item for item in result.schedule if item["job_id"] == "V6__P::S1::F__K2")
    assert row["fixed"] is True
    assert row["machine"] == "A"
    assert row["start_sec"] == pytest.approx(50.0)
    assert row["qty_batches"] == 1
    assert result.kpis["fixed_priority_slots"] == 1
