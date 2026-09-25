"""Joint quantity/assignment/timing block for the target Banbury APS formulation.

This is the first executable block where lot size is a decision *inside* the MILP
rather than a preprocessing result. It intentionally stops before machine sequencing
and material provenance; those are separate reusable blocks.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Tuple

from .model_vnext import RouteOperation


@dataclass(frozen=True)
class JointQuantityArtifacts:
    q_var: Dict[Tuple[str, int, str], int]
    x_var: Dict[Tuple[str, int, str], int]
    y_var: Dict[Tuple[str, int], int]
    q_total_var: Dict[Tuple[str, int], int]
    start_var: Dict[Tuple[str, int], int]
    end_var: Dict[Tuple[str, int], int]
    window_var: Dict[Tuple[str, int, str, int], int]
    slot_ids_by_operation: Dict[str, Tuple[int, ...]]


def _finite(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a finite number")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field} must be finite")
    return parsed


def _nonnegative(value: Any, field: str) -> float:
    parsed = _finite(value, field)
    if parsed < 0:
        raise ValueError(f"{field} must be non-negative")
    return parsed


def _positive_int(value: Any, field: str) -> int:
    parsed = _finite(value, field)
    if parsed <= 0 or abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{field} must be a positive integer")
    return int(round(parsed))


def _integer_nonnegative(value: Any, field: str) -> int:
    parsed = _finite(value, field)
    if parsed < 0 or abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{field} must be a non-negative integer")
    return int(round(parsed))


def _window(raw: Any, field: str, horizon: float) -> tuple[float, float]:
    if not isinstance(raw, Mapping):
        raise ValueError(f"{field} must be a mapping")
    start = _nonnegative(raw.get("start_sec"), f"{field}.start_sec")
    end = _nonnegative(raw.get("end_sec"), f"{field}.end_sec")
    if end <= start:
        raise ValueError(f"{field} must satisfy start_sec < end_sec")
    if end > horizon + 1e-9:
        raise ValueError(f"{field}.end_sec cannot exceed horizon_sec")
    return start, end


def add_joint_quantity_model(
    *,
    builder: Any,
    operations: Mapping[str, RouteOperation],
    machines: Sequence[str],
    slots_by_operation: Mapping[str, int],
    eligible_machines_by_operation: Mapping[str, Sequence[str]],
    lot_bounds: Mapping[Tuple[str, str], Tuple[int, int]],
    processing_sec_per_batch: Mapping[Tuple[str, str], float],
    inter_batch_gap_sec: Mapping[Tuple[str, str], float] | None,
    fixed_inside_priority_sec: Mapping[Tuple[str, str], float] | None,
    availability_windows_by_machine: Mapping[str, Sequence[Mapping[str, Any]]],
    release_sec_by_operation: Mapping[str, float] | None,
    horizon_sec: float,
    compact_slots: bool = True,
) -> JointQuantityArtifacts:
    """Create `Q[r,k,m]`, assignment, activation, timing and window constraints.

    For active slot ``(r,k)`` exactly one eligible machine is selected::

        sum_m X[r,k,m] = Y[r,k]

    and machine-specific lot bounds are native decisions::

        L[r,m] X[r,k,m] <= Q[r,k,m] <= U[r,m] X[r,k,m]

    Total slot quantity::

        QTOTAL[r,k] = sum_m Q[r,k,m]

    Duration is linear despite variable quantity because only one machine is active::

        E-S = sum_m ((t_rm + g_rm) Q_rkm + (fixed_rm - g_rm) X_rkm)

    which equals ``q*t + (q-1)*g + fixed`` on the chosen machine.

    ``Z[r,k,m,w]`` chooses one effective availability window whenever machine ``m``
    is selected, keeping the entire priority inside one continuous capacity block.

    This block does not yet add sequence non-overlap/setup between priorities, route
    material flow, service shortage or objective stages. Those are composed by later
    blocks so the target formulation remains reviewable and testable in pieces.
    """
    if not isinstance(operations, Mapping) or not operations:
        raise ValueError("operations must be a non-empty mapping")
    machine_list = tuple(dict.fromkeys(str(machine) for machine in machines))
    if not machine_list:
        raise ValueError("machines must not be empty")
    horizon = _nonnegative(horizon_sec, "horizon_sec")
    if horizon <= 0:
        raise ValueError("horizon_sec must be positive")

    gap_map = inter_batch_gap_sec or {}
    fixed_map = fixed_inside_priority_sec or {}
    release_map = release_sec_by_operation or {}
    for name, raw in (
        ("slots_by_operation", slots_by_operation),
        ("eligible_machines_by_operation", eligible_machines_by_operation),
        ("lot_bounds", lot_bounds),
        ("processing_sec_per_batch", processing_sec_per_batch),
        ("inter_batch_gap_sec", gap_map),
        ("fixed_inside_priority_sec", fixed_map),
        ("availability_windows_by_machine", availability_windows_by_machine),
        ("release_sec_by_operation", release_map),
    ):
        if not isinstance(raw, Mapping):
            raise ValueError(f"{name} must be a mapping")

    operation_ids = set(operations)
    if set(slots_by_operation) != operation_ids:
        raise ValueError("slots_by_operation keys must exactly match operations")
    if set(eligible_machines_by_operation) != operation_ids:
        raise ValueError(
            "eligible_machines_by_operation keys must exactly match operations"
        )
    unknown_release = set(release_map) - operation_ids
    if unknown_release:
        raise ValueError(
            f"release_sec_by_operation references unknown operations: {sorted(unknown_release)}"
        )

    windows: Dict[str, Tuple[Tuple[float, float], ...]] = {}
    for machine in machine_list:
        raw_windows = availability_windows_by_machine.get(machine, ())
        if not isinstance(raw_windows, Sequence) or isinstance(raw_windows, (str, bytes)):
            raise ValueError(f"availability_windows_by_machine[{machine!r}] must be a sequence")
        parsed = tuple(
            _window(item, f"availability[{machine}][{index}]", horizon)
            for index, item in enumerate(raw_windows)
        )
        for left, right in zip(parsed, parsed[1:]):
            if right[0] < left[1] - 1e-9:
                raise ValueError(
                    f"availability windows for machine {machine!r} must be non-overlapping and sorted"
                )
        windows[machine] = parsed

    q_var: Dict[Tuple[str, int, str], int] = {}
    x_var: Dict[Tuple[str, int, str], int] = {}
    y_var: Dict[Tuple[str, int], int] = {}
    q_total_var: Dict[Tuple[str, int], int] = {}
    start_var: Dict[Tuple[str, int], int] = {}
    end_var: Dict[Tuple[str, int], int] = {}
    window_var: Dict[Tuple[str, int, str, int], int] = {}
    slot_ids_by_operation: Dict[str, Tuple[int, ...]] = {}

    for op_id, operation in operations.items():
        if not isinstance(operation, RouteOperation) or str(operation.id) != str(op_id):
            raise ValueError(f"operations[{op_id!r}] has invalid identity/type")
        slot_count = _positive_int(
            slots_by_operation[op_id], f"slots_by_operation[{op_id!r}]"
        )
        slot_ids = tuple(range(slot_count))
        slot_ids_by_operation[op_id] = slot_ids

        eligible_raw = eligible_machines_by_operation[op_id]
        if not isinstance(eligible_raw, Sequence) or isinstance(eligible_raw, (str, bytes)):
            raise ValueError(
                f"eligible_machines_by_operation[{op_id!r}] must be a sequence"
            )
        eligible = tuple(dict.fromkeys(str(machine) for machine in eligible_raw))
        unknown_machine = set(eligible) - set(machine_list)
        if unknown_machine:
            raise ValueError(
                f"operation {op_id!r} references unknown eligible machine(s): {sorted(unknown_machine)}"
            )
        if not eligible:
            raise ValueError(f"operation {op_id!r} has no eligible machine")

        machine_params: Dict[str, tuple[int, int, float, float, float]] = {}
        for machine in eligible:
            key = (op_id, machine)
            if key not in lot_bounds:
                raise ValueError(f"missing lot_bounds for {key}")
            raw_bounds = lot_bounds[key]
            if not isinstance(raw_bounds, (list, tuple)) or len(raw_bounds) != 2:
                raise ValueError(f"lot_bounds[{key!r}] must be (min,max)")
            minimum = _integer_nonnegative(raw_bounds[0], f"lot_bounds[{key!r}].min")
            maximum = _integer_nonnegative(raw_bounds[1], f"lot_bounds[{key!r}].max")
            if minimum <= 0 or maximum < minimum:
                raise ValueError(
                    f"lot_bounds[{key!r}] must satisfy 1 <= min <= max"
                )
            if key not in processing_sec_per_batch:
                raise ValueError(f"missing processing_sec_per_batch for {key}")
            processing = _nonnegative(
                processing_sec_per_batch[key], f"processing_sec_per_batch[{key!r}]"
            )
            if processing <= 0:
                raise ValueError(f"processing_sec_per_batch[{key!r}] must be > 0")
            gap = _nonnegative(gap_map.get(key, 0.0), f"inter_batch_gap_sec[{key!r}]")
            fixed = _nonnegative(
                fixed_map.get(key, 0.0), f"fixed_inside_priority_sec[{key!r}]"
            )
            # A machine with no capacity window is not a real assignment candidate.
            if not windows.get(machine):
                continue
            machine_params[machine] = (minimum, maximum, processing, gap, fixed)

        if not machine_params:
            raise ValueError(
                f"operation {op_id!r} has no eligible machine with an availability window"
            )

        release = _nonnegative(
            release_map.get(op_id, 0.0), f"release_sec_by_operation[{op_id!r}]"
        )
        max_quantity = max(params[1] for params in machine_params.values())

        for slot in slot_ids:
            y = builder.var(f"Y[{op_id},{slot}]", 0.0, 1.0, integer=True)
            q_total = builder.var(
                f"QTOTAL[{op_id},{slot}]", 0.0, float(max_quantity), integer=True
            )
            start = builder.var(f"S[{op_id},{slot}]", 0.0, horizon)
            end = builder.var(f"E[{op_id},{slot}]", 0.0, horizon)
            y_var[op_id, slot] = y
            q_total_var[op_id, slot] = q_total
            start_var[op_id, slot] = start
            end_var[op_id, slot] = end

            assignment_expr = {y: -1.0}
            total_quantity_expr = {q_total: 1.0}
            duration_expr = {end: 1.0, start: -1.0}

            for machine, (minimum, maximum, processing, gap, fixed) in machine_params.items():
                x = builder.var(
                    f"X[{op_id},{slot},{machine}]", 0.0, 1.0, integer=True
                )
                q = builder.var(
                    f"Q[{op_id},{slot},{machine}]",
                    0.0,
                    float(maximum),
                    integer=True,
                )
                x_var[op_id, slot, machine] = x
                q_var[op_id, slot, machine] = q
                assignment_expr[x] = 1.0
                total_quantity_expr[q] = total_quantity_expr.get(q, 0.0) - 1.0
                builder.ge({q: 1.0, x: -float(minimum)}, 0.0)
                builder.le({q: 1.0, x: -float(maximum)}, 0.0)

                # end - start = (t+g)q + (fixed-g)x
                duration_expr[q] = duration_expr.get(q, 0.0) - (processing + gap)
                duration_expr[x] = duration_expr.get(x, 0.0) - (fixed - gap)

                z_sum = {x: -1.0}
                for window_index, (window_start, window_end) in enumerate(windows[machine]):
                    z = builder.var(
                        f"Z[{op_id},{slot},{machine},{window_index}]",
                        0.0,
                        1.0,
                        integer=True,
                    )
                    window_var[op_id, slot, machine, window_index] = z
                    z_sum[z] = 1.0
                    # z=1 => S >= window_start.
                    builder.ge({start: 1.0, z: -window_start}, 0.0)
                    # z=1 => E <= window_end; z=0 => E <= horizon.
                    relax = horizon - window_end
                    builder.le(
                        {end: 1.0, z: relax},
                        horizon,
                    )
                builder.eq(z_sum, 0.0)

            builder.eq(assignment_expr, 0.0)
            builder.eq(total_quantity_expr, 0.0)
            builder.eq(duration_expr, 0.0)
            builder.le({start: 1.0, y: -horizon}, 0.0)
            builder.le({end: 1.0, y: -horizon}, 0.0)
            if release > 0:
                builder.ge({start: 1.0, y: -release}, 0.0)

        if compact_slots and slot_count > 1:
            for left, right in zip(slot_ids, slot_ids[1:]):
                builder.le(
                    {y_var[op_id, right]: 1.0, y_var[op_id, left]: -1.0},
                    0.0,
                )

    return JointQuantityArtifacts(
        q_var=q_var,
        x_var=x_var,
        y_var=y_var,
        q_total_var=q_total_var,
        start_var=start_var,
        end_var=end_var,
        window_var=window_var,
        slot_ids_by_operation=slot_ids_by_operation,
    )
