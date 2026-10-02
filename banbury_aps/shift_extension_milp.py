"""Exact shift-extension tier choice for joint-Q availability windows.

Operational preparation expands each nominal shift to the largest allowed extension and
then subtracts downtime. This block restores the endogenous tier decision inside the
MILP: every effective window is mapped back to its nominal shift, and a selected lot
may end only by the endpoint permitted by the chosen tier.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Tuple

from .capacity_policy import normalized_extension_tiers
from .joint_quantity_milp import JointQuantityArtifacts


@dataclass(frozen=True)
class ShiftExtensionMilpArtifacts:
    enabled: bool
    tier_var: Dict[Tuple[str, int, int], int]
    cost_expr: Dict[int, float]
    tier_metadata: Dict[Tuple[str, int, int], Dict[str, Any]]
    nominal_by_effective_window: Dict[Tuple[str, int], int]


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


def _integer_seconds(value: Any, field: str) -> int:
    parsed = _finite(value, field)
    if abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{field} must be integer seconds")
    return int(round(parsed))


def _window(raw: Any, field: str) -> tuple[int, int]:
    if not isinstance(raw, Mapping):
        raise ValueError(f"{field} must be a mapping")
    start = _integer_seconds(raw.get("start_sec"), f"{field}.start_sec")
    end = _integer_seconds(raw.get("end_sec"), f"{field}.end_sec")
    if start < 0 or end <= start:
        raise ValueError(f"{field} must satisfy 0 <= start_sec < end_sec")
    return start, end


def add_shift_extension_model(
    *,
    builder: Any,
    joint: JointQuantityArtifacts,
    scenario: Mapping[str, Any],
    machines: Sequence[str],
) -> ShiftExtensionMilpArtifacts:
    """Add one-hot extension tiers and bind selected effective windows to them.

    The scenario is expected to be operationally prepared already. When extension is
    enabled, ``_regular_shifts`` is the nominal calendar and ``shifts`` contains the
    maximum-tier capacity after downtime subtraction. Each effective solver window is
    mapped by clock containment to exactly one nominal shift.

    For selected window ``Z[r,k,m,w]=1``::

        E[r,k] <= endpoint[m,nominal,tier]

    where exactly one tier is selected for each nominal shift. The returned objective
    expression is the sum of configured tier costs, matching operational accounting.
    """
    if not isinstance(joint, JointQuantityArtifacts):
        raise ValueError("joint must be JointQuantityArtifacts")
    if not isinstance(scenario, Mapping):
        raise ValueError("scenario must be a mapping")

    policy = scenario.get("shift_extension_policy", {}) or {}
    if not isinstance(policy, Mapping):
        raise ValueError("shift_extension_policy must be a mapping")
    enabled = policy.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("shift_extension_policy.enabled must be boolean")
    if not enabled:
        return ShiftExtensionMilpArtifacts(False, {}, {}, {}, {})

    tiers = normalized_extension_tiers(policy)
    horizon = _integer_seconds(scenario.get("horizon_sec"), "horizon_sec")
    if horizon <= 0:
        raise ValueError("horizon_sec must be positive")

    regular_raw = scenario.get("_regular_shifts")
    effective_raw = scenario.get("shifts", {})
    if not isinstance(regular_raw, Mapping):
        raise ValueError(
            "prepared extension scenario must retain _regular_shifts"
        )
    if not isinstance(effective_raw, Mapping):
        raise ValueError("shifts must be a mapping")

    machine_list = tuple(dict.fromkeys(str(machine) for machine in machines))
    nominal_windows: Dict[str, list[Dict[str, int]]] = {}
    effective_windows: Dict[str, list[tuple[int, int]]] = {}
    max_extra = max(int(row["extra_sec"]) for row in tiers)

    for machine in machine_list:
        raw_regular = regular_raw.get(machine, []) or []
        raw_effective = effective_raw.get(machine, []) or []
        if not isinstance(raw_regular, Sequence) or isinstance(
            raw_regular, (str, bytes)
        ):
            raise ValueError(f"_regular_shifts[{machine!r}] must be a sequence")
        if not isinstance(raw_effective, Sequence) or isinstance(
            raw_effective, (str, bytes)
        ):
            raise ValueError(f"shifts[{machine!r}] must be a sequence")

        regular = [
            _window(row, f"_regular_shifts[{machine}][{index}]")
            for index, row in enumerate(raw_regular)
        ]
        for left, right in zip(regular, regular[1:]):
            if right[0] < left[1]:
                raise ValueError(
                    f"_regular_shifts[{machine!r}] must be ordered/non-overlapping"
                )
        rows: list[Dict[str, int]] = []
        for index, (start, regular_end) in enumerate(regular):
            next_start = regular[index + 1][0] if index + 1 < len(regular) else horizon
            capacity_end = min(regular_end + max_extra, next_start, horizon)
            rows.append(
                {
                    "index": index,
                    "start": start,
                    "regular_end": regular_end,
                    "next_start": next_start,
                    "capacity_end": capacity_end,
                }
            )
        nominal_windows[machine] = rows
        effective_windows[machine] = [
            _window(row, f"shifts[{machine}][{index}]")
            for index, row in enumerate(raw_effective)
        ]

    nominal_by_effective: Dict[Tuple[str, int], int] = {}
    for machine in machine_list:
        for effective_index, (start, end) in enumerate(effective_windows[machine]):
            candidates = [
                row
                for row in nominal_windows[machine]
                if start >= row["start"] and end <= row["capacity_end"]
            ]
            if len(candidates) != 1:
                raise ValueError(
                    f"effective window {machine}[{effective_index}]={start}-{end} "
                    f"maps to {len(candidates)} nominal shifts; expected exactly one"
                )
            nominal_by_effective[machine, effective_index] = int(
                candidates[0]["index"]
            )

    tier_var: Dict[Tuple[str, int, int], int] = {}
    tier_metadata: Dict[Tuple[str, int, int], Dict[str, Any]] = {}
    cost_expr: Dict[int, float] = {}

    for machine in machine_list:
        for nominal in nominal_windows[machine]:
            one_hot: Dict[int, float] = {}
            for tier_index, tier in enumerate(tiers):
                variable = builder.var(
                    f"SHIFT_TIER[{machine},{nominal['index']},{tier_index}]",
                    0.0,
                    1.0,
                    integer=True,
                )
                key = (machine, int(nominal["index"]), tier_index)
                tier_var[key] = variable
                one_hot[variable] = 1.0
                endpoint = min(
                    int(nominal["regular_end"]) + int(tier["extra_sec"]),
                    int(nominal["next_start"]),
                    horizon,
                )
                metadata = {
                    "machine": machine,
                    "nominal_shift_index": int(nominal["index"]),
                    "tier_index": tier_index,
                    "extra_sec": int(tier["extra_sec"]),
                    "cost": float(tier["cost"]),
                    "label": str(tier.get("label", f"tier_{tier_index}")),
                    "endpoint_sec": endpoint,
                    "regular_end_sec": int(nominal["regular_end"]),
                }
                tier_metadata[key] = metadata
                if abs(float(tier["cost"])) > 1e-15:
                    cost_expr[variable] = float(tier["cost"])
            builder.eq(one_hot, 1.0)

    # Bind every selected solver-facing window to the tier chosen for its nominal
    # shift. A priority may still use any downtime-separated effective segment, but
    # its end cannot cross the selected tier endpoint.
    for (op_id, slot, machine, effective_index), z in joint.window_var.items():
        mapping_key = (str(machine), int(effective_index))
        if mapping_key not in nominal_by_effective:
            raise ValueError(
                f"joint window {mapping_key} has no nominal shift mapping"
            )
        nominal_index = nominal_by_effective[mapping_key]
        endpoint_expr: Dict[int, float] = {}
        endpoints = []
        for tier_index in range(len(tiers)):
            key = (str(machine), nominal_index, tier_index)
            variable = tier_var[key]
            endpoint = float(tier_metadata[key]["endpoint_sec"])
            endpoint_expr[variable] = endpoint
            endpoints.append(endpoint)
        min_endpoint = min(endpoints)
        big_m = max(0.0, float(horizon) - min_endpoint)
        coefficients = {
            joint.end_var[op_id, int(slot)]: 1.0,
            z: big_m,
        }
        for variable, endpoint in endpoint_expr.items():
            coefficients[variable] = coefficients.get(variable, 0.0) - endpoint
        builder.le(coefficients, big_m)

    return ShiftExtensionMilpArtifacts(
        enabled=True,
        tier_var=tier_var,
        cost_expr=cost_expr,
        tier_metadata=tier_metadata,
        nominal_by_effective_window=nominal_by_effective,
    )
