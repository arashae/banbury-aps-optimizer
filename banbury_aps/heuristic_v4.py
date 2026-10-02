from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from .core import Job, SolveResult, generate_jobs, machine_duration
from .heuristic import _service_critical_indices
from .preprocess import (
    baseline_job_map,
    effective_shifts,
    feasible_machines,
    frozen_job_specs,
    normalized_scenario,
)
from .scenario_policy import prepare_operational_scenario
from .time_bounds import precedence_lag
from .v4_policy_runtime import transition_setup_v4


def _find_insertion_slot_v4(
    machine: str,
    job_index: int,
    jobs: List[Job],
    machine_rows: List[Dict[str, Any]],
    shifts: List[Dict[str, int]],
    earliest_start: float,
    latest_finish: float,
    duration: int,
    plant: Dict[str, Any],
) -> Optional[Tuple[Tuple[float, float, int], int, float, float, float]]:
    """Earliest feasible gap using the reviewed transition-dependent setup."""
    rows = sorted(machine_rows, key=lambda row: float(row["start_sec"]))
    job = jobs[job_index]
    best = None
    for position in range(len(rows) + 1):
        previous = rows[position - 1] if position > 0 else None
        following = rows[position] if position < len(rows) else None

        lower = float(earliest_start)
        setup_before = 0.0
        if previous is not None:
            previous_job = jobs[int(previous["_idx"])]
            setup_before = float(
                transition_setup_v4(previous_job, job, machine, plant)
            )
            lower = max(lower, float(previous["end_sec"]) + setup_before)

        upper = float(latest_finish)
        setup_after = 0.0
        if following is not None:
            following_job = jobs[int(following["_idx"])]
            setup_after = float(
                transition_setup_v4(job, following_job, machine, plant)
            )
            upper = min(upper, float(following["start_sec"]) - setup_after)

        for shift_index, shift in enumerate(shifts):
            shift_start = float(shift["start_sec"])
            shift_end = float(shift["end_sec"])
            start = max(shift_start, lower)
            end = start + float(duration)
            if end > shift_end + 1e-9 or end > upper + 1e-9:
                continue

            incremental_setup = setup_before + setup_after
            if previous is not None and following is not None:
                incremental_setup -= float(
                    transition_setup_v4(
                        jobs[int(previous["_idx"])],
                        jobs[int(following["_idx"])],
                        machine,
                        plant,
                    )
                )
            key = (end, max(0.0, incremental_setup), position)
            candidate = (
                key,
                shift_index,
                start,
                end,
                incremental_setup,
            )
            if best is None or candidate[0] < best[0]:
                best = candidate
    return best


def _drop_key(
    index: int,
    jobs: List[Job],
    service_critical: Set[int],
    critical_tail,
) -> Tuple[bool, bool, int, float]:
    return (
        index in service_critical,
        bool(jobs[index].mandatory),
        int(jobs[index].qty),
        float(critical_tail(index)),
    )


