from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from typing import Any, Dict, List

from .core import (
    SolveResult,
    eligible_machines,
    generate_jobs,
    lot_limit,
    machine_duration,
    transition_setup,
)
from .heuristic import _edge_lag_sec
from .preprocess import effective_shifts, frozen_job_specs


_NUM_TOL = 1e-6
_ROUND_TOL = 1e-3 + 1e-6


def _finite_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _integer_like(value: Any) -> int | None:
    parsed = _finite_float(value)
    if parsed is None:
        return None
    rounded = round(parsed)
    if abs(parsed - rounded) > _NUM_TOL:
        return None
    return int(rounded)


def _same_numeric(left: Any, right: Any, tolerance: float = _NUM_TOL) -> bool:
    left_value = _finite_float(left)
    right_value = _finite_float(right)
    return (
        left_value is not None
        and right_value is not None
        and abs(left_value - right_value) <= tolerance
    )


def _identity_errors(
    errors: List[Dict[str, Any]],
    *,
    job_id: str,
    row: Mapping[str, Any],
    job: Any,
    prefix: str,
    require_stage: bool = True,
) -> None:
    expected_text = {
        "compound": str(job.compound),
        "product": str(job.product),
    }
    for field, expected in expected_text.items():
        actual = row.get(field)
        if str(actual if actual is not None else "") != expected:
            errors.append(
                {
                    "rule": f"{prefix}_{field}",
                    "job_id": job_id,
                    "actual": actual,
                    "expected": expected,
                }
            )

    if require_stage or "stage" in row:
        expected_stage = int(job.stage_index) + 1
        actual_stage = _integer_like(row.get("stage"))
        if actual_stage != expected_stage:
            errors.append(
                {
                    "rule": f"{prefix}_stage",
                    "job_id": job_id,
                    "actual": row.get("stage"),
                    "expected": expected_stage,
                }
            )

    quantity_value = row.get("qty_batches", row.get("qty"))
    actual_quantity = _integer_like(quantity_value)
    # The balanced-coverage objective decides the batch count (Q_i in the model
    # specification), so a row may legitimately run fewer batches than the
    # generated quantity. It may never run more, and it may never run a partial
    # batch.
    planned = int(job.qty)
    upper = planned
    if actual_quantity is None or actual_quantity < 0 or actual_quantity > upper:
        errors.append(
            {
                "rule": f"{prefix}_quantity",
                "job_id": job_id,
                "actual": quantity_value,
                "expected": f"an integer in [0, {upper}]",
            }
        )
    elif actual_quantity < upper and actual_quantity < 1:
        errors.append(
            {
                "rule": f"{prefix}_quantity",
                "job_id": job_id,
                "actual": quantity_value,
                "expected": f"0 or at least 1 (plant minimum lot)",
            }
        )

    optional_text = {
        "type": str(job.compound_type),
        "source": str(job.source),
    }
    for field, expected in optional_text.items():
        if field in row and str(row.get(field)) != expected:
            errors.append(
                {
                    "rule": f"{prefix}_{field}",
                    "job_id": job_id,
                    "actual": row.get(field),
                    "expected": expected,
                }
            )


