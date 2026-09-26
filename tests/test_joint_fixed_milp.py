import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_fixed_milp import add_joint_fixed_slot_model
from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteOperation


def _solve(builder):
    _, integrality, bounds, constraints = builder.build()
    return milp(
        c=np.zeros(len(builder.names), dtype=float),
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )


def _build(fixed_jobs):
    operation = RouteOperation("P::S1::F", "P", 0, 1, "Final", "F", 1.0)
    builder = Builder()
    joint = add_joint_quantity_model(
        builder=builder,
        operations={operation.id: operation},
        machines=["A", "B"],
        slots_by_operation={operation.id: 1},
        eligible_machines_by_operation={operation.id: ["A", "B"]},
        lot_bounds={(operation.id, "A"): (1, 4), (operation.id, "B"): (1, 4)},
        processing_sec_per_batch={(operation.id, "A"): 2, (operation.id, "B"): 3},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine={
            "A": [{"start_sec": 0, "end_sec": 30}],
            "B": [{"start_sec": 0, "end_sec": 30}],
        },
        release_sec_by_operation={},
        horizon_sec=30,
    )
    fixed = add_joint_fixed_slot_model(
        builder=builder,
        joint=joint,
        fixed_jobs=fixed_jobs,
    )
    return builder, operation, joint, fixed


def test_fixed_slot_forces_presence_machine_start_and_quantity():
    builder, operation, joint, fixed = _build(
        {
            "V6__P::S1::F__K1": {
                "machine": "B",
                "start_sec": 5,
                "qty_batches": 2,
            }
        }
    )
    result = _solve(builder)
    assert result.x is not None
    assert result.x[joint.y_var[operation.id, 0]] == pytest.approx(1.0)
    assert result.x[joint.x_var[operation.id, 0, "B"]] == pytest.approx(1.0)
    assert result.x[joint.q_total_var[operation.id, 0]] == pytest.approx(2.0)
    assert result.x[joint.start_var[operation.id, 0]] == pytest.approx(5.0)
    assert result.x[joint.end_var[operation.id, 0]] == pytest.approx(11.0)
    assert (operation.id, 0) in fixed.fixed_by_slot


def test_fixed_slot_supports_explicit_operation_identity():
    builder, operation, joint, fixed = _build(
        {
            "external-row": {
                "operation_id": "P::S1::F",
                "slot_index": 0,
                "machine": "A",
                "qty": 3,
            }
        }
    )
    result = _solve(builder)
    assert result.x is not None
    assert result.x[joint.x_var[operation.id, 0, "A"]] == pytest.approx(1.0)
    assert result.x[joint.q_total_var[operation.id, 0]] == pytest.approx(3.0)


def test_legacy_generated_route_job_id_maps_to_same_v6_slot():
    builder, operation, joint, fixed = _build(
        {
            "P__S1__F__L1": {
                "machine": "A",
                "start_sec": 4,
                "qty_batches": 2,
            }
        }
    )
    result = _solve(builder)
    assert result.x is not None
    assert (operation.id, 0) in fixed.fixed_by_slot
    assert result.x[joint.start_var[operation.id, 0]] == pytest.approx(4.0)
    assert result.x[joint.q_total_var[operation.id, 0]] == pytest.approx(2.0)


def test_fixed_slot_rejects_unavailable_machine():
    with pytest.raises(ValueError, match="unavailable machine"):
        _build({"V6__P::S1::F__K1": {"machine": "C"}})


def test_unresolvable_legacy_fixed_id_fails_instead_of_being_ignored():
    with pytest.raises(ValueError, match="must use V6"):
        _build({"OLD_JOB": {"machine": "A"}})
