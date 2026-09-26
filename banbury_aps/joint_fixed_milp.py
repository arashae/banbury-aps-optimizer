"""Hard fixed-slot constraints for exact-v6 replanning.

The generated-job solvers can freeze named jobs directly. Joint-Q uses endogenous
priority slots, so v6 needs an explicit slot identity contract before freeze/replan
state can be made hard without silently targeting the wrong priority.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Tuple

from .joint_quantity_milp import JointQuantityArtifacts


@dataclass(frozen=True)
class JointFixedMilpArtifacts:
    fixed_by_slot: Dict[Tuple[str, int], Dict[str, Any]]


def _finite(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be finite")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field} must be finite")
    return parsed


def _legacy_route_slot(job_id: str) -> tuple[str, int] | None:
    """Map legacy ``product__Sx__compound__Ly`` ids to one v6 route slot.

    This intentionally accepts route jobs only. ``DIRECT__`` and ``REWORK__`` remain
    outside exact-v6 until their service semantics are reviewed and implemented.
    """
    if job_id.startswith("DIRECT__") or job_id.startswith("REWORK__"):
        return None
    if "__L" not in job_id:
        return None
    head, raw_lot = job_id.rsplit("__L", 1)
    if not raw_lot.isdigit() or int(raw_lot) <= 0 or "__" not in head:
        return None
    route_prefix, compound = head.rsplit("__", 1)
    if "__S" not in route_prefix or not compound:
        return None
    product, raw_stage = route_prefix.rsplit("__S", 1)
    if not product or not raw_stage.isdigit() or int(raw_stage) <= 0:
        return None
    operation_id = f"{product}::S{int(raw_stage)}::{compound}"
    return operation_id, int(raw_lot) - 1


def _parse_slot(job_id: str, spec: Mapping[str, Any]) -> tuple[str, int]:
    if "operation_id" in spec or "slot_index" in spec:
        if "operation_id" not in spec or "slot_index" not in spec:
            raise ValueError(
                f"fixed row {job_id!r} must provide operation_id and slot_index together"
            )
        op_id = str(spec["operation_id"])
        slot_value = _finite(spec["slot_index"], f"fixed_jobs[{job_id!r}].slot_index")
        if slot_value < 0 or abs(slot_value - round(slot_value)) > 1e-9:
            raise ValueError("slot_index must be a non-negative integer")
        return op_id, int(round(slot_value))

    if job_id.startswith("V6__") and "__K" in job_id:
        body = job_id[len("V6__"):]
        op_id, raw_slot = body.rsplit("__K", 1)
        if not op_id or not raw_slot.isdigit() or int(raw_slot) <= 0:
            raise ValueError(f"invalid exact_v6 fixed job id {job_id!r}")
        return op_id, int(raw_slot) - 1

    legacy = _legacy_route_slot(job_id)
    if legacy is not None:
        return legacy

    raise ValueError(
        "exact_v6 fixed_jobs must use V6__<operation_id>__K<n>, a legacy route id "
        "<product>__S<n>__<compound>__L<n>, or explicit operation_id + slot_index; "
        f"cannot resolve {job_id!r}"
    )


def add_joint_fixed_slot_model(
    *,
    builder: Any,
    joint: JointQuantityArtifacts,
    fixed_jobs: Mapping[str, Mapping[str, Any]] | None,
) -> JointFixedMilpArtifacts:
    """Force selected v6 priority slots to the supplied operational state.

    Supported hard fields are:

    - presence (always forced active for every fixed row),
    - ``machine``,
    - ``start_sec``,
    - ``qty_batches`` (``qty`` is accepted as an alias).

    End time remains implied by the native joint-Q duration equation, so fixed
    quantity/machine/start cannot create an inconsistent second duration definition.
    """
    if not isinstance(joint, JointQuantityArtifacts):
        raise ValueError("joint must be JointQuantityArtifacts")
    raw = fixed_jobs or {}
    if not isinstance(raw, Mapping):
        raise ValueError("fixed_jobs must be a mapping")

    fixed_by_slot: Dict[Tuple[str, int], Dict[str, Any]] = {}
    known_slots = set(joint.y_var)
    for job_id, raw_spec in raw.items():
        if not isinstance(raw_spec, Mapping):
            raise ValueError(f"fixed_jobs[{job_id!r}] must be a mapping")
        spec = dict(raw_spec)
        key = _parse_slot(str(job_id), spec)
        if key not in known_slots:
            raise ValueError(
                f"fixed row {job_id!r} resolves to unknown exact_v6 slot {key!r}"
            )
        if key in fixed_by_slot:
            raise ValueError(f"multiple fixed rows target exact_v6 slot {key!r}")
        fixed_by_slot[key] = spec

        op_id, slot = key
        builder.eq({joint.y_var[key]: 1.0}, 1.0)

        if "machine" in spec:
            machine = str(spec["machine"])
            variable = joint.x_var.get((op_id, slot, machine))
            if variable is None:
                raise ValueError(
                    f"fixed slot {key!r} requests unavailable machine {machine!r}"
                )
            builder.eq({variable: 1.0}, 1.0)

        if "start_sec" in spec:
            start = _finite(spec["start_sec"], f"fixed_jobs[{job_id!r}].start_sec")
            if start < 0:
                raise ValueError("fixed start_sec cannot be negative")
            builder.eq({joint.start_var[key]: 1.0}, start)

        quantity_raw = spec.get("qty_batches", spec.get("qty"))
        if quantity_raw is not None:
            quantity = _finite(quantity_raw, f"fixed_jobs[{job_id!r}].qty_batches")
            if quantity <= 0 or abs(quantity - round(quantity)) > 1e-9:
                raise ValueError("fixed qty_batches must be a positive integer")
            builder.eq({joint.q_total_var[key]: 1.0}, float(round(quantity)))

    return JointFixedMilpArtifacts(fixed_by_slot=fixed_by_slot)
