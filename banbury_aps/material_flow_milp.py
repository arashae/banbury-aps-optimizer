"""Reusable endogenous material-flow block for the target joint-Q formulation.

This module links route-operation production quantities to physical predecessor
requirements and one fungible inventory pool per compound. Initial supply may be a
constant or an externally-owned decision variable, which lets Final-service allocation
and upstream material consumption share one physical opening inventory pool.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Tuple

from .model_vnext import RouteArc, RouteOperation


@dataclass(frozen=True)
class MaterialFlowArtifacts:
    flow_var: Dict[Tuple[str, str], int]
    ending_inventory_var: Dict[str, int]
    consumption_expr_by_compound: Dict[str, Dict[int, float]]
    production_expr_by_compound: Dict[str, Dict[int, float]]
    pool_initial_inventory: Dict[str, float]
    pool_initial_inventory_var: Dict[str, int]
    pool_initial_inventory_ub: Dict[str, float]
    pool_external_supply: Dict[str, float]
    pool_min_ending_inventory: Dict[str, float]


def _finite_nonnegative(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a finite non-negative number")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError(f"{field} must be a finite non-negative number")
    return parsed


def _positive(value: Any, field: str) -> float:
    parsed = _finite_nonnegative(value, field)
    if parsed <= 0:
        raise ValueError(f"{field} must be > 0")
    return parsed


def _add(expr: Dict[int, float], variable: int, coefficient: float) -> None:
    if abs(float(coefficient)) <= 1e-15:
        return
    expr[int(variable)] = expr.get(int(variable), 0.0) + float(coefficient)


def add_material_flow_model(
    *,
    builder: Any,
    operations: Mapping[str, RouteOperation],
    arcs: Sequence[RouteArc],
    production_var: Mapping[str, int],
    production_ub: Mapping[str, float],
    initial_inventory_by_compound: Mapping[str, float] | None = None,
    initial_inventory_var_by_compound: Mapping[str, int] | None = None,
    initial_inventory_ub_by_compound: Mapping[str, float] | None = None,
    minimum_ending_inventory_by_compound: Mapping[str, float] | None = None,
    external_supply_by_compound: Mapping[str, float] | None = None,
) -> MaterialFlowArtifacts:
    """Link route quantities to predecessor requirements and exact shared pools.

    For each arc ``u -> v``::

        F_uv = a_uv * Q_v

    For each compound pool with constant opening stock::

        I_end + consumption - production = I_initial + external_supply

    A compound can instead receive opening stock from an externally-owned decision
    variable ``I_initial_var[c]`` with an explicit finite upper bound::

        I_end + consumption - production - I_initial_var = external_supply

    The variable mode is intended for coupled allocation problems. For example, if
    opening stock ``c`` may either satisfy Final customer service or feed another
    route, a separate allocation block can enforce::

        service_allocation[c] + I_initial_var[c] = physical_opening_stock[c]

    and this material block then consumes only the residual decision quantity.

    A compound may use either constant initial inventory or variable initial inventory,
    not both. This block still does not establish lot-level temporal provenance; that
    remains the responsibility of :mod:`material_provenance_milp`.
    """
    if not isinstance(operations, Mapping):
        raise ValueError("operations must be a mapping")
    if not isinstance(production_var, Mapping):
        raise ValueError("production_var must be a mapping")
    if not isinstance(production_ub, Mapping):
        raise ValueError("production_ub must be a mapping")

    initial_raw = initial_inventory_by_compound or {}
    initial_var_raw = initial_inventory_var_by_compound or {}
    initial_var_ub_raw = initial_inventory_ub_by_compound or {}
    ending_raw = minimum_ending_inventory_by_compound or {}
    external_raw = external_supply_by_compound or {}
    for name, raw in (
        ("initial_inventory_by_compound", initial_raw),
        ("initial_inventory_var_by_compound", initial_var_raw),
        ("initial_inventory_ub_by_compound", initial_var_ub_raw),
        ("minimum_ending_inventory_by_compound", ending_raw),
        ("external_supply_by_compound", external_raw),
    ):
        if not isinstance(raw, Mapping):
            raise ValueError(f"{name} must be a mapping")

    variable_without_ub = set(map(str, initial_var_raw)) - set(
        map(str, initial_var_ub_raw)
    )
    if variable_without_ub:
        raise ValueError(
            "initial_inventory_var_by_compound requires a finite upper bound for: "
            + ", ".join(sorted(variable_without_ub))
        )

    overlap = set(map(str, initial_raw)) & set(map(str, initial_var_raw))
    if overlap:
        raise ValueError(
            "a compound cannot use both constant and variable initial inventory: "
            + ", ".join(sorted(overlap))
        )

    operation_ids = set(operations)
    for key, operation in operations.items():
        if not isinstance(operation, RouteOperation):
            raise ValueError(f"operations[{key!r}] must be a RouteOperation")
        if str(operation.id) != str(key):
            raise ValueError(
                f"operation mapping key {key!r} does not match operation.id {operation.id!r}"
            )

    if set(production_var) != operation_ids:
        missing = sorted(operation_ids - set(production_var))
        extra = sorted(set(production_var) - operation_ids)
        raise ValueError(
            f"production_var keys must match operations; missing={missing}, extra={extra}"
        )
    if set(production_ub) != operation_ids:
        missing = sorted(operation_ids - set(production_ub))
        extra = sorted(set(production_ub) - operation_ids)
        raise ValueError(
            f"production_ub keys must match operations; missing={missing}, extra={extra}"
        )

    compounds = {str(op.compound) for op in operations.values()}
    supplied_compounds = (
        {str(key) for key in initial_raw}
        | {str(key) for key in initial_var_raw}
        | {str(key) for key in initial_var_ub_raw}
        | {str(key) for key in ending_raw}
        | {str(key) for key in external_raw}
    )
    unknown = supplied_compounds - compounds
    if unknown:
        raise ValueError(
            "material pool data references compound(s) absent from operations: "
            + ", ".join(sorted(unknown))
        )

    validated_ub = {
        op_id: _finite_nonnegative(
            production_ub[op_id], f"production_ub[{op_id!r}]"
        )
        for op_id in operations
    }
    initial = {
        compound: _finite_nonnegative(
            initial_raw.get(compound, 0.0),
            f"initial_inventory_by_compound[{compound!r}]",
        )
        for compound in compounds
    }
    initial_var: Dict[str, int] = {
        str(compound): int(variable)
        for compound, variable in initial_var_raw.items()
    }
    initial_var_ub = {
        compound: _finite_nonnegative(
            initial_var_ub_raw.get(compound, 0.0),
            f"initial_inventory_ub_by_compound[{compound!r}]",
        )
        for compound in initial_var
    }
    minimum_ending = {
        compound: _finite_nonnegative(
            ending_raw.get(compound, 0.0),
            f"minimum_ending_inventory_by_compound[{compound!r}]",
        )
        for compound in compounds
    }
    external = {
        compound: _finite_nonnegative(
            external_raw.get(compound, 0.0),
            f"external_supply_by_compound[{compound!r}]",
        )
        for compound in compounds
    }

    production_expr: Dict[str, Dict[int, float]] = {
        compound: {} for compound in compounds
    }
    production_capacity_by_compound = {compound: 0.0 for compound in compounds}
    for op_id, operation in operations.items():
        compound = str(operation.compound)
        _add(production_expr[compound], production_var[op_id], 1.0)
        production_capacity_by_compound[compound] += validated_ub[op_id]

    consumption_expr: Dict[str, Dict[int, float]] = {
        compound: {} for compound in compounds
    }
    flow_var: Dict[Tuple[str, str], int] = {}
    seen_arcs = set()
    for index, arc in enumerate(arcs):
        if not isinstance(arc, RouteArc):
            raise ValueError(f"arcs[{index}] must be a RouteArc")
        key = (str(arc.upstream), str(arc.downstream))
        if key in seen_arcs:
            raise ValueError(f"duplicate route arc {key}")
        seen_arcs.add(key)
        if key[0] not in operations or key[1] not in operations:
            raise ValueError(f"route arc {key} references unknown operation")
        coefficient = _positive(
            arc.upstream_batches_per_downstream_batch,
            f"arcs[{index}].upstream_batches_per_downstream_batch",
        )
        downstream_ub = validated_ub[key[1]]
        variable = builder.var(
            f"flow[{key[0]}->{key[1]}]",
            0.0,
            coefficient * downstream_ub,
        )
        flow_var[key] = variable
        builder.eq(
            {
                variable: 1.0,
                production_var[key[1]]: -coefficient,
            },
            0.0,
        )
        upstream_compound = str(operations[key[0]].compound)
        _add(consumption_expr[upstream_compound], variable, 1.0)

    ending_inventory_var: Dict[str, int] = {}
    for compound in sorted(compounds):
        opening_capacity = (
            initial_var_ub[compound]
            if compound in initial_var
            else initial[compound]
        )
        maximum_ending = (
            opening_capacity
            + external[compound]
            + production_capacity_by_compound[compound]
        )
        if minimum_ending[compound] > maximum_ending + 1e-12:
            raise ValueError(
                f"minimum ending inventory for {compound!r} exceeds maximum possible supply"
            )
        ending = builder.var(
            f"ending_inventory[{compound}]",
            minimum_ending[compound],
            maximum_ending,
        )
        ending_inventory_var[compound] = ending

        expression: Dict[int, float] = {ending: 1.0}
        for variable, coefficient in consumption_expr[compound].items():
            _add(expression, variable, coefficient)
        for variable, coefficient in production_expr[compound].items():
            _add(expression, variable, -coefficient)

        if compound in initial_var:
            _add(expression, initial_var[compound], -1.0)
            builder.eq(expression, external[compound])
        else:
            builder.eq(expression, initial[compound] + external[compound])

    return MaterialFlowArtifacts(
        flow_var=flow_var,
        ending_inventory_var=ending_inventory_var,
        consumption_expr_by_compound=consumption_expr,
        production_expr_by_compound=production_expr,
        pool_initial_inventory=initial,
        pool_initial_inventory_var=initial_var,
        pool_initial_inventory_ub=initial_var_ub,
        pool_external_supply=external,
        pool_min_ending_inventory=minimum_ending,
    )
