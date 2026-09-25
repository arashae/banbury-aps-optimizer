import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteOperation


def _operation():
    return RouteOperation(
        id="P::S1::C",
        product="P",
        stage_index=0,
        stage_count=1,
        stage_name="Final",
        compound="C",
        batches_per_final_equivalent=1.0,
    )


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


def _base_kwargs(slots=1, release=0, windows=None, lot_bounds=None):
    op = _operation()
    return op, {
        "operations": {op.id: op},
        "machines": ["A", "B"],
        "slots_by_operation": {op.id: slots},
        "eligible_machines_by_operation": {op.id: ["A", "B"]},
        "lot_bounds": lot_bounds
        or {(op.id, "A"): (1, 5), (op.id, "B"): (1, 5)},
        "processing_sec_per_batch": {(op.id, "A"): 10, (op.id, "B"): 20},
        "inter_batch_gap_sec": {(op.id, "A"): 2, (op.id, "B"): 0},
        "fixed_inside_priority_sec": {(op.id, "A"): 5, (op.id, "B"): 0},
        "availability_windows_by_machine": windows
        or {
            "A": [{"start_sec": 0, "end_sec": 100}],
            "B": [{"start_sec": 0, "end_sec": 100}],
        },
        "release_sec_by_operation": {op.id: release},
        "horizon_sec": 100,
    }


def test_joint_q_selects_faster_machine_and_computes_variable_lot_duration():
    builder = Builder()
    op, kwargs = _base_kwargs()
    artifacts = add_joint_quantity_model(builder=builder, **kwargs)
    q_total = artifacts.q_total_var[op.id, 0]
    end = artifacts.end_var[op.id, 0]
    builder.eq({q_total: 1.0}, 3.0)

    result = _solve(builder, {end: 1.0})
    assert result.x is not None
    assert result.x[artifacts.x_var[op.id, 0, "A"]] > 0.5
    assert result.x[artifacts.x_var[op.id, 0, "B"]] < 0.5
    assert result.x[artifacts.q_var[op.id, 0, "A"]] == pytest.approx(3.0)
    # A duration = 3*10 + (3-1)*2 + fixed 5 = 39 seconds.
    assert result.x[artifacts.start_var[op.id, 0]] == pytest.approx(0.0)
    assert result.x[end] == pytest.approx(39.0)


def test_release_time_moves_whole_variable_priority_without_changing_duration():
    builder = Builder()
    op, kwargs = _base_kwargs(release=30)
    artifacts = add_joint_quantity_model(builder=builder, **kwargs)
    builder.eq({artifacts.q_total_var[op.id, 0]: 1.0}, 3.0)
    result = _solve(builder, {artifacts.end_var[op.id, 0]: 1.0})

    assert result.x is not None
    assert result.x[artifacts.start_var[op.id, 0]] == pytest.approx(30.0)
    assert result.x[artifacts.end_var[op.id, 0]] == pytest.approx(69.0)


def test_window_timing_can_make_slower_machine_finish_earlier():
    builder = Builder()
    op, kwargs = _base_kwargs(
        windows={
            "A": [{"start_sec": 50, "end_sec": 100}],
            "B": [{"start_sec": 0, "end_sec": 100}],
        }
    )
    artifacts = add_joint_quantity_model(builder=builder, **kwargs)
    builder.eq({artifacts.q_total_var[op.id, 0]: 1.0}, 3.0)
    result = _solve(builder, {artifacts.end_var[op.id, 0]: 1.0})

    assert result.x is not None
    assert result.x[artifacts.x_var[op.id, 0, "B"]] > 0.5
    assert result.x[artifacts.start_var[op.id, 0]] == pytest.approx(0.0)
    assert result.x[artifacts.end_var[op.id, 0]] == pytest.approx(60.0)


def test_joint_q_splits_three_batches_into_two_native_priority_slots():
    builder = Builder()
    op, kwargs = _base_kwargs(
        slots=2,
        lot_bounds={(op_id := _operation().id, "A"): (1, 2), (op_id, "B"): (1, 2)},
    )
    artifacts = add_joint_quantity_model(builder=builder, **kwargs)
    total_expr = {
        artifacts.q_total_var[op.id, 0]: 1.0,
        artifacts.q_total_var[op.id, 1]: 1.0,
    }
    builder.eq(total_expr, 3.0)
    # Minimize active priorities after satisfying the total requirement.
    result = _solve(
        builder,
        {
            artifacts.y_var[op.id, 0]: 1.0,
            artifacts.y_var[op.id, 1]: 1.0,
        },
    )

    assert result.x is not None
    assert result.x[artifacts.y_var[op.id, 0]] > 0.5
    assert result.x[artifacts.y_var[op.id, 1]] > 0.5
    quantities = sorted(
        [
            round(result.x[artifacts.q_total_var[op.id, 0]]),
            round(result.x[artifacts.q_total_var[op.id, 1]]),
        ]
    )
    assert quantities == [1, 2]


def test_compact_slots_prevent_active_hole():
    builder = Builder()
    op, kwargs = _base_kwargs(slots=2)
    artifacts = add_joint_quantity_model(builder=builder, **kwargs)
    builder.eq({artifacts.y_var[op.id, 1]: 1.0}, 1.0)
    result = _solve(builder)

    assert result.x is not None
    assert result.x[artifacts.y_var[op.id, 0]] > 0.5
    assert result.x[artifacts.y_var[op.id, 1]] > 0.5


def test_operation_without_available_eligible_machine_fails_fast():
    builder = Builder()
    _, kwargs = _base_kwargs(
        windows={"A": [], "B": []}
    )
    with pytest.raises(ValueError, match="no eligible machine with an availability window"):
        add_joint_quantity_model(builder=builder, **kwargs)


def test_fractional_lot_bound_is_rejected_instead_of_truncated():
    builder = Builder()
    op, kwargs = _base_kwargs(
        lot_bounds={("P::S1::C", "A"): (1, 2.5), ("P::S1::C", "B"): (1, 5)}
    )
    with pytest.raises(ValueError, match="non-negative integer"):
        add_joint_quantity_model(builder=builder, **kwargs)
