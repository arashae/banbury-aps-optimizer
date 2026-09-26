"""Canonical identity mapping for exact-v6 priority slots.

Joint-Q priority slots are endogenous, while existing replanning/baseline files may
refer either to v6 output ids or to legacy generated route-job ids.  Keep that mapping
in one place so hard fixing and stability objectives cannot drift apart.
"""

from __future__ import annotations

import math
from typing import Any, Mapping


def _finite_slot(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a non-negative integer")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if (
        not math.isfinite(parsed)
        or parsed < 0
        or abs(parsed - round(parsed)) > 1e-9
    ):
        raise ValueError(f"{field} must be a non-negative integer")
    return int(round(parsed))


def parse_v6_job_id(job_id: str) -> tuple[str, int] | None:
    """Parse ``V6__<operation_id>__K<n>`` into zero-based slot identity."""
    value = str(job_id)
    if not value.startswith("V6__") or "__K" not in value:
        return None
    body = value[len("V6__"):]
    operation_id, raw_slot = body.rsplit("__K", 1)
    if not operation_id or not raw_slot.isdigit() or int(raw_slot) <= 0:
        return None
    return operation_id, int(raw_slot) - 1


def parse_legacy_route_job_id(job_id: str) -> tuple[str, int] | None:
    """Map ``product__Sx__compound__Ly`` to v6 operation/slot identity.

    ``DIRECT__`` and ``REWORK__`` deliberately return ``None`` because exact-v6 still
    has no reviewed customer-service/checkpoint contract for those operation classes.
    """
    value = str(job_id)
    if value.startswith("DIRECT__") or value.startswith("REWORK__"):
        return None
    if "__L" not in value:
        return None
    head, raw_lot = value.rsplit("__L", 1)
    if not raw_lot.isdigit() or int(raw_lot) <= 0 or "__" not in head:
        return None
    route_prefix, compound = head.rsplit("__", 1)
    if "__S" not in route_prefix or not compound:
        return None
    product, raw_stage = route_prefix.rsplit("__S", 1)
    if not product or not raw_stage.isdigit() or int(raw_stage) <= 0:
        return None
    return (
        f"{product}::S{int(raw_stage)}::{compound}",
        int(raw_lot) - 1,
    )


def resolve_v6_slot_identity(
    job_id: str,
    spec: Mapping[str, Any],
    *,
    field_prefix: str,
) -> tuple[str, int]:
    """Resolve explicit, v6, or legacy route identity to ``(operation_id, slot)``."""
    if not isinstance(spec, Mapping):
        raise ValueError(f"{field_prefix}[{job_id!r}] must be a mapping")

    has_operation = "operation_id" in spec
    has_slot = "slot_index" in spec
    if has_operation or has_slot:
        if not (has_operation and has_slot):
            raise ValueError(
                f"{field_prefix} row {job_id!r} must provide operation_id and "
                "slot_index together"
            )
        operation_id = str(spec["operation_id"])
        if not operation_id:
            raise ValueError(
                f"{field_prefix}[{job_id!r}].operation_id must not be empty"
            )
        slot = _finite_slot(
            spec["slot_index"], f"{field_prefix}[{job_id!r}].slot_index"
        )
        return operation_id, slot

    parsed = parse_v6_job_id(str(job_id))
    if parsed is not None:
        return parsed
    parsed = parse_legacy_route_job_id(str(job_id))
    if parsed is not None:
        return parsed

    raise ValueError(
        f"{field_prefix} exact_v6 identity must use V6__<operation_id>__K<n>, "
        "a legacy route id <product>__S<n>__<compound>__L<n>, or explicit "
        f"operation_id + slot_index; cannot resolve {job_id!r}"
    )
