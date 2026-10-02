import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteOperation
from banbury_aps.shift_extension_milp import add_shift_extension_model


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


def _build(processing, effective_windows=None):
    operation = RouteOperation("P::F", "P", 0, 1, "Final", "F", 1.0)
    scenario = {
        "horizon_sec": 20,
        "shift_extension_policy": {
            "enabled": True,
            "tiers": [
                {"extra_sec": 0, "cost": 0.0, "label": "regular"},
                {"extra_sec": 10, "cost": 5.0, "label": "extended"},
            ],
        },
        "_regular_shifts": {"A": [{"start_sec": 0, "end_sec": 10}]},
        "shifts": {
            "A": effective_windows
            or [{"start_sec": 0, "end_sec": 20}]
        },
    }
    builder = Builder()
    joint = add_joint_quantity_model(
        builder=builder,
        operations={operation.id: operation},
        machines=["A"],
        slots_by_operation={operation.id: 1},
        eligible_machines_by_operation={operation.id: ["A"]},
        lot_bounds={(operation.id, "A"): (1, 1)},
        processing_sec_per_batch={(operation.id, "A"): processing},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine=scenario["shifts"],
        release_sec_by_operation={},
        horizon_sec=20,
    )
    builder.eq({joint.q_total_var[operation.id, 0]: 1.0}, 1.0)
    extension = add_shift_extension_model(
        builder=builder,
        joint=joint,
        scenario=scenario,
        machines=["A"],
    )
    return builder, operation, joint, extension


def _chosen_metadata(extension, solution):
    chosen = []
    for key, variable in extension.tier_var.items():
        if solution[variable] > 0.5:
            chosen.append(extension.tier_metadata[key])
    return chosen


def test_regular_tier_is_selected_when_priority_fits_before_nominal_end():
    builder, operation, joint, extension = _build(processing=8)
    result = _solve(builder, extension.cost_expr)
    assert result.x is not None
    assert result.fun == pytest.approx(0.0)
    chosen = _chosen_metadata(extension, result.x)
    assert len(chosen) == 1
    assert chosen[0]["label"] == "regular"
    assert result.x[joint.end_var[operation.id, 0]] <= 10 + 1e-7


def test_extension_tier_is_required_and_charged_when_end_crosses_regular_shift():
    builder, operation, joint, extension = _build(processing=15)
    result = _solve(builder, extension.cost_expr)
    assert result.x is not None
    assert result.fun == pytest.approx(5.0)
    chosen = _chosen_metadata(extension, result.x)
    assert len(chosen) == 1
    assert chosen[0]["label"] == "extended"
    assert result.x[joint.end_var[operation.id, 0]] == pytest.approx(15.0)


def test_downtime_split_effective_window_maps_back_to_same_nominal_shift():
    builder, operation, joint, extension = _build(
        processing=6,
        effective_windows=[
            {"start_sec": 0, "end_sec": 5},
            {"start_sec": 8, "end_sec": 20},
        ],
    )
    result = _solve(builder, extension.cost_expr)
    assert result.x is not None
    assert extension.nominal_by_effective_window[("A", 0)] == 0
    assert extension.nominal_by_effective_window[("A", 1)] == 0
    # 6 seconds cannot fit in 0-5, so the second segment is used; ending after the
    # regular 10s endpoint requires the extension tier.
    assert result.fun == pytest.approx(5.0)
    assert result.x[joint.start_var[operation.id, 0]] >= 8 - 1e-7
