import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_checkpoint_milp import add_joint_checkpoint_service_model
from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.joint_surplus_milp import add_joint_surplus_utility_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteOperation


def _solve(builder, objective=None):
    _, integrality, bounds, constraints = builder.build()
    c = np.zeros(len(builder.names), dtype=float)
    if objective:
        for variable, coefficient in objective.items():
            c[variable] = coefficient
    return milp(
        c=c,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )


def _build(*, age=0, demand=2, quantity=3, service=10, planning=20):
    operation = RouteOperation(
        id="P::S1::F",
        product="P",
        stage_index=0,
        stage_count=1,
        stage_name="Final",
        compound="F",
        batches_per_final_equivalent=1.0,
    )
    builder = Builder()
    joint = add_joint_quantity_model(
        builder=builder,
        operations={operation.id: operation},
        machines=["A"],
        slots_by_operation={operation.id: 1},
        eligible_machines_by_operation={operation.id: ["A"]},
        lot_bounds={(operation.id, "A"): (1, 5)},
        processing_sec_per_batch={(operation.id, "A"): 1},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine={"A": [{"start_sec": 0, "end_sec": planning}]},
        release_sec_by_operation={},
        horizon_sec=planning,
    )
    builder.eq({joint.q_total_var[operation.id, 0]: 1.0}, float(quantity))
    checkpoint = add_joint_checkpoint_service_model(
        builder=builder,
        joint=joint,
        operations={operation.id: operation},
        demand_by_product={"P": demand},
        initial_final_inventory_equiv_by_product={"P": 0},
        quantity_ub_by_slot={(operation.id, 0): 5},
        age_after_sec_by_operation={operation.id: age},
        service_horizon_sec=service,
        planning_horizon_sec=planning,
        recovery_checkpoints_sec=[planning] if planning > service else [],
    )
    surplus = add_joint_surplus_utility_model(
        builder=builder,
        joint=joint,
        checkpoint=checkpoint,
        operations={operation.id: operation},
        service_demand_by_product={"P": demand},
        initial_final_inventory_equiv_by_product={"P": 0},
        quantity_ub_by_slot={(operation.id, 0): 5},
        production_utility_policy={
            "enabled": True,
            "target_surplus_by_product": {"P": 1},
            "surplus_to_target_value": 0.25,
            "surplus_beyond_target_value": 0.05,
        },
    )
    return builder, operation, joint, checkpoint, surplus


def test_planning_surplus_uses_same_endogenous_final_quantity():
    builder, operation, joint, checkpoint, surplus = _build()
    result = _solve(builder, surplus.negative_utility_expr)
    assert result.x is not None

    planning_index = len(checkpoint.checkpoints_sec) - 1
    assert result.x[checkpoint.shortage["P", planning_index]] == pytest.approx(0.0)
    assert result.x[surplus.surplus_var["P"]] == pytest.approx(1.0)
    assert result.x[surplus.first_band_var["P"]] == pytest.approx(1.0)
    assert result.x[surplus.beyond_band_var["P"]] == pytest.approx(0.0)
    utility = -sum(
        coefficient * result.x[variable]
        for variable, coefficient in surplus.negative_utility_expr.items()
    )
    assert utility == pytest.approx(0.25)


def test_final_completed_but_not_aged_by_planning_gets_no_surplus_credit():
    builder, operation, joint, checkpoint, surplus = _build(
        age=20,
        demand=2,
        quantity=3,
        service=5,
        planning=20,
    )
    result = _solve(builder, surplus.negative_utility_expr)
    assert result.x is not None

    # Physical end is 3s, but usable time is 23s > H_plan=20.
    assert result.x[joint.end_var[operation.id, 0]] == pytest.approx(3.0)
    planning_index = len(checkpoint.checkpoints_sec) - 1
    assert result.x[checkpoint.shortage["P", planning_index]] == pytest.approx(2.0)
    assert result.x[surplus.surplus_var["P"]] == pytest.approx(0.0)
    utility = -sum(
        coefficient * result.x[variable]
        for variable, coefficient in surplus.negative_utility_expr.items()
    )
    assert utility == pytest.approx(0.0)
