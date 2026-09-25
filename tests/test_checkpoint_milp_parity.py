from types import SimpleNamespace

import numpy as np
from scipy.optimize import milp

from banbury_aps.checkpoint_milp import add_checkpoint_service_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.objective_policy_v4 import hierarchical_objective_v4


def _milp_shortages(ready_sec: int):
    builder = Builder()
    present = builder.var("present", 1, 1, integer=True)
    end = builder.var("end", ready_sec, ready_sec)
    job = SimpleNamespace(
        id="P__FINAL__1",
        compound="F",
        qty=1,
        product="P",
        stage_index=0,
        stage_count=1,
        compound_type="Final",
        age_after_sec=0,
        source="route",
    )
    plant = {"routes": {"P": ["F"]}, "route_stage_coefficients": {}}
    scenario = {"demand_by_product": {"P": 1}, "usable_inventory": {}}
    artifacts = add_checkpoint_service_model(
        builder=builder,
        jobs=[job],
        jobs_by_id={job.id: job},
        present={0: present},
        missing=None,
        end={0: end},
        end_ub={0: 90000.0},
        plant=plant,
        scenario=scenario,
        service_horizon_sec=86400,
        planning_horizon_sec=90000,
        recovery_checkpoints_sec=[88200],
    )
    _, integrality, bounds, constraints = builder.build()
    objective = np.zeros(len(builder.names), dtype=float)
    # Minimize all checkpoint shortages so each value is the physical shortage.
    for variable in artifacts.shortage.values():
        objective[variable] = 1.0
    result = milp(
        c=objective,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )
    assert result.x is not None
    return (
        {
            checkpoint: float(result.x[artifacts.shortage["P", index]])
            for index, checkpoint in enumerate(artifacts.checkpoints_sec)
        },
        job,
        plant,
    )


def _audit_shortages(ready_sec: int, job, plant):
    scenario = {
        "horizon_sec": 90000,
        "service_horizon_sec": 86400,
        "planning_horizon_sec": 90000,
        "recovery_checkpoints_sec": [88200],
        "demand_by_product": {"P": 1},
        "usable_inventory": {},
        "production_utility_policy": {
            "enabled": False,
            "surplus_to_target_value": 0.0,
            "surplus_beyond_target_value": 0.0,
        },
    }
    audit = hierarchical_objective_v4(
        [
            {
                "job_id": job.id,
                "machine": "A",
                "start_sec": max(0, ready_sec - 1),
                "end_sec": ready_sec,
                "ready_after_age_sec": ready_sec,
                "tardiness_sec": max(0, ready_sec - 86400),
            }
        ],
        [],
        {job.id: job},
        {
            **plant,
            "rules": {
                "between_priority_sec": {"A": 0},
                "weighing_heavy_masters": [],
                "c_contamination_penalty_compounds": [],
            },
        },
        scenario,
    )
    return {
        86400: float(audit.metrics["demand_shortage_batches"]),
        **{
            int(checkpoint): float(shortages["P"])
            for checkpoint, shortages in audit.metrics[
                "recovery_shortage_by_checkpoint"
            ].items()
        },
    }


def test_checkpoint_milp_matches_independent_v4_audit_at_boundary_and_recovery():
    for ready_sec in (86400, 86401, 87000, 89999):
        milp_shortage, job, plant = _milp_shortages(ready_sec)
        audit_shortage = _audit_shortages(ready_sec, job, plant)
        assert set(milp_shortage) == {86400, 88200, 90000}
        for checkpoint, shortage in milp_shortage.items():
            assert abs(shortage - audit_shortage[checkpoint]) <= 1e-9
