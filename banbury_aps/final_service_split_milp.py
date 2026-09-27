"""Split produced Final quantity between customer service and upstream material use.

A physical compound can be the Final stage of one product route and an upstream input
of another. In that case the same produced batch must not receive customer-service
credit while also being consumed by the other route. This block creates the service
side of that split and binds it to lot-level provenance outflow.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Tuple

from .joint_quantity_milp import JointQuantityArtifacts
from .material_provenance_milp import MaterialProvenanceArtifacts
from .model_vnext import RouteOperation, is_final_operation


@dataclass(frozen=True)
class FinalServiceSplitArtifacts:
    service_quantity_var: Dict[Tuple[str, int], int]
    service_quantity_ub: Dict[Tuple[str, int], float]
    shared_material_slots: Tuple[Tuple[str, int], ...]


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


def add_final_service_split_model(
    *,
    builder: Any,
    joint: JointQuantityArtifacts,
    operations: Mapping[str, RouteOperation],
    material_consumed_compounds: Sequence[str],
    quantity_ub_by_slot: Mapping[Tuple[str, int], float],
) -> FinalServiceSplitArtifacts:
    """Create service-credit quantity for every Final priority slot.

    For ordinary Final compounds that are never consumed as upstream material::

        Q_service[r,k] = Q_total[r,k]

    For a Final compound that is also used as route material::

        0 <= Q_service[r,k] <= Q_total[r,k]

    The latter inequality is completed by
    :func:`bind_final_service_to_material_outflow` after provenance variables exist.
    """
    if not isinstance(joint, JointQuantityArtifacts):
        raise ValueError("joint must be JointQuantityArtifacts")
    if not isinstance(operations, Mapping):
        raise ValueError("operations must be a mapping")
    if not isinstance(quantity_ub_by_slot, Mapping):
        raise ValueError("quantity_ub_by_slot must be a mapping")

    material_compounds = {str(value) for value in material_consumed_compounds}
    service_var: Dict[Tuple[str, int], int] = {}
    service_ub: Dict[Tuple[str, int], float] = {}
    shared: list[Tuple[str, int]] = []

    for op_id, operation in operations.items():
        if not isinstance(operation, RouteOperation) or str(operation.id) != str(op_id):
            raise ValueError(f"operations[{op_id!r}] has invalid identity/type")
        if not is_final_operation(operation):
            continue
        slots = joint.slot_ids_by_operation.get(op_id)
        if slots is None:
            raise ValueError(f"joint model has no slots for Final operation {op_id!r}")

        for slot in slots:
            key = (op_id, int(slot))
            quantity = joint.q_total_var.get(key)
            if quantity is None:
                raise ValueError(f"joint artifacts missing quantity for Final slot {key}")
            if key not in quantity_ub_by_slot:
                raise ValueError(f"missing quantity_ub_by_slot for Final slot {key}")
            upper = _finite_nonnegative(
                quantity_ub_by_slot[key], f"quantity_ub_by_slot[{key!r}]"
            )
            service = builder.var(
                f"FINAL_SERVICE_Q[{op_id},{slot}]",
                0.0,
                upper,
                integer=True,
            )
            service_var[key] = service
            service_ub[key] = upper
            builder.le({service: 1.0, quantity: -1.0}, 0.0)

            if str(operation.compound) in material_compounds:
                shared.append(key)
            else:
                builder.eq({service: 1.0, quantity: -1.0}, 0.0)

    return FinalServiceSplitArtifacts(
        service_quantity_var=service_var,
        service_quantity_ub=service_ub,
        shared_material_slots=tuple(shared),
    )


def bind_final_service_to_material_outflow(
    *,
    builder: Any,
    split: FinalServiceSplitArtifacts,
    joint: JointQuantityArtifacts,
    provenance: MaterialProvenanceArtifacts,
    produced_lot_id_by_slot: Mapping[Tuple[str, int], str],
) -> None:
    """Prevent one produced Final batch from serving customers and material jointly.

    For every Final slot whose compound is also a material pool::

        Q_service[r,k]
        + sum_{sink,pool} Fprod[lot(r,k), sink, pool]
        <= Q_total[r,k]

    Any remainder is ordinary physical ending inventory in the aggregate pool model.
    """
    if not isinstance(split, FinalServiceSplitArtifacts):
        raise ValueError("split must be FinalServiceSplitArtifacts")
    if not isinstance(joint, JointQuantityArtifacts):
        raise ValueError("joint must be JointQuantityArtifacts")
    if not isinstance(provenance, MaterialProvenanceArtifacts):
        raise ValueError("provenance must be MaterialProvenanceArtifacts")
    if not isinstance(produced_lot_id_by_slot, Mapping):
        raise ValueError("produced_lot_id_by_slot must be a mapping")

    outgoing_by_source: Dict[str, Dict[int, float]] = {}
    for (source_id, _sink_id, _pool), variable in provenance.produced_flow_var.items():
        outgoing_by_source.setdefault(str(source_id), {})[int(variable)] = 1.0

    for key in split.shared_material_slots:
        if key not in produced_lot_id_by_slot:
            raise ValueError(f"missing produced lot identity for shared Final slot {key}")
        source_id = str(produced_lot_id_by_slot[key])
        expression: Dict[int, float] = {
            split.service_quantity_var[key]: 1.0,
            joint.q_total_var[key]: -1.0,
        }
        for variable, coefficient in outgoing_by_source.get(source_id, {}).items():
            expression[variable] = expression.get(variable, 0.0) + coefficient
        builder.le(expression, 0.0)
