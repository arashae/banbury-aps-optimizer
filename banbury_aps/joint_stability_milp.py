"""Baseline machine/start stability for the exact-v6 joint-Q formulation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Tuple

from .joint_quantity_milp import JointQuantityArtifacts
from .preprocess import baseline_job_map


@dataclass(frozen=True)
class JointStabilityMilpArtifacts:
    machine_change_expr: Dict[int, float]
    start_deviation_expr: Dict[int, float]
    start_deviation_var: Dict[Tuple[str, int], int]
    baseline_by_slot: Dict[Tuple[str, int], Dict[str, Any]]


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


def _slot_from_v6_job_id(job_id: str) -> tuple[str, int] | None:
    prefix = "V6__"
    marker = "__K"
    if not job_id.startswith(prefix) or marker not in job_id:
        return None
    body = job_id[len(prefix):]
    op_id, raw_slot = body.rsplit(marker, 1)
    if not op_id or not raw_slot.isdigit():
        return None
    slot = int(raw_slot) - 1
    if slot < 0:
        return None
    return op_id, slot


def _slot_from_legacy_route_job_id(job_id: str) -> tuple[str, int] | None:
    """Map ``product__Sx__compound__Ly`` route ids to v6 operation/slot ids."""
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
    return (
        f"{product}::S{int(raw_stage)}::{compound}",
        int(raw_lot) - 1,
    )


def _resolve_slot(job_id: str, spec: Mapping[str, Any]) -> tuple[str, int]:
    if "operation_id" in spec or "slot_index" in spec:
        if "operation_id" not in spec or "slot_index" not in spec:
            raise ValueError(
                f"baseline row {job_id!r} must provide operation_id and slot_index together"
            )
        op_id = str(spec["operation_id"])
        raw_slot = _finite(spec["slot_index"], f"baseline[{job_id!r}].slot_index")
        if raw_slot < 0 or abs(raw_slot - round(raw_slot)) > 1e-9:
            raise ValueError(
                f"baseline[{job_id!r}].slot_index must be a non-negative integer"
            )
        return op_id, int(round(raw_slot))

    parsed = _slot_from_v6_job_id(str(job_id))
    if parsed is not None:
        return parsed
    parsed = _slot_from_legacy_route_job_id(str(job_id))
    if parsed is not None:
        return parsed
    raise ValueError(
        "exact_v6 baseline rows must use a V6 job id, a legacy route id "
        "<product>__S<n>__<compound>__L<n>, or explicit operation_id + slot_index; "
        f"cannot resolve {job_id!r}"
    )


def add_joint_baseline_stability_model(
    *,
    builder: Any,
    joint: JointQuantityArtifacts,
    scenario: Mapping[str, Any],
    horizon_sec: float,
) -> JointStabilityMilpArtifacts:
    """Add machine-change and absolute start-deviation expressions.

    Baseline identity may use public v6 job ids, legacy generated route ids, or an
    explicit operation/slot pair.  Direct/Rework legacy ids are still rejected until
    those operations have an agreed exact-v6 service contract.

    As in the stable v5 objective, an inactive optional slot contributes zero to both
    stability metrics.  If the baseline machine is no longer eligible, activating the
    slot counts as one machine change rather than making the model infeasible.
    """
    if not isinstance(joint, JointQuantityArtifacts):
        raise ValueError("joint must be JointQuantityArtifacts")
    if not isinstance(scenario, Mapping):
        raise ValueError("scenario must be a mapping")
    horizon = _finite(horizon_sec, "horizon_sec")
    if horizon <= 0:
        raise ValueError("horizon_sec must be positive")

    baseline = baseline_job_map(dict(scenario))
    machine_change_expr: Dict[int, float] = {}
    start_deviation_expr: Dict[int, float] = {}
    deviation_var: Dict[Tuple[str, int], int] = {}
    baseline_by_slot: Dict[Tuple[str, int], Dict[str, Any]] = {}

    known_slots = set(joint.y_var)
    for job_id, raw_spec in baseline.items():
        spec = dict(raw_spec)
        key = _resolve_slot(str(job_id), spec)
        if key not in known_slots:
            raise ValueError(
                f"baseline row {job_id!r} resolves to unknown exact_v6 slot {key!r}"
            )
        if key in baseline_by_slot:
            raise ValueError(f"multiple baseline rows target exact_v6 slot {key!r}")
        baseline_by_slot[key] = spec

        op_id, slot = key
        active = joint.y_var[key]
        candidates = {
            machine: variable
            for (candidate_op, candidate_slot, machine), variable in joint.x_var.items()
            if candidate_op == op_id and candidate_slot == slot
        }

        baseline_machine = spec.get("machine")
        if baseline_machine not in (None, ""):
            baseline_machine = str(baseline_machine)
            same = candidates.get(baseline_machine)
            if same is None:
                machine_change_expr[active] = machine_change_expr.get(active, 0.0) + 1.0
            else:
                machine_change_expr[active] = machine_change_expr.get(active, 0.0) + 1.0
                machine_change_expr[same] = machine_change_expr.get(same, 0.0) - 1.0

        if "start_sec" in spec:
            reference = _finite(
                spec["start_sec"], f"baseline[{job_id!r}].start_sec"
            )
            deviation_ub = max(horizon, abs(reference), abs(horizon - reference))
            deviation = builder.var(
                f"V6_START_DEVIATION[{op_id},{slot}]", 0.0, deviation_ub
            )
            deviation_var[key] = deviation
            start = joint.start_var[key]
            builder.ge(
                {deviation: 1.0, start: -1.0, active: reference},
                0.0,
            )
            builder.ge(
                {deviation: 1.0, start: 1.0, active: -reference},
                0.0,
            )
            start_deviation_expr[deviation] = 1.0

    return JointStabilityMilpArtifacts(
        machine_change_expr=machine_change_expr,
        start_deviation_expr=start_deviation_expr,
        start_deviation_var=deviation_var,
        baseline_by_slot=baseline_by_slot,
    )
