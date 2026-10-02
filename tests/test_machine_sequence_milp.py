import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.machine_sequence_milp import add_machine_sequence_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteOperation


def _ops():
    return {
        "R1": RouteOperation("R1", "P1", 0, 1, "Final", "C1", 1.0),
        "R2": RouteOperation("R2", "P2", 0, 1, "Final", "C2", 1.0),
    }


def _plant():
    return {
        "compounds": {
            "C1": {"type": "Final"},
            "C2": {"type": "Final"},
        },
        "rules": {
            "between_priority_sec": {"A": 0},
            "setup_sec_by_transition": {
                "A": {
                    "C1": {"C2": 5},
                    "C2": {"C1": 20},
                }
            },
            "weighing_heavy_masters": [],
        },
    }


def _joint(builder, windows=None):
    operations = _ops()
    return operations, add_joint_quantity_model(
        builder=builder,
        operations=operations,
        machines=["A"],
        slots_by_operation={"R1": 1, "R2": 1},
        eligible_machines_by_operation={"R1": ["A"], "R2": ["A"]},
        lot_bounds={("R1", "A"): (1, 1), ("R2", "A"): (1, 1)},
        processing_sec_per_batch={("R1", "A"): 10, ("R2", "A"): 10},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine=windows
        or {"A": [{"start_sec": 0, "end_sec": 100}]},
        release_sec_by_operation={},
        horizon_sec=100,
    )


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


def test_machine_path_selects_lower_setup_order_and_enforces_nonoverlap():
    builder = Builder()
    operations, joint = _joint(builder)
    builder.eq({joint.q_total_var["R1", 0]: 1.0}, 1.0)
    builder.eq({joint.q_total_var["R2", 0]: 1.0}, 1.0)
    sequence = add_machine_sequence_model(
        builder=builder,
        joint=joint,
        operations=operations,
        machines=["A"],
        plant=_plant(),
        horizon_sec=100,
    )
    makespan = builder.var("CMAX", 0.0, 100.0)
    builder.ge({makespan: 1.0, joint.end_var["R1", 0]: -1.0}, 0.0)
    builder.ge({makespan: 1.0, joint.end_var["R2", 0]: -1.0}, 0.0)

    result = _solve(builder, {makespan: 1.0})
    assert result.x is not None
    low_setup_arc = ("A", "R1", 0, "R2", 0)
    high_setup_arc = ("A", "R2", 0, "R1", 0)
    assert result.x[sequence.arc_var[low_setup_arc]] > 0.5
    assert result.x[sequence.arc_var[high_setup_arc]] < 0.5
    assert result.x[joint.start_var["R1", 0]] == pytest.approx(0.0)
    assert result.x[joint.end_var["R1", 0]] == pytest.approx(10.0)
    assert result.x[joint.start_var["R2", 0]] == pytest.approx(15.0)
    assert result.x[joint.end_var["R2", 0]] == pytest.approx(25.0)
    assert result.x[makespan] == pytest.approx(25.0)


def test_inactive_successor_does_not_create_false_big_m_infeasibility():
    builder = Builder()
    operations, joint = _joint(
        builder,
        windows={"A": [{"start_sec": 90, "end_sec": 100}]},
    )
    builder.eq({joint.q_total_var["R1", 0]: 1.0}, 1.0)
    builder.eq({joint.q_total_var["R2", 0]: 1.0}, 0.0)
    add_machine_sequence_model(
        builder=builder,
        joint=joint,
        operations=operations,
        machines=["A"],
        plant=_plant(),
        horizon_sec=100,
        earliest_start_by_operation={"R2": 80.0},
    )
    result = _solve(builder, {joint.end_var["R1", 0]: 1.0})

    assert result.x is not None
    assert result.x[joint.start_var["R1", 0]] == pytest.approx(90.0)
    assert result.x[joint.end_var["R1", 0]] == pytest.approx(100.0)
    assert result.x[joint.y_var["R2", 0]] < 0.5
    assert result.x[joint.start_var["R2", 0]] == pytest.approx(0.0)


def test_forbidden_arc_can_encode_known_technology_direction():
    builder = Builder()
    operations, joint = _joint(builder)
    builder.eq({joint.q_total_var["R1", 0]: 1.0}, 1.0)
    builder.eq({joint.q_total_var["R2", 0]: 1.0}, 1.0)
    sequence = add_machine_sequence_model(
        builder=builder,
        joint=joint,
        operations=operations,
        machines=["A"],
        plant=_plant(),
        horizon_sec=100,
        forbidden_arcs={("A", "R1", 0, "R2", 0)},
    )
    makespan = builder.var("CMAX", 0.0, 100.0)
    builder.ge({makespan: 1.0, joint.end_var["R1", 0]: -1.0}, 0.0)
    builder.ge({makespan: 1.0, joint.end_var["R2", 0]: -1.0}, 0.0)
    result = _solve(builder, {makespan: 1.0})

    assert result.x is not None
    assert ("A", "R1", 0, "R2", 0) not in sequence.arc_var
    reverse = sequence.arc_var[("A", "R2", 0, "R1", 0)]
    assert result.x[reverse] > 0.5
    assert result.x[makespan] == pytest.approx(40.0)


def test_single_active_node_is_both_source_and_sink_without_self_arc():
    builder = Builder()
    operations, joint = _joint(builder)
    builder.eq({joint.q_total_var["R1", 0]: 1.0}, 1.0)
    builder.eq({joint.q_total_var["R2", 0]: 1.0}, 0.0)
    sequence = add_machine_sequence_model(
        builder=builder,
        joint=joint,
        operations=operations,
        machines=["A"],
        plant=_plant(),
        horizon_sec=100,
    )
    result = _solve(builder, {joint.end_var["R1", 0]: 1.0})

    assert result.x is not None
    assert result.x[sequence.use_machine_var["A"]] > 0.5
    assert result.x[sequence.source_var["A", "R1", 0]] > 0.5
    assert result.x[sequence.sink_var["A", "R1", 0]] > 0.5
