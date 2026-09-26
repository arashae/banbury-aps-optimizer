import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_policy_milp import add_joint_policy_objective_model
from banbury_aps.joint_quantity_milp import add_joint_quantity_model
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


def _joint(operation, machines=("A",), processing=10):
    builder = Builder()
    joint = add_joint_quantity_model(
        builder=builder,
        operations={operation.id: operation},
        machines=list(machines),
        slots_by_operation={operation.id: 1},
        eligible_machines_by_operation={operation.id: list(machines)},
        lot_bounds={(operation.id, machine): (1, 5) for machine in machines},
        processing_sec_per_batch={(operation.id, machine): processing for machine in machines},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine={
            machine: [{"start_sec": 0, "end_sec": 500}] for machine in machines
        },
        release_sec_by_operation={},
        horizon_sec=500,
    )
    return builder, joint


def test_final_tardiness_uses_ready_after_age_not_physical_end():
    op = RouteOperation("P::F", "P", 0, 1, "Final", "F", 1.0)
    builder, joint = _joint(op)
    builder.eq({joint.q_total_var[op.id, 0]: 1.0}, 1.0)
    builder.eq({joint.start_var[op.id, 0]: 1.0}, 80.0)

    policy = add_joint_policy_objective_model(
        builder=builder,
        joint=joint,
        operations={op.id: op},
        plant={"rules": {}},
        due_sec_by_product={"P": 100},
        age_after_sec_by_operation={op.id: 30},
        planning_horizon_sec=500,
    )
    result = _solve(builder, policy.tardiness_expr)
    assert result.x is not None
    # end=90, usable=120, due=100 => 20 seconds late.
    assert result.x[policy.tardiness_var[op.id, 0]] == pytest.approx(20.0)


def test_inactive_final_slot_has_zero_tardiness_even_when_age_exceeds_due():
    op = RouteOperation("P::F", "P", 0, 1, "Final", "F", 1.0)
    builder, joint = _joint(op)
    builder.eq({joint.y_var[op.id, 0]: 1.0}, 0.0)

    policy = add_joint_policy_objective_model(
        builder=builder,
        joint=joint,
        operations={op.id: op},
        plant={"rules": {}},
        due_sec_by_product={"P": 10},
        age_after_sec_by_operation={op.id: 30},
        planning_horizon_sec=500,
    )
    result = _solve(builder, policy.tardiness_expr)
    assert result.x is not None
    assert result.x[policy.tardiness_var[op.id, 0]] == pytest.approx(0.0)


def test_binvx_on_c_is_quantity_weighted_emergency_and_contamination():
    op = RouteOperation("P::M", "P", 0, 2, "Master 1", "BINVX", 1.0)
    builder, joint = _joint(op, machines=("A", "C"))
    builder.eq({joint.q_total_var[op.id, 0]: 1.0}, 3.0)
    builder.eq({joint.x_var[op.id, 0, "C"]: 1.0}, 1.0)

    policy = add_joint_policy_objective_model(
        builder=builder,
        joint=joint,
        operations={op.id: op},
        plant={"rules": {"c_contamination_penalty_compounds": ["BINVX"]}},
        due_sec_by_product={},
        age_after_sec_by_operation={},
        planning_horizon_sec=500,
    )
    result = _solve(builder)
    assert result.x is not None
    emergency = sum(c * result.x[v] for v, c in policy.emergency_expr.items())
    contamination = sum(c * result.x[v] for v, c in policy.contamination_expr.items())
    assert emergency == pytest.approx(3.0)
    assert contamination == pytest.approx(3.0)
