from __future__ import annotations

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


def validate_result(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Independently validate a candidate schedule against operational constraints."""
    jobs, precedence, _, generation_warnings = generate_jobs(plant, scenario)
    job_map = {job.id: job for job in jobs}
    errors: List[Dict[str, Any]] = []
    warnings: List[str] = list(generation_warnings)
    scheduled = {}
    for index, row in enumerate(result.schedule):
        job_id = row.get("job_id")
        if not job_id:
            errors.append({"rule": "scheduled_job_id_missing", "row_index": index})
            continue
        scheduled[str(job_id)] = row
    unscheduled = set()
    for index, row in enumerate(result.unscheduled):
        job_id = row.get("job_id")
        if not job_id:
            errors.append({"rule": "unscheduled_job_id_missing", "row_index": index})
            continue
        unscheduled.add(str(job_id))

    if len(scheduled) != len(result.schedule):
        errors.append({"rule": "duplicate_scheduled_job_id"})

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

    for job_id in sorted(unscheduled):
        if job_id in job_map and job_map[job_id].mandatory:
            errors.append(
                {
                    "rule": "mandatory_unscheduled",
                    "job_id": job_id,
                    "qty": job_map[job_id].qty,
                }
            )

    for job_id, row in scheduled.items():
        if job_id not in job_map:
            continue
        job = job_map[job_id]
        if str(row.get("compound", "")) != job.compound:
            errors.append({"rule": "row_compound", "job_id": job_id,
                           "actual": row.get("compound"), "expected": job.compound})
        if str(row.get("product", "")) != job.product:
            errors.append({"rule": "row_product", "job_id": job_id,
                           "actual": row.get("product"), "expected": job.product})
        if int(row.get("stage", 0) or 0) != job.stage_index + 1:
            errors.append({"rule": "row_stage", "job_id": job_id,
                           "actual": row.get("stage"), "expected": job.stage_index + 1})
        if int(row.get("qty_batches", row.get("qty", 0)) or 0) != job.qty:
            errors.append({"rule": "row_quantity", "job_id": job_id,
                           "actual": row.get("qty_batches", row.get("qty")), "expected": job.qty})
        required_fields = ("machine", "start_sec", "end_sec")
        missing_fields = [field for field in required_fields if field not in row]
        if missing_fields:
            errors.append({"rule": "scheduled_row_fields", "job_id": job_id, "missing": missing_fields})
            continue
        machine = row["machine"]
        start = float(row["start_sec"])
        end = float(row["end_sec"])

        if machine not in eligible_machines(job.compound, plant, scenario):
            errors.append(
                {"rule": "eligibility", "job_id": job_id, "machine": machine}
            )
            continue

        expected_duration = machine_duration(job, machine, plant)
        if abs((end - start) - expected_duration) > 1e-5:
            errors.append(
                {
                    "rule": "duration",
                    "job_id": job_id,
                    "actual": end - start,
                    "expected": expected_duration,
                }
            )

        if not any(
            start >= float(shift["start_sec"]) - 1e-6
            and end <= float(shift["end_sec"]) + 1e-6
            for shift in effective_shifts(scenario, machine)
        ):
            errors.append(
                {
                    "rule": "effective_calendar",
                    "job_id": job_id,
                    "machine": machine,
                    "start": start,
                    "end": end,
                }
            )

        if start + 1e-6 < float(job.release_sec):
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

        if (
            job.due_sec is not None
            and end + job.age_after_sec
            > float(job.due_sec) + float(row.get("tardiness_sec", 0)) + 1e-6
        ):
            errors.append({"rule": "tardiness_accounting", "job_id": job_id})
        if (
            bool(scenario.get("hard_due_dates", False))
            and job.due_sec is not None
            and end + job.age_after_sec > float(job.due_sec) + 1e-6
        ):
            errors.append({"rule": "hard_due_date", "job_id": job_id,
                           "due_sec": job.due_sec, "ready_sec": end + job.age_after_sec})

    for machine in plant["machines"]:
        rows = sorted(
            [
                row for row in result.schedule
                if row.get("machine") == machine and str(row.get("job_id", "")) in job_map
            ],
            key=lambda row: float(row["start_sec"]),
        )
        for left, right in zip(rows, rows[1:]):
            left_job = job_map[left["job_id"]]
            right_job = job_map[right["job_id"]]
            required_start = float(left["end_sec"]) + transition_setup(
                left_job, right_job, machine, plant
            )
            if float(right["start_sec"]) + 1e-6 < required_start:
                errors.append(
                    {
                        "rule": "machine_sequence_setup",
                        "machine": machine,
                        "from": left["job_id"],
                        "to": right["job_id"],
                        "required_start": required_start,
                        "actual_start": float(right["start_sec"]),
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
        if upstream_id in scheduled and downstream_id in scheduled:
            lag = _edge_lag_sec(
                job_map[upstream_id], job_map[downstream_id], plant
            )
            required_start = float(scheduled[upstream_id]["end_sec"]) + lag
            if float(scheduled[downstream_id]["start_sec"]) + 1e-6 < required_start:
                errors.append(
                    {
                        "rule": "aging_or_spacing",
                        "upstream": upstream_id,
                        "downstream": downstream_id,
                        "required_start": required_start,
                        "actual_start": float(
                            scheduled[downstream_id]["start_sec"]
                        ),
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
        if (
            "start_sec" in spec
            and abs(float(row["start_sec"]) - float(spec["start_sec"])) > 1e-6
        ):
            errors.append(
                {
                    "rule": "frozen_start",
                    "job_id": job_id,
                    "expected": float(spec["start_sec"]),
                    "actual": float(row["start_sec"]),
                }
            )
        field_pairs = {
            "compound": "compound",
            "product": "product",
            "stage": "stage",
            "qty_batches": "qty_batches",
            "qty": "qty_batches",
            "end_sec": "end_sec",
            "duration_sec": "duration_sec",
        }
        for spec_field, row_field in field_pairs.items():
            if spec_field not in spec:
                continue
            actual = row.get(row_field)
            expected = spec[spec_field]
            if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
                equal = abs(float(actual) - float(expected)) <= 1e-6
            else:
                equal = actual == expected
            if not equal:
                errors.append({"rule": "frozen_identity", "job_id": job_id,
                               "field": spec_field, "expected": expected, "actual": actual})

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
