"""Checkpoint service/recovery constraints for joint-Q priority slots.

Unlike :mod:`checkpoint_milp`, this block works with quantity decisions that are made
inside the MILP. It linearizes the amount of a Final priority that is usable by each
service/recovery checkpoint, so customer service can be optimized without freezing lot
sizes in preprocessing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Tuple

from .joint_quantity_milp import JointQuantityArtifacts
from .model_vnext import RouteOperation


@dataclass(frozen=True)
class JointCheckpointMilpArtifacts:
    checkpoints_sec: Tuple[int, ...]
    completion_by: Dict[Tuple[str, int, int], int]
    usable_quantity_by: Dict[Tuple[str, int, int], int]
    shortage: Dict[Tuple[str, int], int]
    fairness_var: int
    eod_shortage_expr: Dict[int, float]
    recovery_right_expr: Dict[int, float]
    recovery_left_expr: Dict[int, float]


def _finite_nonnegative(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be finite and non-negative")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError(f"{field} must be finite and non-negative")
    return parsed


def _positive(value: Any, field: str) -> float:
    parsed = _finite_nonnegative(value, field)
    if parsed <= 0:
        raise ValueError(f"{field} must be > 0")
    return parsed


def _integer_seconds(value: Any, field: str) -> int:
    parsed = _finite_nonnegative(value, field)
    if abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{field} must be integer seconds")
    return int(round(parsed))


def _ordered_checkpoints(
    *,
    service_horizon_sec: int,
    planning_horizon_sec: int,
    recovery_checkpoints_sec: Sequence[int],
) -> Tuple[int, ...]:
    service = _integer_seconds(service_horizon_sec, "service_horizon_sec")
    planning = _integer_seconds(planning_horizon_sec, "planning_horizon_sec")
    if service <= 0:
        raise ValueError("service_horizon_sec must be positive")
    if planning < service:
        raise ValueError("planning_horizon_sec must be >= service_horizon_sec")
    if not isinstance(recovery_checkpoints_sec, Sequence) or isinstance(
        recovery_checkpoints_sec, (str, bytes)
    ):
        raise ValueError("recovery_checkpoints_sec must be a sequence")

    points = [service]
    for index, value in enumerate(recovery_checkpoints_sec):
        checkpoint = _integer_seconds(
            value, f"recovery_checkpoints_sec[{index}]"
        )
        if checkpoint <= service or checkpoint > planning:
            raise ValueError(
                "recovery checkpoints must satisfy service_horizon_sec < "
                "checkpoint <= planning_horizon_sec"
            )
        points.append(checkpoint)
    if planning > service:
        points.append(planning)
    return tuple(sorted(set(points)))


def _add(expr: Dict[int, float], variable: int, coefficient: float) -> None:
    coefficient = float(coefficient)
    if abs(coefficient) <= 1e-15:
        return
    expr[int(variable)] = expr.get(int(variable), 0.0) + coefficient


def _validated_inventory_expr(
    raw: Mapping[str, Mapping[int, float]] | None,
    demand: Mapping[str, float],
) -> Dict[str, Dict[int, float]]:
    if raw is None:
        return {product: {} for product in demand}
    if not isinstance(raw, Mapping):
        raise ValueError(
            "initial_final_inventory_equiv_expr_by_product must be a mapping"
        )
    unknown = {str(product) for product in raw} - set(demand)
    if unknown:
        raise ValueError(
            "initial Final inventory expressions reference product(s) without "
            "positive demand: " + ", ".join(sorted(unknown))
        )
    out: Dict[str, Dict[int, float]] = {product: {} for product in demand}
    for product in demand:
        expression = raw.get(product, {})
        if not isinstance(expression, Mapping):
            raise ValueError(
                f"initial_final_inventory_equiv_expr_by_product[{product!r}] "
                "must be a variable-coefficient mapping"
            )
        for variable, coefficient in expression.items():
            parsed = float(coefficient)
            if not math.isfinite(parsed) or parsed < 0:
                raise ValueError(
                    f"initial Final inventory expression for {product!r} must "
                    "use finite non-negative coefficients"
                )
            if abs(parsed) > 1e-15:
                out[product][int(variable)] = parsed
    return out


def add_joint_checkpoint_service_model(
    *,
    builder: Any,
    joint: JointQuantityArtifacts,
    operations: Mapping[str, RouteOperation],
    demand_by_product: Mapping[str, float],
    initial_final_inventory_equiv_by_product: Mapping[str, float] | None,
    quantity_ub_by_slot: Mapping[Tuple[str, int], float],
    age_after_sec_by_operation: Mapping[str, float] | None,
    service_horizon_sec: int,
    planning_horizon_sec: int,
    recovery_checkpoints_sec: Sequence[int],
    initial_final_inventory_equiv_expr_by_product: Mapping[
        str, Mapping[int, float]
    ]
    | None = None,
    service_quantity_var_by_slot: Mapping[Tuple[str, int], int] | None = None,
    epsilon_sec: float = 1.0,
) -> JointCheckpointMilpArtifacts:
    """Add service-horizon and recovery constraints directly on joint-Q slots.

    For a Final slot ``(r,k)`` and checkpoint ``h`` we create ``C[r,k,h]`` and
    ``QUSE[r,k,h]``. ``C`` is true exactly when the active priority is usable by the
    checkpoint (up to ``epsilon_sec`` numerical separation), and ``QUSE`` is an exact
    binary linearization of ``QTOTAL * C``::

        0 <= QUSE <= QTOTAL
        QUSE <= U*C
        QUSE >= QTOTAL - U*(1-C)

    Customer-facing quantity is then ``QUSE / gamma_r`` final-equivalent batches.
    Initial usable Final inventory may be supplied either as fixed equivalents or as
    an endogenous linear expression (for example the shared-pool allocation variables
    from :mod:`final_inventory_milp`). Both sources are additive.

    The returned recovery expressions are checkpoint lower/upper Riemann envelopes;
    they intentionally do not claim exact continuous event-time recovery area.
    """
    if not isinstance(joint, JointQuantityArtifacts):
        raise ValueError("joint must be JointQuantityArtifacts")
    if not isinstance(operations, Mapping) or not operations:
        raise ValueError("operations must be a non-empty mapping")
    if not isinstance(demand_by_product, Mapping):
        raise ValueError("demand_by_product must be a mapping")
    if not isinstance(quantity_ub_by_slot, Mapping):
        raise ValueError("quantity_ub_by_slot must be a mapping")

    initial_inventory_raw = initial_final_inventory_equiv_by_product or {}
    age_raw = age_after_sec_by_operation or {}
    if not isinstance(initial_inventory_raw, Mapping):
        raise ValueError("initial_final_inventory_equiv_by_product must be a mapping")
    if not isinstance(age_raw, Mapping):
        raise ValueError("age_after_sec_by_operation must be a mapping")

    checkpoints = _ordered_checkpoints(
        service_horizon_sec=service_horizon_sec,
        planning_horizon_sec=planning_horizon_sec,
        recovery_checkpoints_sec=recovery_checkpoints_sec,
    )
    epsilon = _positive(epsilon_sec, "epsilon_sec")

    demand: Dict[str, float] = {}
    for product, value in demand_by_product.items():
        quantity = _finite_nonnegative(value, f"demand_by_product[{product!r}]")
        if quantity > 0:
            demand[str(product)] = quantity
    if not demand:
        raise ValueError("demand_by_product must contain at least one positive demand")

    initial_inventory = {
        product: _finite_nonnegative(
            initial_inventory_raw.get(product, 0.0),
            f"initial_final_inventory_equiv_by_product[{product!r}]",
        )
        for product in demand
    }
    initial_inventory_expr = _validated_inventory_expr(
        initial_final_inventory_equiv_expr_by_product, demand
    )

    final_operations: Dict[str, RouteOperation] = {}
    for op_id, operation in operations.items():
        if not isinstance(operation, RouteOperation) or str(operation.id) != str(op_id):
            raise ValueError(f"operations[{op_id!r}] has invalid identity/type")
        if operation.stage_count <= 0:
            raise ValueError(f"operations[{op_id!r}] has invalid stage_count")
        if (
            operation.stage_index == operation.stage_count - 1
            and operation.product in demand
        ):
            if operation.product in final_operations:
                raise ValueError(
                    f"product {operation.product!r} has multiple Final route operations"
                )
            _positive(
                operation.batches_per_final_equivalent,
                f"operations[{op_id!r}].batches_per_final_equivalent",
            )
            final_operations[operation.product] = operation

    missing_final = sorted(set(demand) - set(final_operations))
    if missing_final:
        raise ValueError(
            "positive demand has no Final route operation for product(s): "
            + ", ".join(missing_final)
        )

    completion_by: Dict[Tuple[str, int, int], int] = {}
    usable_quantity_by: Dict[Tuple[str, int, int], int] = {}
    shortage: Dict[Tuple[str, int], int] = {}

    for product, operation in final_operations.items():
        op_id = operation.id
        slots = joint.slot_ids_by_operation.get(op_id)
        if slots is None:
            raise ValueError(
                f"joint model has no slots for Final operation {op_id!r}"
            )
        age = _finite_nonnegative(
            age_raw.get(op_id, 0.0),
            f"age_after_sec_by_operation[{op_id!r}]",
        )
        for slot in slots:
            key = (op_id, int(slot))
            if (
                key not in joint.y_var
                or key not in joint.q_total_var
                or key not in joint.end_var
            ):
                raise ValueError(f"joint artifacts are incomplete for slot {key}")
            if key not in quantity_ub_by_slot:
                raise ValueError(f"missing quantity_ub_by_slot for {key}")
            quantity_ub = _finite_nonnegative(
                quantity_ub_by_slot[key],
                f"quantity_ub_by_slot[{key!r}]",
            )
            if quantity_ub <= 0:
                raise ValueError(
                    f"quantity_ub_by_slot[{key!r}] must be > 0"
                )

            present = joint.y_var[key]
            service_quantity_vars = service_quantity_var_by_slot or {}
            quantity = service_quantity_vars.get(key, joint.q_total_var[key])
            end = joint.end_var[key]
            previous_completion = None
            previous_usable = None

            for h_index, checkpoint in enumerate(checkpoints):
                complete = builder.var(
                    f"JCOMPLETE[{op_id},{slot},{checkpoint}]",
                    0.0,
                    1.0,
                    integer=True,
                )
                usable = builder.var(
                    f"JQUSE[{op_id},{slot},{checkpoint}]",
                    0.0,
                    quantity_ub,
                    integer=True,
                )
                completion_by[op_id, int(slot), h_index] = complete
                usable_quantity_by[op_id, int(slot), h_index] = usable

                builder.le({complete: 1.0, present: -1.0}, 0.0)

                late_m = max(
                    1.0,
                    float(planning_horizon_sec)
                    + age
                    - float(checkpoint),
                )
                builder.le(
                    {end: 1.0, complete: late_m},
                    float(checkpoint) - age + late_m,
                )

                threshold = float(checkpoint) + epsilon - age
                early_m = max(
                    1.0,
                    float(planning_horizon_sec),
                    abs(threshold),
                )
                builder.ge(
                    {
                        end: 1.0,
                        complete: early_m,
                        present: -early_m,
                    },
                    threshold - early_m,
                )

                builder.le({usable: 1.0, quantity: -1.0}, 0.0)
                builder.le(
                    {usable: 1.0, complete: -quantity_ub}, 0.0
                )
                builder.ge(
                    {
                        usable: 1.0,
                        quantity: -1.0,
                        complete: -quantity_ub,
                    },
                    -quantity_ub,
                )

                if previous_completion is not None:
                    builder.le(
                        {previous_completion: 1.0, complete: -1.0}, 0.0
                    )
                    builder.le(
                        {previous_usable: 1.0, usable: -1.0}, 0.0
                    )
                previous_completion = complete
                previous_usable = usable

    fairness = builder.var(
        "joint_checkpoint_max_shortage_ratio", 0.0, 1.0
    )
    eod_shortage_expr: Dict[int, float] = {}
    recovery_right_expr: Dict[int, float] = {}
    recovery_left_expr: Dict[int, float] = {}

    for product, demand_quantity in demand.items():
        operation = final_operations[product]
        gamma = _positive(
            operation.batches_per_final_equivalent,
            f"operations[{operation.id!r}].batches_per_final_equivalent",
        )
        inventory = initial_inventory[product]
        for h_index, checkpoint in enumerate(checkpoints):
            short = builder.var(
                f"JSHORT[{product},{checkpoint}]",
                0.0,
                demand_quantity,
            )
            shortage[product, h_index] = short
            expression: Dict[int, float] = {short: 1.0}
            for variable, coefficient in initial_inventory_expr[product].items():
                _add(expression, variable, coefficient)
            for slot in joint.slot_ids_by_operation[operation.id]:
                _add(
                    expression,
                    usable_quantity_by[
                        operation.id, int(slot), h_index
                    ],
                    1.0 / gamma,
                )
            builder.ge(expression, demand_quantity - inventory)

            if h_index == 0:
                _add(eod_shortage_expr, short, 1.0)
                builder.ge(
                    {
                        fairness: 1.0,
                        short: -1.0 / max(1.0, demand_quantity),
                    },
                    0.0,
                )
            else:
                builder.le(
                    {
                        short: 1.0,
                        shortage[product, h_index - 1]: -1.0,
                    },
                    0.0,
                )

    for h_index in range(1, len(checkpoints)):
        width = float(
            checkpoints[h_index] - checkpoints[h_index - 1]
        )
        for product in demand:
            _add(
                recovery_right_expr,
                shortage[product, h_index],
                width,
            )
            _add(
                recovery_left_expr,
                shortage[product, h_index - 1],
                width,
            )

    return JointCheckpointMilpArtifacts(
        checkpoints_sec=checkpoints,
        completion_by=completion_by,
        usable_quantity_by=usable_quantity_by,
        shortage=shortage,
        fairness_var=fairness,
        eod_shortage_expr=eod_shortage_expr,
        recovery_right_expr=recovery_right_expr,
        recovery_left_expr=recovery_left_expr,
    )
