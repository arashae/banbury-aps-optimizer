from types import SimpleNamespace

from banbury_aps.objective_policy_v4 import hierarchical_objective_v4


def _case(ready_after_age_sec):
    plant = {
        "rules": {
            "between_priority_sec": {"A": 120},
            "weighing_heavy_masters": [],
            "c_contamination_penalty_compounds": [],
        },
        "routes": {"P": ["F"]},
        "route_stage_coefficients": {},
    }
    job = SimpleNamespace(
        id="P__FINAL__1",
        compound="F",
        qty=10,
        product="P",
        stage_index=0,
        stage_count=1,
        compound_type="Final",
        age_after_sec=0,
        source="route",
    )
    jobs = {job.id: job}
    scenario = {
        "horizon_sec": 115200,
        "service_horizon_sec": 86400,
        "planning_horizon_sec": 115200,
        "recovery_checkpoints_sec": [93600, 100800, 108000],
        "demand_by_product": {"P": 10},
        "usable_inventory": {},
        "production_utility_policy": {
            "enabled": False,
            "surplus_to_target_value": 0.0,
            "surplus_beyond_target_value": 0.0,
        },
    }
    schedule = [
        {
            "job_id": job.id,
            "machine": "A",
            "start_sec": ready_after_age_sec - 100,
            "end_sec": ready_after_age_sec,
            "ready_after_age_sec": ready_after_age_sec,
            "tardiness_sec": max(0, ready_after_age_sec - 86400),
        }
    ]
    return hierarchical_objective_v4(
        schedule, [], jobs, plant, scenario
    )


def test_same_eod_shortage_but_earlier_recovery_is_ranked_better():
    early = _case(90000)
    late = _case(100000)

    assert early.key[0] == late.key[0] == 10.0
    assert early.key[1] == late.key[1] == 1.0
    assert early.key[2] < late.key[2]
    assert early.metrics["objective_mode"] == "hierarchical_v4"
    assert late.metrics["recovery_area_batch_seconds"] > 0
