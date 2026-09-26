import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.joint_stability_milp import add_joint_baseline_stability_model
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


def _build(baseline):
    operation = RouteOperation("P::S1::F", "P", 0, 1, "Final", "F", 1.0)
    builder = Builder()
    joint = add_joint_quantity_model(
        builder=builder,
        operations={operation.id: operation},
        machines=["A", "B"],
        slots_by_operation={operation.id: 1},
        eligible_machines_by_operation={operation.id: ["A", "B"]},
        lot_bounds={(operation.id, "A"): (1, 1), (operation.id, "B"): (1, 1)},
        processing_sec_per_batch={(operation.id, "A"): 1, (operation.id, "B"): 1},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine={
            "A": [{"start_sec": 0, "end_sec": 20}],
            "B": [{"start_sec": 0, "end_sec": 20}],
        },
        release_sec_by_operation={},
        horizon_sec=20,
    )
    builder.eq({joint.q_total_var[operation.id, 0]: 1.0}, 1.0)
    stability = add_joint_baseline_stability_model(
        builder=builder,
        joint=joint,
        scenario={"baseline_schedule": baseline},
        horizon_sec=20,
    )
    return builder, operation, joint, stability


def test_baseline_machine_and_start_are_preferred_when_feasible():
    builder, operation, joint, stability = _build(
        {"V6__P::S1::F__K1": {"machine": "B", "start_sec": 7}}
    )
    objective = {
        **{var: 100.0 * coef for var, coef in stability.machine_change_expr.items()},
        **stability.start_deviation_expr,
    }
    result = _solve(builder, objective)
    assert result.x is not None
    assert result.x[joint.x_var[operation.id, 0, "B"]] == pytest.approx(1.0)
    assert result.x[joint.start_var[operation.id, 0]] == pytest.approx(7.0)
    assert sum(
        coefficient * result.x[variable]
        for variable, coefficient in stability.machine_change_expr.items()
    ) == pytest.approx(0.0)
    assert sum(
        coefficient * result.x[variable]
        for variable, coefficient in stability.start_deviation_expr.items()
    ) == pytest.approx(0.0)


def test_explicit_operation_and_slot_identity_is_supported():
    builder, operation, joint, stability = _build(
        {
            "external-row": {
                "operation_id": "P::S1::F",
                "slot_index": 0,
                "machine": "A",
                "start_sec": 4,
            }
        }
    )
    result = _solve(builder, stability.start_deviation_expr)
    assert result.x is not None
    assert (operation.id, 0) in stability.baseline_by_slot


def test_legacy_generated_route_baseline_maps_to_same_v6_slot():
    builder, operation, joint, stability = _build(
        {"P__S1__F__L1": {"machine": "A", "start_sec": 6}}
    )
    result = _solve(builder, stability.start_deviation_expr)
    assert result.x is not None
    assert (operation.id, 0) in stability.baseline_by_slot
    assert result.x[joint.start_var[operation.id, 0]] == pytest.approx(6.0)


def test_unresolvable_legacy_baseline_id_fails_instead_of_silently_dropping_stability():
    with pytest.raises(ValueError, match="must use a V6 job id"):
        _build({"OLD_GENERATED_JOB": {"machine": "A", "start_sec": 2}})
