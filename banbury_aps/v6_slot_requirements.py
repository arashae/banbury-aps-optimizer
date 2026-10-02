"""Derive minimum exact-v6 priority-slot counts from replanning identities."""

from __future__ import annotations

from typing import Any, Dict, Mapping

from .preprocess import baseline_job_map
from .v6_slot_identity import resolve_v6_slot_identity


def _accumulate(
    out: Dict[str, int],
    rows: Mapping[str, Mapping[str, Any]],
    *,
    field_prefix: str,
) -> None:
    for job_id, raw_spec in rows.items():
        if not isinstance(raw_spec, Mapping):
            raise ValueError(f"{field_prefix}[{job_id!r}] must be a mapping")
        operation_id, slot = resolve_v6_slot_identity(
            str(job_id), raw_spec, field_prefix=field_prefix
        )
        out[operation_id] = max(out.get(operation_id, 0), int(slot) + 1)


def minimum_v6_slots_by_operation(
    scenario: Mapping[str, Any],
) -> Dict[str, int]:
    """Return the minimum candidate-slot universe required by baseline/fixed rows.

    Joint-Q normally derives slot count from production upper bounds and lot capacity.
    Replanning state can legitimately reference a later historical lot (for example
    legacy ``...__L2``) even when the new endogenous lot-size upper bound would need
    only one slot.  Such state must enlarge the candidate universe rather than fail as
    an unknown slot after model construction.
    """
    if not isinstance(scenario, Mapping):
        raise ValueError("scenario must be a mapping")

    out: Dict[str, int] = {}
    baseline = baseline_job_map(dict(scenario))
    _accumulate(out, baseline, field_prefix="baseline_schedule")

    fixed_raw = scenario.get("fixed_jobs", {}) or {}
    if not isinstance(fixed_raw, Mapping):
        raise ValueError("fixed_jobs must be a mapping")
    _accumulate(out, fixed_raw, field_prefix="fixed_jobs")
    return out