def heuristic_solve_v4(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    *,
    seed: int | None = None,
) -> SolveResult:
    """One constructive v4 schedule with native pairwise transition setup.

    Candidate portfolio selection and exact recovery-area ranking live in
    ``v4_runtime.solve_v4_heuristic``. This function intentionally builds one atomic
    candidate so each restart can be compared by the same v4 policy key.
    """
    started = time.perf_counter()
    prepared = prepare_operational_scenario(scenario)
    working = normalized_scenario(prepared)
    jobs, precedence, _, warnings = generate_jobs(plant, working)
    if not jobs:
        return SolveResult(
            "NO_JOBS",
            True,
            0.0,
            None,
            0.0,
            "No production jobs requested",
            [],
            [],
            {"engine": "v4_gap_insertion_native_setup", "warnings": warnings},
        )

    job_id_to_index = {job.id: i for i, job in enumerate(jobs)}
    predecessors: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    successors: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    for upstream_id, downstream_id in precedence:
        if upstream_id not in job_id_to_index or downstream_id not in job_id_to_index:
            continue
        upstream = job_id_to_index[upstream_id]
        downstream = job_id_to_index[downstream_id]
        if upstream not in predecessors[downstream]:
            predecessors[downstream].append(upstream)
            successors[upstream].append(downstream)

    machines = list(plant["machines"])
    shifts = {
        machine: effective_shifts(working, machine)
        for machine in machines
    }
    eligible = {
        i: feasible_machines(job, plant, working)
        for i, job in enumerate(jobs)
    }
    durations = {
        (i, machine): machine_duration(jobs[i], machine, plant)
        for i in range(len(jobs))
        for machine in eligible[i]
    }
    min_processing = {
        i: min(
            (durations[i, machine] for machine in eligible[i]),
            default=10**12,
        )
        for i in range(len(jobs))
    }

    service_critical = _service_critical_indices(
        jobs, predecessors, plant, working
    )
    default_due = int(
        working.get("default_due_sec", working["horizon_sec"])
    )
    product_due = {
        str(product): int(value)
        for product, value in working.get("due_by_product_sec", {}).items()
    }
    due_for = {
        i: int(
            jobs[i].due_sec
            if jobs[i].due_sec is not None
            else product_due.get(str(jobs[i].product), default_due)
        )
        for i in range(len(jobs))
    }

    tail_cache: Dict[int, float] = {}

    def critical_tail(index: int) -> float:
        if index in tail_cache:
            return tail_cache[index]
        if not successors[index]:
            tail_cache[index] = float(
                jobs[index].age_after_sec if jobs[index].due_sec is not None else 0
            )
            return tail_cache[index]
        candidates = []
        for downstream in successors[index]:
            process = min_processing[downstream]
            if process >= 10**11:
                continue
            candidates.append(
                float(precedence_lag(jobs[index], jobs[downstream], plant))
                + float(process)
                + critical_tail(downstream)
            )
        tail_cache[index] = max(candidates, default=0.0)
        return tail_cache[index]

    for i in range(len(jobs)):
        critical_tail(i)

    rng = random.Random(
        int(seed if seed is not None else working.get("heuristic_seed", 1405))
    )
    lookahead = float(working.get("heuristic_lookahead_sec", 3600))
    fixed = frozen_job_specs(working)
    baseline = baseline_job_map(working)

    scheduled: Dict[int, Dict[str, Any]] = {}
    machine_rows: Dict[str, List[Dict[str, Any]]] = {
        machine: [] for machine in machines
    }
    dropped: Set[int] = set()
    remaining: Set[int] = set(range(len(jobs)))
    fixed_error = False

    for job_id, spec in fixed.items():
        if job_id not in job_id_to_index:
            warnings.append(f"fixed/frozen job id not generated: {job_id}")
            fixed_error = True
            continue
        i = job_id_to_index[job_id]
        if "machine" not in spec or "start_sec" not in spec:
            fixed_error = True
            continue
        machine = str(spec["machine"])
        if machine not in eligible[i]:
            fixed_error = True
            continue
        start = float(spec["start_sec"])
        end = start + float(durations[i, machine])
        shift_index = next(
            (
                idx
                for idx, shift in enumerate(shifts[machine])
                if start >= float(shift["start_sec"]) - 1e-9
                and end <= float(shift["end_sec"]) + 1e-9
            ),
            None,
        )
        if shift_index is None:
            fixed_error = True
            continue
        record = {
            "machine": machine,
            "shift_index": shift_index,
            "start_sec": start,
            "end_sec": end,
            "_idx": i,
            "fixed": True,
        }
        scheduled[i] = record
        machine_rows[machine].append(record)
        remaining.discard(i)

    for machine in machines:
        machine_rows[machine].sort(key=lambda row: float(row["start_sec"]))
        for left, right in zip(
            machine_rows[machine], machine_rows[machine][1:]
        ):
            first = jobs[int(left["_idx"])]
            second = jobs[int(right["_idx"])]
            required = float(left["end_sec"]) + float(
                transition_setup_v4(first, second, machine, plant)
            )
            if float(right["start_sec"]) + 1e-9 < required:
                fixed_error = True

    while remaining:
        invalid = [
            i for i in remaining if any(pred in dropped for pred in predecessors[i])
        ]
        for i in invalid:
            dropped.add(i)
            remaining.remove(i)
        if not remaining:
            break

        ready = [
            i
            for i in remaining
            if all(pred in scheduled for pred in predecessors[i])
        ]
        if not ready:
            i = min(
                remaining,
                key=lambda idx: _drop_key(
                    idx, jobs, service_critical, critical_tail
                ),
            )
            dropped.add(i)
            remaining.remove(i)
            continue

        candidates = []
        infeasible = []
        for i in ready:
            job = jobs[i]
            release = float(job.release_sec)
            for pred in predecessors[i]:
                release = max(
                    release,
                    float(scheduled[pred]["end_sec"])
                    + float(precedence_lag(jobs[pred], job, plant)),
                )

            latest_finish = float("inf")
            for successor in successors[i]:
                if successor in scheduled:
                    latest_finish = min(
                        latest_finish,
                        float(scheduled[successor]["start_sec"])
                        - float(precedence_lag(job, jobs[successor], plant)),
                    )

            best_place = None
            for machine in eligible[i]:
                slot = _find_insertion_slot_v4(
                    machine,
                    i,
                    jobs,
                    machine_rows[machine],
                    shifts[machine],
                    release,
                    latest_finish,
                    durations[i, machine],
                    plant,
                )
                if slot is None:
                    continue
                _, shift_index, start, end, incremental_setup = slot
                baseline_spec = baseline.get(job.id, {})
                machine_change = int(
                    bool(baseline_spec.get("machine"))
                    and str(baseline_spec.get("machine")) != machine
                )
                start_deviation = (
                    abs(start - float(baseline_spec["start_sec"]))
                    if "start_sec" in baseline_spec
                    else 0.0
                )
                dynamic_slack = float(due_for[i]) - (
                    float(end) + float(critical_tail(i))
                )
                jitter = rng.random() * max(1.0, min(lookahead, 3600.0))
                key = (
                    0 if i in service_critical else 1,
                    dynamic_slack + jitter,
                    machine_change,
                    start_deviation,
                    max(0.0, float(incremental_setup)),
                    float(end),
                    machine,
                )
                candidate = (
                    key,
                    machine,
                    shift_index,
                    start,
                    end,
                )
                if best_place is None or candidate[0] < best_place[0]:
                    best_place = candidate

            if best_place is None:
                infeasible.append(i)
            else:
                candidates.append((best_place[0], i, best_place))

        infeasible_service = [
            i for i in infeasible if i in service_critical
        ]
        if infeasible_service:
            i = min(
                infeasible_service,
                key=lambda idx: _drop_key(
                    idx, jobs, service_critical, critical_tail
                ),
            )
            dropped.add(i)
            remaining.remove(i)
            continue

        if not candidates:
            i = min(
                infeasible or ready,
                key=lambda idx: _drop_key(
                    idx, jobs, service_critical, critical_tail
                ),
            )
            dropped.add(i)
            remaining.remove(i)
            continue

        candidates.sort(key=lambda item: item[0])
        chosen_pool = [
            row for row in candidates if row[1] in service_critical
        ] or candidates
        earliest_end = min(row[2][4] for row in chosen_pool)
        near = [
            row
            for row in chosen_pool
            if row[2][4] <= earliest_end + lookahead
        ]
        near.sort(key=lambda item: item[0])
        _, i, place = near[0]
        _, machine, shift_index, start, end = place
        record = {
            "machine": machine,
            "shift_index": shift_index,
            "start_sec": start,
            "end_sec": end,
            "_idx": i,
            "fixed": False,
        }
        scheduled[i] = record
        machine_rows[machine].append(record)
        machine_rows[machine].sort(key=lambda row: float(row["start_sec"]))
        remaining.remove(i)

    rows: List[Dict[str, Any]] = []
    total_tardiness = 0.0
    baseline_start_deviation = 0.0
    baseline_machine_changes = 0
    for i, record in scheduled.items():
        job = jobs[i]
        due = job.due_sec if job.due_sec is not None else due_for[i]
        tardiness = (
            max(
                0.0,
                float(record["end_sec"]) + float(job.age_after_sec) - float(due),
            )
            if job.due_sec is not None
            else 0.0
        )
        total_tardiness += tardiness

        baseline_spec = baseline.get(job.id, {})
        if "start_sec" in baseline_spec:
            baseline_start_deviation += abs(
                float(record["start_sec"]) - float(baseline_spec["start_sec"])
            )
        if (
            baseline_spec.get("machine")
            and str(baseline_spec.get("machine")) != str(record["machine"])
        ):
            baseline_machine_changes += 1

        rows.append(
            {
                "job_id": job.id,
                "product": job.product,
                "stage": job.stage_index + 1,
                "compound": job.compound,
                "type": job.compound_type,
                "qty_batches": job.qty,
                "machine": record["machine"],
                "shift_index": record["shift_index"],
                "start_sec": round(float(record["start_sec"]), 3),
                "end_sec": round(float(record["end_sec"]), 3),
                "duration_sec": round(
                    float(record["end_sec"]) - float(record["start_sec"]), 3
                ),
                "ready_after_age_sec": round(
                    float(record["end_sec"]) + float(job.age_after_sec), 3
                ),
                "due_sec": job.due_sec,
                "tardiness_sec": round(tardiness, 3),
                "source": job.source,
                "fixed": bool(record.get("fixed", False)),
            }
        )

    rows.sort(
        key=lambda row: (
            str(row["machine"]),
            float(row["start_sec"]),
            str(row["compound"]),
        )
    )
    unscheduled = [
        {
            "job_id": jobs[i].id,
            "compound": jobs[i].compound,
            "qty": jobs[i].qty,
            "product": jobs[i].product,
            "reason": "capacity/precedence",
        }
        for i in sorted(dropped)
    ]
    missing_batches = sum(int(jobs[i].qty) for i in dropped)
    mandatory_missing = sum(
        int(jobs[i].qty) for i in dropped if bool(jobs[i].mandatory)
    )
    makespan = max(
        (float(row["end_sec"]) for row in rows),
        default=0.0,
    )
    sequence_setup = 0.0
    for machine, machine_schedule in machine_rows.items():
        ordered = sorted(
            machine_schedule, key=lambda row: float(row["start_sec"])
        )
        for left, right in zip(ordered, ordered[1:]):
            sequence_setup += float(
                transition_setup_v4(
                    jobs[int(left["_idx"])],
                    jobs[int(right["_idx"])],
                    machine,
                    plant,
                )
            )

    success = mandatory_missing == 0 and not fixed_error
    status = "HEURISTIC_V4_FEASIBLE" if success else "HEURISTIC_V4_INFEASIBLE"
    scalar = (
        float(missing_batches) * 1_000_000_000.0
        + float(total_tardiness)
        + float(sequence_setup)
        + float(makespan) * 1e-3
    )
    return SolveResult(
        status,
        success,
        scalar,
        None,
        time.perf_counter() - started,
        (
            "Native v4 gap-insertion candidate with explicit pairwise transition "
            "setup, service-first construction and current generated-job routes; "
            "exact optimality not claimed"
        ),
        rows,
        unscheduled,
        {
            "engine": "v4_gap_insertion_native_setup",
            "n_jobs": len(jobs),
            "scheduled_jobs": len(rows),
            "unscheduled_jobs": len(unscheduled),
            "unscheduled_batches": missing_batches,
            "mandatory_unscheduled_batches": mandatory_missing,
            "service_critical_jobs": len(service_critical),
            "total_tardiness_sec": round(total_tardiness, 3),
            "sequence_setup_sec": round(sequence_setup, 3),
            "makespan_sec": round(makespan, 3),
            "baseline_start_deviation_sec": round(
                baseline_start_deviation, 3
            ),
            "baseline_machine_changes": baseline_machine_changes,
            "fixed_error": fixed_error,
            "warnings": list(warnings),
            "transition_setup_native": True,
        },
    )
