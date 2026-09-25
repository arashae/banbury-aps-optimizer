from __future__ import annotations

import math
from typing import Any, Dict, Mapping, Sequence

from .core import transition_setup as legacy_transition_setup
from .objective_policy import ObjectiveAudit
from .objective_policy_v4 import hierarchical_objective_v4


def _finite_number(value: Any, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field} must be finite")
    return parsed


def _explicit_transition_setup(
    previous_compound: str,
    next_compound: str,
    machine: str,
    plant: Mapping[str, Any],
) -> int | None:
    rules = plant.get("rules", {})
    if not isinstance(rules, Mapping):
        return None
    matrix = rules.get("setup_sec_by_transition")
    if matrix is None:
        return None
    if not isinstance(matrix, Mapping):
        raise ValueError("rules.setup_sec_by_transition must be a mapping")
    by_machine = matrix.get(machine, {})
    if not isinstance(by_machine, Mapping):
        raise ValueError(
            f"rules.setup_sec_by_transition[{machine!r}] must be a mapping"
        )
    by_previous = by_machine.get(previous_compound, {})
    if not isinstance(by_previous, Mapping):
        raise ValueError(
            "transition setup rows must map next compound to setup seconds"
        )
    if next_compound not in by_previous:
        return None
    value = by_previous[next_compound]
    if isinstance(value, bool):
        raise ValueError("transition setup seconds must be a non-negative integer")
    parsed = _finite_number(value, "transition setup seconds")
    if parsed < 0 or abs(parsed - round(parsed)) > 1e-9:
        raise ValueError("transition setup seconds must be a non-negative integer")
    return int(round(parsed))


def transition_setup_v4(
    first: Any,
    second: Any,
    machine: str,
    plant: Mapping[str, Any],
) -> int:
    """Use explicit compound-pair setup when supplied, else existing runtime logic."""
    previous = str(getattr(first, "compound", ""))
    following = str(getattr(second, "compound", ""))
    explicit = _explicit_transition_setup(previous, following, machine, plant)
    if explicit is not None:
        return explicit
    return int(legacy_transition_setup(first, second, machine, dict(plant)))


def validate_transition_setup_matrix(
    plant: Mapping[str, Any],
) -> list[Dict[str, Any]]:
    errors: list[Dict[str, Any]] = []
    rules = plant.get("rules", {})
    if not isinstance(rules, Mapping):
        return [{"rule": "setup_matrix", "detail": "plant.rules must be a mapping"}]
    matrix = rules.get("setup_sec_by_transition")
    if matrix is None:
        return errors
    if not isinstance(matrix, Mapping):
        return [
            {
                "rule": "setup_matrix",
                "detail": "rules.setup_sec_by_transition must be a mapping",
            }
        ]
    machines = {str(key) for key in plant.get("machines", {})}
    compounds = {str(key) for key in plant.get("compounds", {})}

    for machine, rows in matrix.items():
        machine_name = str(machine)
        if machine_name not in machines:
            errors.append(
                {
                    "rule": "setup_matrix_machine",
                    "detail": "transition setup references unknown machine",
                    "machine": machine_name,
                }
            )
        if not isinstance(rows, Mapping):
            errors.append(
                {
                    "rule": "setup_matrix_structure",
                    "detail": "machine transition setup entry must be a mapping",
                    "machine": machine_name,
                }
            )
            continue
        for previous, targets in rows.items():
            previous_name = str(previous)
            if previous_name not in compounds:
                errors.append(
                    {
                        "rule": "setup_matrix_compound",
                        "detail": "transition setup references unknown predecessor compound",
                        "compound": previous_name,
                        "machine": machine_name,
                    }
                )
            if not isinstance(targets, Mapping):
                errors.append(
                    {
                        "rule": "setup_matrix_structure",
                        "detail": "predecessor transition row must be a mapping",
                        "compound": previous_name,
                        "machine": machine_name,
                    }
                )
                continue
            for following, raw_value in targets.items():
                following_name = str(following)
                if following_name not in compounds:
                    errors.append(
                        {
                            "rule": "setup_matrix_compound",
                            "detail": "transition setup references unknown successor compound",
                            "compound": following_name,
                            "machine": machine_name,
                        }
                    )
                invalid = isinstance(raw_value, bool)
                try:
                    value = float(raw_value)
                except (TypeError, ValueError):
                    value = float("nan")
                    invalid = True
                if (
                    invalid
                    or not math.isfinite(value)
                    or value < 0
                    or abs(value - round(value)) > 1e-9
                ):
                    errors.append(
                        {
                            "rule": "setup_matrix_value",
                            "detail": "transition setup must be a finite non-negative integer seconds value",
                            "machine": machine_name,
                            "previous": previous_name,
                            "next": following_name,
                            "value": raw_value,
                        }
                    )
    return errors


