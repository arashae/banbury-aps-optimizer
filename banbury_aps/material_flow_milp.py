"""Reusable material-flow block for the target joint-Q formulation.

This module does not schedule jobs. It links route-operation production quantities to
physical predecessor consumption and one fungible inventory pool per compound, so a
future scheduling MILP can optimize shared intermediate inventory endogenously instead
of allocating it in preprocessing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Tuple

from .model_vnext import RouteArc, RouteOperation


@dataclass(frozen=True)
class MaterialFlowArtifacts:
    flow_var: Dict[Tuple[str, str], int]
    consumption_expr_by_compound: Dict[str, Dict[int, float]]
    production_expr_by_compound: Dict[str, Dict[int, float]]
    pool_initial_inventory: Dict[str, float]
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
    minimum_ending_inventory_by_compound: Mapping[str, float] | None = None,
    external_supply_by_compound: Mapping[str, float] | None = None,
) -> MaterialFlowArtifacts:
    """Link route quantities to predecessor consumption and shared compound pools.

    Definitions
    -----------
    ``Q_r``
        Physical batches produced for route-operation ``r``. The variable itself is
        supplied by the caller because the future joint scheduler owns assignment,
        lot/priority and timing decisions.

    ``F_uv``
        Physical *upstream-compound* batches consumed by downstream operation ``v``
        on route arc ``u -> v``.

    For every arc::

        F_uv = a_uv * Q_v

    where ``a_uv`` is upstream physical batches per downstream physical batch.

    For every fungible compound pool ``c``::

        sum_{arcs with upstream compound c} F_uv + ending_floor_c
            <= initial_inventory_c + external_supply_c
               + sum_{operations producing c} Q_r

    Production from any route-operation carrying the same compound can therefore
    serve any downstream route that consumes that compound. Inventory is credited
    exactly once at the compound pool, avoiding per-route double counting.

    This block deliberately does not constrain Final demand/service and does not
    decide whether cross-product sharing of a same-code compound is plant-approved;
    callers must only pool compounds that are physically fungible under the master
    data contract.
    """
    initial_raw = initial_inventory_by_compound or {}
    ending_raw = minimum_ending_inventory_by_compound or {}
    external_raw = external_supply_by_compound or {}
    for name, raw in (
        ("initial_inventory_by_compound", initial_raw),
        ("minimum_ending_inventory_by_compound", ending_raw),
        ("external_supply_by_compound", external_raw),
    ):
        if not isinstance(raw, Mapping):
            raise ValueError(f"{name} must be a mapping")

    operation_ids = set(operations)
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
    supplied_compounds = {
        *(str(key) for key in initial_raw),
        *(str(key) for key in ending_raw),
        *(str(key) for key in external_raw),
    }
    unknown = supplied_compounds - compounds
    if unknown:
        raise ValueError(
            "material pool data references compound(s) absent from operations: "
            + ", ".join(sorted(unknown))
        )

    validated_ub = {
        op_id: _finite_nonnegative(production_ub[op_id], f"production_ub[{op_id!r}]")
        for op_id in operations
    }
    initial = {
        compound: _finite_nonnegative(
            initial_raw.get(compound, 0.0),
            f"initial_inventory_by_compound[{compound!r}]",
        )
        for compound in compounds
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
    for op_id, operation in operations.items():
        _add(production_expr[str(operation.compound)], production_var[op_id], 1.0)

    consumption_expr: Dict[str, Dict[int, float]] = {
        compound: {} for compound in compounds
    }
    flow_var: Dict[Tuple[str, str], int] = {}
    seen_arcs = set()
    for index, arc in enumerate(arcs):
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
        # Exact route consumption requirement for every produced downstream batch.
        builder.eq(
            {
                variable: 1.0,
                production_var[key[1]]: -coefficient,
            },
            0.0,
        )
        upstream_compound = str(operations[key[0]].compound)
        _add(consumption_expr[upstream_compound], variable, 1.0)

    # One shared balance per physical compound. Write it as
    # consumption - production <= initial + external - ending_floor.
    for compound in sorted(compounds):
        expression: Dict[int, float] = {}
        for variable, coefficient in consumption_expr[compound].items():
            _add(expression, variable, coefficient)
        for variable, coefficient in production_expr[compound].items():
            _add(expression, variable, -coefficient)
        rhs = (
            initial[compound]
            + external[compound]
            - minimum_ending[compound]
        )
        builder.le(expression, rhs)

    return MaterialFlowArtifacts(
        flow_var=flow_var,
        consumption_expr_by_compound=consumption_expr,
        production_expr_by_compound=production_expr,
        pool_initial_inventory=initial,
        pool_min_ending_inventory=minimum_ending,
    )
