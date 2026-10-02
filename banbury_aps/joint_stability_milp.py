"""Baseline machine/start stability for the exact-v6 joint-Q formulation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Tuple

from .joint_quantity_milp import JointQuantityArtifacts
from .preprocess import baseline_job_map
from .v6_slot_identity import resolve_v6_slot_identity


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


def add_joint_baseline_stability_model(
    *,
    builder: Any,
    joint: JointQuantityArtifacts,
    scenario: Mapping[str, Any],
    horizon_sec: float,
) -> JointStabilityMilpArtifacts:
    """Add machine-change and absolute start-deviation expressions.

    Baseline identity is resolved by the shared v6 contract: public v6 ids, legacy
    generated route ids, or explicit ``operation_id`` + zero-based ``slot_index``.
    Direct/Rework legacy ids are still rejected until those operation classes have an
    agreed exact-v6 service/checkpoint contract.

    As in the stable v5 objective, an inactive optional slot contributes zero to both
    stability metrics. If the baseline machine is no longer eligible, activating the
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
        key = resolve_v6_slot_identity(
            str(job_id), spec, field_prefix="baseline_schedule"
        )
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