def transition_setup_violations(
    schedule: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
    *,
    tolerance_sec: float = 1e-6,
) -> list[Dict[str, Any]]:
    """Independent v4 feasibility check for consecutive machine transitions."""
    tolerance = _finite_number(tolerance_sec, "tolerance_sec")
    if tolerance < 0:
        raise ValueError("tolerance_sec cannot be negative")
    by_machine: dict[str, list[Mapping[str, Any]]] = {}
    for row in schedule:
        machine = str(row.get("machine", ""))
        by_machine.setdefault(machine, []).append(row)

    errors: list[Dict[str, Any]] = []
    for machine, rows in by_machine.items():
        ordered = sorted(
            rows,
            key=lambda row: _finite_number(
                row.get("start_sec", 0) or 0, "schedule.start_sec"
            ),
        )
        for left, right in zip(ordered, ordered[1:]):
            left_id = str(left.get("job_id", ""))
            right_id = str(right.get("job_id", ""))
            first = jobs_by_id.get(left_id)
            second = jobs_by_id.get(right_id)
            if first is None or second is None:
                continue
            required_setup = transition_setup_v4(first, second, machine, plant)
            left_end = _finite_number(
                left.get("end_sec", 0) or 0, "schedule.end_sec"
            )
            right_start = _finite_number(
                right.get("start_sec", 0) or 0, "schedule.start_sec"
            )
            required_start = left_end + required_setup
            if right_start + tolerance < required_start:
                errors.append(
                    {
                        "rule": "v4_transition_setup",
                        "machine": machine,
                        "previous_job_id": left_id,
                        "next_job_id": right_id,
                        "previous_compound": str(getattr(first, "compound", "")),
                        "next_compound": str(getattr(second, "compound", "")),
                        "required_setup_sec": required_setup,
                        "required_next_start_sec": required_start,
                        "actual_next_start_sec": right_start,
                    }
                )
    return errors


def sequence_setup_seconds_v4(
    schedule: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
) -> float:
    by_machine: dict[str, list[Mapping[str, Any]]] = {}
    for row in schedule:
        by_machine.setdefault(str(row.get("machine", "")), []).append(row)
    total = 0.0
    for machine, rows in by_machine.items():
        ordered = sorted(
            rows,
            key=lambda row: _finite_number(
                row.get("start_sec", 0) or 0, "schedule.start_sec"
            ),
        )
        for left, right in zip(ordered, ordered[1:]):
            first = jobs_by_id.get(str(left.get("job_id", "")))
            second = jobs_by_id.get(str(right.get("job_id", "")))
            if first is None or second is None:
                continue
            total += float(transition_setup_v4(first, second, machine, plant))
    return total


def hierarchical_objective_v4_runtime(
    schedule: Sequence[Mapping[str, Any]],
    unscheduled: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
    *,
    overtime_cost: float = 0.0,
) -> ObjectiveAudit:
    """v4 audit with explicit transition-matrix setup semantics."""
    base = hierarchical_objective_v4(
        schedule,
        unscheduled,
        jobs_by_id,
        plant,
        scenario,
        overtime_cost=overtime_cost,
    )
    setup = sequence_setup_seconds_v4(schedule, jobs_by_id, plant)
    key = list(base.key)
    key[12] = float(setup)
    metrics = dict(base.metrics)
    metrics["sequence_setup_sec"] = float(setup)
    metrics["transition_setup_semantics"] = (
        "explicit setup_sec_by_transition when present; legacy transition fallback"
    )
    return ObjectiveAudit(tuple(key), metrics)
