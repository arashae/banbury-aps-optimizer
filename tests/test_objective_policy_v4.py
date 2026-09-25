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
    return hierarchical_objective_v4(schedule, [], jobs, plant, scenario)


def test_same_eod_shortage_but_earlier_recovery_is_ranked_better():
    # Both completions happen before the first reporting checkpoint (93600), so a
    # checkpoint-only metric would see both as fully recovered there. The exact
    # batch-second recovery area must still distinguish their actual lateness.
    early = _case(88000)
    late = _case(92000)

    assert early.key[0] == late.key[0] == 10.0
    assert early.key[1] == late.key[1] == 1.0
    assert early.key[2] == 10.0 * (88000 - 86400)
    assert late.key[2] == 10.0 * (92000 - 86400)
    assert early.key[2] < late.key[2]
    assert early.metrics["objective_mode"] == "hierarchical_v4"


def test_unrecovered_shortage_is_carried_to_planning_horizon():
    audit = _case(120000)  # beyond the 115200 planning horizon
    assert audit.key[0] == 10.0
    assert audit.key[2] == 10.0 * (115200 - 86400)


def test_continuous_recovery_is_bracketed_by_checkpoint_endpoint_bounds():
    audit = _case(92000)
    exact = audit.metrics["recovery_area_batch_seconds"]
    right = audit.metrics["recovery_checkpoint_right_endpoint_batch_seconds"]
    left = audit.metrics["recovery_checkpoint_left_endpoint_batch_seconds"]

    assert right <= exact <= left
    assert right == 0.0
    assert left == 10.0 * (93600 - 86400)
    assert audit.metrics["recovery_checkpoint_envelope_width_batch_seconds"] == left - right
    # Planning horizon is auto-added to checkpoint audit even if omitted by input.
    assert 115200 in audit.metrics["recovery_shortage_by_checkpoint"]
