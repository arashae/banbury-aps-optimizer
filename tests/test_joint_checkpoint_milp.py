import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_checkpoint_milp import add_joint_checkpoint_service_model
from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteOperation


def _solve(builder, objective):
    _, integrality, bounds, constraints = builder.build()
    c = np.zeros(len(builder.names), dtype=float)
    for variable, coefficient in objective.items():
        c[variable] = coefficient
    return milp(
        c=c,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )


def _build_final(*, gamma=1.0, age=0.0, horizon=200, slots=1):
    operation = RouteOperation(
        id="P::S1::FINAL",
        product="P",
        stage_index=0,
        stage_count=1,
        stage_name="Final",
        compound="FINAL",
        batches_per_final_equivalent=gamma,
    )
    builder = Builder()
    joint = add_joint_quantity_model(
        builder=builder,
        operations={operation.id: operation},
        machines=["A"],
        slots_by_operation={operation.id: slots},
        eligible_machines_by_operation={operation.id: ["A"]},
        lot_bounds={(operation.id, "A"): (1, 5)},
        processing_sec_per_batch={(operation.id, "A"): 10},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine={
            "A": [{"start_sec": 0, "end_sec": horizon}]
        },
        release_sec_by_operation={},
        horizon_sec=horizon,
    )
    service = add_joint_checkpoint_service_model(
        builder=builder,
        joint=joint,
        operations={operation.id: operation},
        demand_by_product={"P": 3},
        initial_final_inventory_equiv_by_product={},
        quantity_ub_by_slot={(operation.id, slot): 5 for slot in range(slots)},
        age_after_sec_by_operation={operation.id: age},
        service_horizon_sec=120,
        planning_horizon_sec=horizon,
        recovery_checkpoints_sec=[150] if horizon >= 150 else [],
    )
    return builder, operation, joint, service


def test_joint_quantity_can_satisfy_eod_service_without_prebuilt_fixed_job_qty():
    builder, operation, joint, service = _build_final()
    quantity = joint.q_total_var[operation.id, 0]
    objective = dict(service.eod_shortage_expr)
    objective[quantity] = 1e-6

    result = _solve(builder, objective)

    assert result.x is not None
    assert result.x[service.shortage["P", 0]] == pytest.approx(0.0)
    assert result.x[quantity] == pytest.approx(3.0)
    assert result.x[service.usable_quantity_by[operation.id, 0, 0]] == pytest.approx(3.0)


def test_post_eod_final_is_not_on_time_but_recovers_at_later_checkpoint():
    builder, operation, joint, service = _build_final()
    quantity = joint.q_total_var[operation.id, 0]
    start = joint.start_var[operation.id, 0]
    builder.eq({quantity: 1.0}, 3.0)
    builder.eq({start: 1.0}, 100.0)  # end = 130

    objective = dict(service.eod_shortage_expr)
    for variable, coefficient in service.recovery_right_expr.items():
        objective[variable] = objective.get(variable, 0.0) + coefficient * 1e-3
    result = _solve(builder, objective)

    assert result.x is not None
    assert result.x[service.shortage["P", 0]] == pytest.approx(3.0)
    assert result.x[service.shortage["P", 1]] == pytest.approx(0.0)
    assert result.x[service.completion_by[operation.id, 0, 0]] < 0.5
    assert result.x[service.completion_by[operation.id, 0, 1]] > 0.5


def test_aging_crossing_service_horizon_delays_customer_credit():
    builder, operation, joint, service = _build_final(age=30.0)
    quantity = joint.q_total_var[operation.id, 0]
    start = joint.start_var[operation.id, 0]
    builder.eq({quantity: 1.0}, 2.0)
    builder.eq({start: 1.0}, 90.0)  # end=110, usable=140

    objective = dict(service.eod_shortage_expr)
    for variable, coefficient in service.recovery_right_expr.items():
        objective[variable] = objective.get(variable, 0.0) + coefficient * 1e-3
    result = _solve(builder, objective)

    assert result.x is not None
    assert result.x[service.usable_quantity_by[operation.id, 0, 0]] == pytest.approx(0.0)
    assert result.x[service.usable_quantity_by[operation.id, 0, 1]] == pytest.approx(2.0)
    assert result.x[service.shortage["P", 0]] == pytest.approx(3.0)
    assert result.x[service.shortage["P", 1]] == pytest.approx(1.0)


def test_final_stage_conversion_coefficient_is_respected_in_service_equivalents():
    builder, operation, joint, service = _build_final(gamma=2.0)
    quantity = joint.q_total_var[operation.id, 0]
    builder.eq({quantity: 1.0}, 5.0)

    result = _solve(builder, dict(service.eod_shortage_expr))

    assert result.x is not None
    # Five physical Final batches at gamma=2 equal 2.5 final-equivalent batches.
    assert result.x[service.shortage["P", 0]] == pytest.approx(0.5)


def test_zero_quantity_slot_cannot_receive_checkpoint_service_credit():
    builder, operation, joint, service = _build_final()
    quantity = joint.q_total_var[operation.id, 0]
    builder.eq({quantity: 1.0}, 0.0)

    result = _solve(builder, dict(service.eod_shortage_expr))

    assert result.x is not None
    assert result.x[joint.y_var[operation.id, 0]] < 0.5
    assert result.x[service.completion_by[operation.id, 0, 0]] < 0.5
    assert result.x[service.usable_quantity_by[operation.id, 0, 0]] == pytest.approx(0.0)
    assert result.x[service.shortage["P", 0]] == pytest.approx(3.0)


def test_positive_demand_without_final_route_operation_fails_fast():
    operation = RouteOperation(
        id="P::S1::M1",
        product="P",
        stage_index=0,
        stage_count=1,  # Last route position still does not make Master1 a Final.
        stage_name="Master1",
        compound="M1",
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
        processing_sec_per_batch={(operation.id, "A"): 10},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine={"A": [{"start_sec": 0, "end_sec": 200}]},
        release_sec_by_operation={},
        horizon_sec=200,
    )

    with pytest.raises(ValueError, match="no Final route operation"):
        add_joint_checkpoint_service_model(
            builder=builder,
            joint=joint,
            operations={operation.id: operation},
            demand_by_product={"P": 3},
            initial_final_inventory_equiv_by_product={},
            quantity_ub_by_slot={(operation.id, 0): 5},
            age_after_sec_by_operation={},
            service_horizon_sec=120,
            planning_horizon_sec=200,
            recovery_checkpoints_sec=[150],
        )