def validate_result(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Independently validate a candidate schedule against operational constraints.

    Validation is deliberately defensive: malformed/non-finite output rows are
    reported as errors instead of raising exceptions or relying on NaN comparison
    behavior. Solver/search success is therefore not a substitute for this gate.
    """
    jobs, precedence, _, generation_warnings = generate_jobs(plant, scenario)
    job_map = {job.id: job for job in jobs}
    errors: List[Dict[str, Any]] = []
    warnings: List[str] = list(generation_warnings)

    scheduled: Dict[str, Mapping[str, Any]] = {}
    scheduled_ids: List[str] = []
    for index, raw in enumerate(result.schedule):
        if not isinstance(raw, Mapping):
            errors.append(
                {
                    "rule": "scheduled_row_type",
                    "row_index": index,
                    "detail": "scheduled row must be a mapping",
                }
            )
            continue
        job_id = raw.get("job_id")
        if not job_id:
            errors.append(
                {"rule": "scheduled_job_id_missing", "row_index": index}
            )
            continue
        job_id = str(job_id)
        scheduled_ids.append(job_id)
        scheduled.setdefault(job_id, raw)

    scheduled_counts = Counter(scheduled_ids)
    for job_id, count in sorted(scheduled_counts.items()):
        if count > 1:
            errors.append(
                {
                    "rule": "duplicate_scheduled_job_id",
                    "job_id": job_id,
                    "count": count,
                }
            )

    unscheduled_rows: Dict[str, Mapping[str, Any]] = {}
    unscheduled_ids: List[str] = []
    for index, raw in enumerate(result.unscheduled):
        if not isinstance(raw, Mapping):
            errors.append(
                {
                    "rule": "unscheduled_row_type",
                    "row_index": index,
                    "detail": "unscheduled row must be a mapping",
                }
            )
            continue
        job_id = raw.get("job_id")
        if not job_id:
            errors.append(
                {"rule": "unscheduled_job_id_missing", "row_index": index}
            )
            continue
        job_id = str(job_id)
        unscheduled_ids.append(job_id)
        unscheduled_rows.setdefault(job_id, raw)

    unscheduled_counts = Counter(unscheduled_ids)
    for job_id, count in sorted(unscheduled_counts.items()):
        if count > 1:
            errors.append(
                {
                    "rule": "duplicate_unscheduled_job_id",
                    "job_id": job_id,
                    "count": count,
                }
            )

    unscheduled = set(unscheduled_rows)
    for job_id in sorted(set(scheduled) & unscheduled):
        errors.append({"rule": "duplicate_coverage", "job_id": job_id})

    all_ids = set(job_map)
    known_ids = set(scheduled) | unscheduled
    for job_id in sorted(all_ids - known_ids):
        errors.append(
            {
                "rule": "coverage",
                "job_id": job_id,
                "detail": "job is neither scheduled nor explicitly unscheduled",
            }
        )
    for job_id in sorted(known_ids - all_ids):
        errors.append({"rule": "unknown_job", "job_id": job_id})

    for job_id, row in sorted(unscheduled_rows.items()):
        job = job_map.get(job_id)
        if job is None:
            continue
        _identity_errors(
            errors,
            job_id=job_id,
            row=row,
            job=job,
            prefix="unscheduled_row",
            require_stage=False,
        )
        if bool(job.mandatory):
            errors.append(
                {
                    "rule": "mandatory_unscheduled",
                    "job_id": job_id,
                    "qty": job.qty,
                }
            )

    numeric_rows: Dict[str, Dict[str, Any]] = {}

    for job_id, row in scheduled.items():
        job = job_map.get(job_id)
        if job is None:
            continue

        _identity_errors(
            errors,
            job_id=job_id,
            row=row,
            job=job,
            prefix="row",
        )

        required_fields = ("machine", "start_sec", "end_sec")
        missing_fields = [field for field in required_fields if field not in row]
        if missing_fields:
            errors.append(
                {
                    "rule": "scheduled_row_fields",
                    "job_id": job_id,
                    "missing": missing_fields,
                }
            )
            continue

        machine = str(row.get("machine"))
        start = _finite_float(row.get("start_sec"))
        end = _finite_float(row.get("end_sec"))
        if start is None or end is None:
            errors.append(
                {
                    "rule": "row_numeric",
                    "job_id": job_id,
                    "start_sec": row.get("start_sec"),
                    "end_sec": row.get("end_sec"),
                    "detail": "start_sec and end_sec must be finite numbers",
                }
            )
            continue
        if end < start - _NUM_TOL:
            errors.append(
                {
                    "rule": "row_time_order",
                    "job_id": job_id,
                    "start_sec": start,
                    "end_sec": end,
                }
            )

        allowed_machines = eligible_machines(job.compound, plant, scenario)
        if machine not in allowed_machines:
            errors.append(
                {"rule": "eligibility", "job_id": job_id, "machine": machine}
            )
            continue

        # The duration must match the batches the row actually declares, which
        # under the balanced objective can be fewer than the generated quantity.
        declared = _integer_like(row.get("qty_batches", row.get("qty")))
        duration_job = (
            replace(job, qty=declared) if declared is not None else job
        )
        expected_duration = float(
            machine_duration(duration_job, machine, plant)
        )
        actual_duration = end - start
        if abs(actual_duration - expected_duration) > _ROUND_TOL:
            errors.append(
                {
                    "rule": "duration",
                    "job_id": job_id,
                    "actual": actual_duration,
                    "expected": expected_duration,
                }
            )
        if "duration_sec" in row:
            reported_duration = _finite_float(row.get("duration_sec"))
            if (
                reported_duration is None
                or abs(reported_duration - actual_duration) > _ROUND_TOL
            ):
                errors.append(
                    {
                        "rule": "reported_duration",
                        "job_id": job_id,
                        "actual": row.get("duration_sec"),
                        "expected": actual_duration,
                    }
                )

        ready = end + float(job.age_after_sec)
        if "ready_after_age_sec" in row:
            reported_ready = _finite_float(row.get("ready_after_age_sec"))
            if reported_ready is None or abs(reported_ready - ready) > _ROUND_TOL:
                errors.append(
                    {
                        "rule": "ready_after_age",
                        "job_id": job_id,
                        "actual": row.get("ready_after_age_sec"),
                        "expected": ready,
                    }
                )

        if "due_sec" in row:
            expected_due = None if job.due_sec is None else float(job.due_sec)
            actual_due = row.get("due_sec")
            due_ok = (
                actual_due is None
                if expected_due is None
                else _same_numeric(actual_due, expected_due, _ROUND_TOL)
            )
            if not due_ok:
                errors.append(
                    {
                        "rule": "row_due",
                        "job_id": job_id,
                        "actual": actual_due,
                        "expected": expected_due,
                    }
                )

        expected_tardiness = (
            max(0.0, ready - float(job.due_sec))
            if job.due_sec is not None
            else 0.0
        )
        if "tardiness_sec" not in row:
            if job.due_sec is not None:
                errors.append(
                    {"rule": "tardiness_missing", "job_id": job_id}
                )
        else:
            reported_tardiness = _finite_float(row.get("tardiness_sec"))
            if (
                reported_tardiness is None
                or reported_tardiness < -_NUM_TOL
                or abs(reported_tardiness - expected_tardiness) > _ROUND_TOL
            ):
                errors.append(
                    {
                        "rule": "tardiness_accounting",
                        "job_id": job_id,
                        "actual": row.get("tardiness_sec"),
                        "expected": expected_tardiness,
                    }
                )

        if (
            bool(scenario.get("hard_due_dates", False))
            and job.due_sec is not None
            and ready > float(job.due_sec) + _NUM_TOL
        ):
            errors.append(
                {
                    "rule": "hard_due_date",
                    "job_id": job_id,
                    "due_sec": job.due_sec,
                    "ready_sec": ready,
                }
            )

        shifts = effective_shifts(scenario, machine)
        matching_windows = [
            index
            for index, shift in enumerate(shifts)
            if start >= float(shift["start_sec"]) - _NUM_TOL
            and end <= float(shift["end_sec"]) + _NUM_TOL
        ]
        if not matching_windows:
            errors.append(
                {
                    "rule": "effective_calendar",
                    "job_id": job_id,
                    "machine": machine,
                    "start": start,
                    "end": end,
                }
            )
        if "shift_index" in row and row.get("shift_index") is not None:
            shift_index = _integer_like(row.get("shift_index"))
            if shift_index is None or shift_index not in matching_windows:
                errors.append(
                    {
                        "rule": "shift_index",
                        "job_id": job_id,
                        "actual": row.get("shift_index"),
                        "matching_windows": matching_windows,
                    }
                )

        if start + _NUM_TOL < float(job.release_sec):
            errors.append(
                {
                    "rule": "release_time",
                    "job_id": job_id,
                    "release_sec": job.release_sec,
                    "start_sec": start,
                }
            )

        limit = lot_limit(job.compound, plant, scenario)
        if job.qty > limit:
            errors.append(
                {
                    "rule": "priority_batch_limit",
                    "job_id": job_id,
                    "qty": job.qty,
                    "limit": limit,
                }
            )

        numeric_rows[job_id] = {
            "row": row,
            "machine": machine,
            "start": start,
            "end": end,
        }

    for machine in plant["machines"]:
        rows = sorted(
            [
                (job_id, values)
                for job_id, values in numeric_rows.items()
                if values["machine"] == machine
            ],
            key=lambda item: item[1]["start"],
        )
        for (left_id, left), (right_id, right) in zip(rows, rows[1:]):
            required_start = left["end"] + transition_setup(
                job_map[left_id], job_map[right_id], machine, plant
            )
            if right["start"] + _NUM_TOL < required_start:
                errors.append(
                    {
                        "rule": "machine_sequence_setup",
                        "machine": machine,
                        "from": left_id,
                        "to": right_id,
                        "required_start": required_start,
                        "actual_start": right["start"],
                    }
                )

    for upstream_id, downstream_id in precedence:
        if downstream_id in scheduled and upstream_id not in scheduled:
            errors.append(
                {
                    "rule": "missing_predecessor",
                    "upstream": upstream_id,
                    "downstream": downstream_id,
                }
            )
            continue
        if upstream_id in numeric_rows and downstream_id in numeric_rows:
            lag = _edge_lag_sec(
                job_map[upstream_id], job_map[downstream_id], plant
            )
            required_start = numeric_rows[upstream_id]["end"] + lag
            actual_start = numeric_rows[downstream_id]["start"]
            if actual_start + _NUM_TOL < required_start:
                errors.append(
                    {
                        "rule": "aging_or_spacing",
                        "upstream": upstream_id,
                        "downstream": downstream_id,
                        "required_start": required_start,
                        "actual_start": actual_start,
                    }
                )

    frozen = frozen_job_specs(scenario)
    for job_id, spec in frozen.items():
        if job_id not in job_map:
            errors.append({"rule": "frozen_job_unknown", "job_id": job_id})
            continue
        if job_id not in scheduled:
            errors.append({"rule": "frozen_job_missing", "job_id": job_id})
            continue
        row = scheduled[job_id]
        if "machine" in spec and row.get("machine") != spec["machine"]:
            errors.append(
                {
                    "rule": "frozen_machine",
                    "job_id": job_id,
                    "expected": spec["machine"],
                    "actual": row.get("machine"),
                }
            )
        if "start_sec" in spec:
            actual_start = _finite_float(row.get("start_sec"))
            expected_start = _finite_float(spec.get("start_sec"))
            if (
                actual_start is None
                or expected_start is None
                or abs(actual_start - expected_start) > _NUM_TOL
            ):
                errors.append(
                    {
                        "rule": "frozen_start",
                        "job_id": job_id,
                        "expected": spec.get("start_sec"),
                        "actual": row.get("start_sec"),
                    }
                )

        field_pairs = {
            "compound": "compound",
            "product": "product",
            "stage": "stage",
            "qty_batches": "qty_batches",
            "qty": "qty_batches",
            "type": "type",
            "source": "source",
            "end_sec": "end_sec",
            "duration_sec": "duration_sec",
            "ready_after_age_sec": "ready_after_age_sec",
        }
        for spec_field, row_field in field_pairs.items():
            if spec_field not in spec:
                continue
            actual = row.get(row_field)
            expected = spec[spec_field]
            if isinstance(expected, (int, float)):
                equal = _same_numeric(actual, expected, _ROUND_TOL)
            else:
                equal = actual == expected
            if not equal:
                errors.append(
                    {
                        "rule": "frozen_identity",
                        "job_id": job_id,
                        "field": spec_field,
                        "expected": expected,
                        "actual": actual,
                    }
                )

    requested_batches = sum(job.qty for job in jobs)
    scheduled_batches = sum(
        job_map[job_id].qty for job_id in scheduled if job_id in job_map
    )
    unscheduled_batches = sum(
        job_map[job_id].qty for job_id in unscheduled if job_id in job_map
    )
    if scheduled_batches + unscheduled_batches != requested_batches:
        errors.append(
            {
                "rule": "batch_accounting",
                "requested": requested_batches,
                "scheduled": scheduled_batches,
                "unscheduled": unscheduled_batches,
            }
        )

    return {
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "warnings": warnings,
        "checked_jobs": len(scheduled),
        "requested_batches": requested_batches,
        "scheduled_batches": scheduled_batches,
        "unscheduled_batches": unscheduled_batches,
        "frozen_jobs_checked": len(frozen),
    }
