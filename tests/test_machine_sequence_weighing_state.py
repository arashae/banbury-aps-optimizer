import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.machine_sequence_milp import add_machine_sequence_model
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


def _build(stage_names):
    operations = {
        f"R{index}": RouteOperation(
            id=f"R{index}",
            product=f"P{index}",
            stage_index=0,
            stage_count=1,
            stage_name=stage,
            compound=compound,
            batches_per_final_equivalent=1.0,
        )
        for index, (compound, stage) in enumerate(stage_names, start=1)
    }
    builder = Builder()
    joint = add_joint_quantity_model(
        builder=builder,
        operations=operations,
        machines=["A"],
        slots_by_operation={op_id: 1 for op_id in operations},
        eligible_machines_by_operation={op_id: ["A"] for op_id in operations},
        lot_bounds={(op_id, "A"): (1, 1) for op_id in operations},
        processing_sec_per_batch={(op_id, "A"): 10 for op_id in operations},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine={"A": [{"start_sec": 0, "end_sec": 100}]},
        release_sec_by_operation={},
        horizon_sec=100,
    )
    for op_id in operations:
        builder.eq({joint.q_total_var[op_id, 0]: 1.0}, 1.0)
    plant = {
        "compounds": {
            compound: {"type": stage}
            for compound, stage in stage_names
        },
        "rules": {
            "between_priority_sec": {"A": 0},
            "weighing_heavy_masters": [
                compound for compound, _ in stage_names if compound.startswith("H")
            ],
        },
    }
    sequence = add_machine_sequence_model(
        builder=builder,
        joint=joint,
        operations=operations,
        machines=["A"],
        plant=plant,
        horizon_sec=100,
    )
    return builder, joint, sequence


def test_two_heavies_without_master2_relief_create_one_violation():
    builder, _, sequence = _build([("H1", "Master 1"), ("H2", "Master 1")])
    result = _solve(builder, sequence.weighing_relief_expr)
    assert result.x is not None
    value = sum(
        coefficient * result.x[variable]
        for variable, coefficient in sequence.weighing_relief_expr.items()
    )
    assert value == pytest.approx(1.0)


def test_master2_between_heavies_resets_relief_state():
    builder, joint, sequence = _build(
        [("H1", "Master 1"), ("M2", "Master 2"), ("H2", "Master 1")]
    )
    # Force H1 -> M2 -> H2 by start times; positive durations make this the path.
    builder.eq({joint.start_var["R1", 0]: 1.0}, 0.0)
    builder.eq({joint.start_var["R2", 0]: 1.0}, 10.0)
    builder.eq({joint.start_var["R3", 0]: 1.0}, 20.0)
    result = _solve(builder, sequence.weighing_relief_expr)
    assert result.x is not None
    value = sum(
        coefficient * result.x[variable]
        for variable, coefficient in sequence.weighing_relief_expr.items()
    )
    assert value == pytest.approx(0.0)
