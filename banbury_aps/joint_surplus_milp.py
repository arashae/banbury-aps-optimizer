"""Planning-horizon surplus and production-utility block for joint-Q.

Customer shortage is already modeled by :mod:`joint_checkpoint_milp`. This module
turns the planning-horizon balance into an exact shortage/surplus split and exposes the
reviewed piecewise utility without crediting Final quantity before it is usable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Tuple

from .joint_checkpoint_milp import JointCheckpointMilpArtifacts
from .joint_quantity_milp import JointQuantityArtifacts
from .model_vnext import RouteOperation


@dataclass(frozen=True)
class JointSurplusMilpArtifacts:
    surplus_var: Dict[str, int]
    service_surplus_side_var: Dict[str, int]
    first_band_var: Dict[str, int]
    beyond_band_var: Dict[str, int]
    negative_utility_expr: Dict[int, float]
    planning_balance_expr: Dict[str, Dict[int, float]]
    target_surplus_by_product: Dict[str, float]
    alpha: float
    beta: float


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


def _add(expr: Dict[int, float], variable: int, coefficient: float) -> None:
    coefficient = float(coefficient)
    if abs(coefficient) <= 1e-15:
        return
    expr[int(variable)] = expr.get(int(variable), 0.0) + coefficient


def _inventory_exprs(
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
            "positive service demand: " + ", ".join(sorted(unknown))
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


def add_joint_surplus_utility_model(
    *,
    builder: Any,
    joint: JointQuantityArtifacts,
    checkpoint: JointCheckpointMilpArtifacts,
    operations: Mapping[str, RouteOperation],
    service_demand_by_product: Mapping[str, float],
    initial_final_inventory_equiv_by_product: Mapping[str, float] | None,
    quantity_ub_by_slot: Mapping[Tuple[str, int], float],
    production_utility_policy: Mapping[str, Any] | None,
    initial_final_inventory_equiv_expr_by_product: Mapping[
        str, Mapping[int, float]
    ]
    | None = None,
    initial_final_inventory_equiv_ub_by_product: Mapping[str, float] | None = None,
) -> JointSurplusMilpArtifacts:
    """Add exact planning shortage/surplus balance and piecewise surplus utility.

    Only Final quantity usable by the *last checkpoint* receives surplus credit. For
    each product, fixed and endogenous usable Final inventory are both included::

        short_plan - surplus_plan + inventory_expr + usable_final_equiv
            = demand - fixed_inventory

    A binary side variable prevents positive shortage and positive surplus
    simultaneously. If production utility is enabled, surplus is decomposed into the
    reviewed first band and beyond-target band. Minimizing the returned negative
    utility expression is equivalent to maximizing::

        alpha * min(surplus, target) + beta * max(0, surplus-target)

    with ``alpha >= beta >= 0``.
    """
    if not isinstance(joint, JointQuantityArtifacts):
        raise ValueError("joint must be JointQuantityArtifacts")
    if not isinstance(checkpoint, JointCheckpointMilpArtifacts):
        raise ValueError("checkpoint must be JointCheckpointMilpArtifacts")
    if not isinstance(operations, Mapping):
        raise ValueError("operations must be a mapping")
    if not isinstance(service_demand_by_product, Mapping):
        raise ValueError("service_demand_by_product must be a mapping")
    if not isinstance(quantity_ub_by_slot, Mapping):
        raise ValueError("quantity_ub_by_slot must be a mapping")

    policy = dict(production_utility_policy or {})
    enabled = bool(policy.get("enabled", False))
    alpha = _finite_nonnegative(
        policy.get("surplus_to_target_value", 0.25 if enabled else 0.0),
        "production_utility_policy.surplus_to_target_value",
    )
    beta = _finite_nonnegative(
        policy.get("surplus_beyond_target_value", 0.05 if enabled else 0.0),
        "production_utility_policy.surplus_beyond_target_value",
    )
    if alpha + 1e-12 < beta:
        raise ValueError(
            "production_utility_policy requires surplus_to_target_value >= "
            "surplus_beyond_target_value"
        )

    target_raw = policy.get("target_surplus_by_product", {}) or {}
    if not isinstance(target_raw, Mapping):
        raise ValueError(
            "production_utility_policy.target_surplus_by_product must be a mapping"
        )

    demand = {
        str(product): _finite_nonnegative(
            quantity, f"service_demand_by_product[{product!r}]"
        )
        for product, quantity in service_demand_by_product.items()
        if float(quantity) > 0
    }
    target = {
        product: _finite_nonnegative(
            target_raw.get(product, 0.0),
            f"target_surplus_by_product[{product!r}]",
        )
        for product in demand
    }
    unknown_target = {str(product) for product in target_raw} - set(demand)
    if unknown_target:
        raise ValueError(
            "target_surplus_by_product references product(s) without positive "
            "service demand: " + ", ".join(sorted(unknown_target))
        )

    initial_raw = initial_final_inventory_equiv_by_product or {}
    if not isinstance(initial_raw, Mapping):
        raise ValueError("initial_final_inventory_equiv_by_product must be a mapping")
    initial = {
        product: _finite_nonnegative(
            initial_raw.get(product, 0.0),
            f"initial_final_inventory_equiv_by_product[{product!r}]",
        )
        for product in demand
    }
    inventory_expr = _inventory_exprs(
        initial_final_inventory_equiv_expr_by_product, demand
    )
    inventory_ub_raw = initial_final_inventory_equiv_ub_by_product or {}
    if not isinstance(inventory_ub_raw, Mapping):
        raise ValueError(
            "initial_final_inventory_equiv_ub_by_product must be a mapping"
        )
    inventory_expr_ub = {
        product: _finite_nonnegative(
            inventory_ub_raw.get(product, 0.0),
            f"initial_final_inventory_equiv_ub_by_product[{product!r}]",
        )
        for product in demand
    }
    if any(inventory_expr[p] and p not in inventory_ub_raw for p in demand):
        missing = sorted(
            p for p in demand if inventory_expr[p] and p not in inventory_ub_raw
        )
        raise ValueError(
            "inventory expression upper bounds are required for product(s): "
            + ", ".join(missing)
        )

    final_operation_by_product: Dict[str, RouteOperation] = {}
    for op_id, operation in operations.items():
        if not isinstance(operation, RouteOperation) or str(operation.id) != str(op_id):
            raise ValueError(f"operations[{op_id!r}] has invalid identity/type")
        if (
            operation.stage_index == operation.stage_count - 1
            and operation.product in demand
        ):
            if operation.product in final_operation_by_product:
                raise ValueError(
                    f"product {operation.product!r} has multiple Final operations"
                )
            final_operation_by_product[operation.product] = operation

    missing = sorted(set(demand) - set(final_operation_by_product))
    if missing:
        raise ValueError(
            "positive service demand has no Final operation for product(s): "
            + ", ".join(missing)
        )
    if not checkpoint.checkpoints_sec:
        raise ValueError("checkpoint model must contain at least one checkpoint")
    planning_index = len(checkpoint.checkpoints_sec) - 1

    surplus_var: Dict[str, int] = {}
    side_var: Dict[str, int] = {}
    first_band_var: Dict[str, int] = {}
    beyond_band_var: Dict[str, int] = {}
    negative_utility_expr: Dict[int, float] = {}
    planning_balance_expr: Dict[str, Dict[int, float]] = {}

    for product, demand_quantity in demand.items():
        operation = final_operation_by_product[product]
        gamma = _positive(
            operation.batches_per_final_equivalent,
            f"operations[{operation.id!r}].batches_per_final_equivalent",
        )
        slot_ids = joint.slot_ids_by_operation.get(operation.id)
        if slot_ids is None:
            raise ValueError(
                f"joint model has no slots for Final operation {operation.id!r}"
            )

        maximum_usable = initial[product] + inventory_expr_ub[product]
        for slot in slot_ids:
            key = (operation.id, int(slot))
            if key not in quantity_ub_by_slot:
                raise ValueError(f"missing quantity_ub_by_slot for {key}")
            maximum_usable += _finite_nonnegative(
                quantity_ub_by_slot[key], f"quantity_ub_by_slot[{key!r}]"
            ) / gamma
        surplus_ub = max(0.0, maximum_usable - demand_quantity)

        short = checkpoint.shortage.get((product, planning_index))
        if short is None:
            raise ValueError(
                f"checkpoint artifacts missing planning shortage for {product!r}"
            )
        surplus = builder.var(
            f"J_SURPLUS_PLAN[{product}]", 0.0, surplus_ub
        )
        side = builder.var(
            f"J_SERVICE_SURPLUS_SIDE[{product}]", 0.0, 1.0, integer=True
        )
        surplus_var[product] = surplus
        side_var[product] = side

        balance: Dict[int, float] = {short: 1.0, surplus: -1.0}
        for variable, coefficient in inventory_expr[product].items():
            _add(balance, variable, coefficient)
        for slot in slot_ids:
            usable = checkpoint.usable_quantity_by.get(
                (operation.id, int(slot), planning_index)
            )
            if usable is None:
                raise ValueError(
                    f"checkpoint artifacts missing usable planning quantity for "
                    f"{operation.id!r}/{slot}"
                )
            _add(balance, usable, 1.0 / gamma)
        builder.eq(balance, demand_quantity - initial[product])
        planning_balance_expr[product] = balance

        builder.le(
            {short: 1.0, side: demand_quantity}, demand_quantity
        )
        builder.le(
            {surplus: 1.0, side: -surplus_ub}, 0.0
        )

        cap = min(target[product], surplus_ub)
        first = builder.var(
            f"J_SURPLUS_TO_TARGET[{product}]", 0.0, cap
        )
        beyond = builder.var(
            f"J_SURPLUS_BEYOND_TARGET[{product}]", 0.0, surplus_ub
        )
        first_band_var[product] = first
        beyond_band_var[product] = beyond
        builder.eq(
            {first: 1.0, beyond: 1.0, surplus: -1.0}, 0.0
        )

        if enabled:
            if alpha:
                negative_utility_expr[first] = -alpha
            if beta:
                negative_utility_expr[beyond] = -beta
        else:
            builder.eq({first: 1.0}, 0.0)
            builder.eq({beyond: 1.0, surplus: -1.0}, 0.0)

    return JointSurplusMilpArtifacts(
        surplus_var=surplus_var,
        service_surplus_side_var=side_var,
        first_band_var=first_band_var,
        beyond_band_var=beyond_band_var,
        negative_utility_expr=negative_utility_expr,
        planning_balance_expr=planning_balance_expr,
        target_surplus_by_product=target,
        alpha=alpha,
        beta=beta,
    )
