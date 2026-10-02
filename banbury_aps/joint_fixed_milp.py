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
from .v6_slot_identity import resolve_v6_slot_identity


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

    Slot identity is resolved by the shared v6 contract: public v6 ids, legacy route
    ids, or explicit ``operation_id`` + zero-based ``slot_index``.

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
        key = resolve_v6_slot_identity(
            str(job_id), spec, field_prefix="fixed_jobs"
        )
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
