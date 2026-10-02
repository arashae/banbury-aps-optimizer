"""Lot-level material provenance constraints for the target joint-Q scheduler.

The aggregate pool model proves total conservation. This module adds lot-to-lot
allocation and conditional timing: downstream quantity must be fed by real produced or
inventory lots, no source can be consumed twice, and a downstream lot cannot start
before every source from which it draws material is usable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Tuple

from .model_vnext import tight_precedence_big_m


@dataclass(frozen=True)
class ProducedMaterialLot:
    id: str
    compound: str
    quantity_var: int
    quantity_ub: float
    end_var: int
    latest_end_sec: float
    age_after_sec: float = 0.0
    max_age_after_sec: float | None = None
    pool_key: str | None = None


@dataclass(frozen=True)
class InventoryMaterialLot:
    id: str
    compound: str
    quantity: float | None = None
    ready_sec: float = 0.0
    expiry_sec: float | None = None
    pool_key: str | None = None
    quantity_var: int | None = None
    quantity_ub: float | None = None


@dataclass(frozen=True)
class DownstreamMaterialLot:
    id: str
    quantity_var: int
    quantity_ub: float
    start_var: int
    earliest_start_sec: float


@dataclass(frozen=True)
class MaterialRequirement:
    sink_lot_id: str
    upstream_compound: str
    upstream_batches_per_downstream_batch: float
    pool_key: str | None = None


@dataclass(frozen=True)
class MaterialProvenanceArtifacts:
    produced_flow_var: Dict[Tuple[str, str, str], int]
    produced_link_var: Dict[Tuple[str, str, str], int]
    inventory_flow_var: Dict[Tuple[str, str, str], int]
    inventory_link_var: Dict[Tuple[str, str, str], int]
    requirement_expr: Dict[Tuple[str, str], Dict[int, float]]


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


def _normalized_pool(compound: str, pool_key: str | None) -> str:
    return str(pool_key) if pool_key is not None else str(compound)


def _inventory_capacity(lot: InventoryMaterialLot, field: str) -> tuple[float, int | None]:
    """Return finite source upper bound and optional endogenous capacity variable."""
    if lot.quantity_var is None:
        if lot.quantity is None:
            raise ValueError(
                f"{field} must provide quantity or quantity_var + quantity_ub"
            )
        return _finite_nonnegative(lot.quantity, f"{field}.quantity"), None

    if lot.quantity is not None and abs(
        _finite_nonnegative(lot.quantity, f"{field}.quantity")
    ) > 1e-12:
        raise ValueError(
            f"{field} cannot provide positive constant quantity together with quantity_var"
        )
    if lot.quantity_ub is None:
        raise ValueError(f"{field}.quantity_ub is required with quantity_var")
    capacity = _finite_nonnegative(lot.quantity_ub, f"{field}.quantity_ub")
    return capacity, int(lot.quantity_var)


def add_material_provenance_model(
    *,
    builder: Any,
    produced_lots: Mapping[str, ProducedMaterialLot],
    inventory_lots: Mapping[str, InventoryMaterialLot],
    downstream_lots: Mapping[str, DownstreamMaterialLot],
    requirements: Sequence[MaterialRequirement],
) -> MaterialProvenanceArtifacts:
    """Add F/G provenance, source capacity and conditional material precedence.

    A requirement is keyed by ``(sink lot, upstream compound/pool)``. All produced
    and initial-inventory lots with matching compound and ``pool_key`` are eligible.

    Produced source capacity::

        sum F[source,*] <= Q_source

    Constant inventory source capacity::

        sum F[inventory,*] <= inventory_qty

    Endogenous inventory source capacity::

        sum F[inventory,*] <= inventory_qty_var

    The variable form is useful when an opening physical pool is split elsewhere in
    the same MILP—for example between Final customer-service allocation and residual
    upstream material availability.

    Link activation is ``F <= U*G``. If a produced-source link is active, downstream
    start must follow ``source_end + source_age``; for opening inventory it must follow
    ``ready_sec``.
    """
    for name, raw in (
        ("produced_lots", produced_lots),
        ("inventory_lots", inventory_lots),
        ("downstream_lots", downstream_lots),
    ):
        if not isinstance(raw, Mapping):
            raise ValueError(f"{name} must be a mapping")

    inventory_capacity: Dict[str, float] = {}
    inventory_capacity_var: Dict[str, int | None] = {}

    for key, lot in produced_lots.items():
        if not isinstance(lot, ProducedMaterialLot) or str(lot.id) != str(key):
            raise ValueError(f"produced_lots[{key!r}] has invalid identity/type")
        _finite_nonnegative(lot.quantity_ub, f"produced_lots[{key!r}].quantity_ub")
        _finite_nonnegative(lot.latest_end_sec, f"produced_lots[{key!r}].latest_end_sec")
        _finite_nonnegative(lot.age_after_sec, f"produced_lots[{key!r}].age_after_sec")

    for key, lot in inventory_lots.items():
        if not isinstance(lot, InventoryMaterialLot) or str(lot.id) != str(key):
            raise ValueError(f"inventory_lots[{key!r}] has invalid identity/type")
        capacity, capacity_var = _inventory_capacity(
            lot, f"inventory_lots[{key!r}]"
        )
        inventory_capacity[key] = capacity
        inventory_capacity_var[key] = capacity_var
        _finite_nonnegative(lot.ready_sec, f"inventory_lots[{key!r}].ready_sec")

    for key, lot in downstream_lots.items():
        if not isinstance(lot, DownstreamMaterialLot) or str(lot.id) != str(key):
            raise ValueError(f"downstream_lots[{key!r}] has invalid identity/type")
        _finite_nonnegative(lot.quantity_ub, f"downstream_lots[{key!r}].quantity_ub")
        _finite_nonnegative(
            lot.earliest_start_sec, f"downstream_lots[{key!r}].earliest_start_sec"
        )

    requirement_by_key: Dict[Tuple[str, str], MaterialRequirement] = {}
    for index, requirement in enumerate(requirements):
        if not isinstance(requirement, MaterialRequirement):
            raise ValueError(f"requirements[{index}] must be a MaterialRequirement")
        sink_id = str(requirement.sink_lot_id)
        if sink_id not in downstream_lots:
            raise ValueError(f"requirement references unknown sink lot {sink_id!r}")
        compound = str(requirement.upstream_compound)
        pool = _normalized_pool(compound, requirement.pool_key)
        key = (sink_id, pool)
        if key in requirement_by_key:
            raise ValueError(
                f"duplicate material requirement for sink/pool {key}; aggregate its coefficient explicitly"
            )
        _positive(
            requirement.upstream_batches_per_downstream_batch,
            f"requirements[{index}].upstream_batches_per_downstream_batch",
        )
        requirement_by_key[key] = requirement

    produced_flow: Dict[Tuple[str, str, str], int] = {}
    produced_link: Dict[Tuple[str, str, str], int] = {}
    inventory_flow: Dict[Tuple[str, str, str], int] = {}
    inventory_link: Dict[Tuple[str, str, str], int] = {}
    requirement_expr: Dict[Tuple[str, str], Dict[int, float]] = {}
    produced_outgoing: Dict[str, Dict[int, float]] = {
        source_id: {} for source_id in produced_lots
    }
    inventory_outgoing: Dict[str, Dict[int, float]] = {
        source_id: {} for source_id in inventory_lots
    }

    for req_index, ((sink_id, pool), requirement) in enumerate(requirement_by_key.items()):
        sink = downstream_lots[sink_id]
        coefficient = _positive(
            requirement.upstream_batches_per_downstream_batch,
            f"requirement[{req_index}].coefficient",
        )
        required_ub = coefficient * _finite_nonnegative(
            sink.quantity_ub, f"downstream_lots[{sink_id!r}].quantity_ub"
        )
        expression: Dict[int, float] = {sink.quantity_var: -coefficient}
        eligible_positive_capacity = 0

        for source_id, source in produced_lots.items():
            source_pool = _normalized_pool(source.compound, source.pool_key)
            if (
                str(source.compound) != str(requirement.upstream_compound)
                or source_pool != pool
            ):
                continue
            flow_ub = min(
                _finite_nonnegative(
                    source.quantity_ub, f"produced_lots[{source_id!r}].quantity_ub"
                ),
                required_ub,
            )
            if flow_ub <= 1e-12:
                continue
            eligible_positive_capacity += 1
            key = (source_id, sink_id, pool)
            flow = builder.var(f"Fprod[{source_id}->{sink_id},{pool}]", 0.0, flow_ub)
            link = builder.var(
                f"Gprod[{source_id}->{sink_id},{pool}]", 0.0, 1.0, integer=True
            )
            produced_flow[key] = flow
            produced_link[key] = link
            builder.le({flow: 1.0, link: -flow_ub}, 0.0)
            expression[flow] = expression.get(flow, 0.0) + 1.0
            produced_outgoing[source_id][flow] = 1.0

            big_m = tight_precedence_big_m(
                upstream_latest_end=float(source.latest_end_sec),
                downstream_earliest_start=float(sink.earliest_start_sec),
                lag_sec=float(source.age_after_sec),
            )
            builder.ge(
                {
                    sink.start_var: 1.0,
                    source.end_var: -1.0,
                    link: -big_m,
                },
                float(source.age_after_sec) - big_m,
            )
            if source.max_age_after_sec is not None:
                max_age = _finite_nonnegative(
                    source.max_age_after_sec,
                    f"produced_lots[{source_id!r}].max_age_after_sec",
                )
                if max_age > 0:
                    big_m_max = max(1.0, float(source.latest_end_sec) + max_age)
                    builder.le(
                        {
                            sink.start_var: 1.0,
                            source.end_var: -1.0,
                            link: big_m_max,
                        },
                        max_age + big_m_max,
                    )

        for source_id, source in inventory_lots.items():
            source_pool = _normalized_pool(source.compound, source.pool_key)
            if (
                str(source.compound) != str(requirement.upstream_compound)
                or source_pool != pool
            ):
                continue
            flow_ub = min(inventory_capacity[source_id], required_ub)
            if flow_ub <= 1e-12:
                continue
            eligible_positive_capacity += 1
            key = (source_id, sink_id, pool)
            flow = builder.var(f"Finv[{source_id}->{sink_id},{pool}]", 0.0, flow_ub)
            link = builder.var(
                f"Ginv[{source_id}->{sink_id},{pool}]", 0.0, 1.0, integer=True
            )
            inventory_flow[key] = flow
            inventory_link[key] = link
            builder.le({flow: 1.0, link: -flow_ub}, 0.0)
            expression[flow] = expression.get(flow, 0.0) + 1.0
            inventory_outgoing[source_id][flow] = 1.0

            ready = _finite_nonnegative(
                source.ready_sec, f"inventory_lots[{source_id!r}].ready_sec"
            )
            earliest = _finite_nonnegative(
                sink.earliest_start_sec,
                f"downstream_lots[{sink_id!r}].earliest_start_sec",
            )
            big_m = max(0.0, ready - earliest)
            builder.ge(
                {sink.start_var: 1.0, link: -big_m},
                ready - big_m,
            )
            if source.expiry_sec is not None:
                expiry = _finite_nonnegative(
                    source.expiry_sec,
                    f"inventory_lots[{source_id!r}].expiry_sec",
                )
                if expiry > 0:
                    big_m_exp = max(1.0, expiry)
                    builder.le(
                        {
                            sink.start_var: 1.0,
                            link: big_m_exp,
                        },
                        expiry + big_m_exp,
                    )

        if eligible_positive_capacity == 0 and required_ub > 1e-12:
            raise ValueError(
                f"no positive-capacity material source exists for sink {sink_id!r}, "
                f"compound {requirement.upstream_compound!r}, pool {pool!r}"
            )

        builder.eq(expression, 0.0)
        requirement_expr[sink_id, pool] = expression

    for source_id, source in produced_lots.items():
        expression = dict(produced_outgoing[source_id])
        expression[source.quantity_var] = expression.get(source.quantity_var, 0.0) - 1.0
        builder.le(expression, 0.0)

    for source_id, source in inventory_lots.items():
        outgoing = dict(inventory_outgoing[source_id])
        if not outgoing:
            continue
        capacity_var = inventory_capacity_var[source_id]
        if capacity_var is None:
            builder.le(outgoing, inventory_capacity[source_id])
        else:
            outgoing[capacity_var] = outgoing.get(capacity_var, 0.0) - 1.0
            builder.le(outgoing, 0.0)

    return MaterialProvenanceArtifacts(
        produced_flow_var=produced_flow,
        produced_link_var=produced_link,
        inventory_flow_var=inventory_flow,
        inventory_link_var=inventory_link,
        requirement_expr=requirement_expr,
    )
