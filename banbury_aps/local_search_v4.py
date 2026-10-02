"""Policy-native local improvement for the reviewed hierarchical_v4 runtime."""

from __future__ import annotations

import time
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .capacity_policy import overtime_tier_usage
from .core import Job, SolveResult, generate_jobs, machine_duration
from .objective_policy_v4 import ObjectiveAudit
from .preprocess import (
    feasible_machines,
    frozen_job_specs,
    normalized_scenario,
)
from .scenario_policy import prepare_operational_scenario
from .search_budget import budget_snapshot, deadline_reached, resolve_search_deadline
from .time_bounds import precedence_lag
from .v4_policy_runtime import hierarchical_objective_v4_runtime, transition_setup_v4
from .v4_scenario import prepare_v4_runtime_scenario


@dataclass
class _V4LocalContext:
    working: Dict[str, Any]
    jobs: List[Job]
    jobs_by_id: Dict[str, Job]
    precedence: List[Tuple[str, str]]
    fixed: Dict[str, Dict[str, Any]]
    feasible_by_id: Dict[str, Tuple[str, ...]]
    duration_by_job_machine: Dict[Tuple[str, str], int]


def _find_capacity_slot(
    shifts: List[Dict[str, Any]], earliest: float, duration: int
) -> Optional[Tuple[int, float, float]]:
    for shift_index, shift in enumerate(shifts):
        start = max(float(shift["start_sec"]), float(earliest))
        end = start + float(duration)
        if end <= float(shift["end_sec"]) + 1e-9:
            return shift_index, start, end
    return None


def _prepared_working(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    v4 = prepare_v4_runtime_scenario(plant, scenario)
    return normalized_scenario(prepare_operational_scenario(v4))


def _build_context(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> _V4LocalContext:
    working = _prepared_working(plant, scenario)
    jobs, precedence, _, _ = generate_jobs(plant, working)
    jobs_by_id = {job.id: job for job in jobs}
    fixed = frozen_job_specs(working)
    feasible_by_id: Dict[str, Tuple[str, ...]] = {}
    duration_by_job_machine: Dict[Tuple[str, str], int] = {}
    for job in jobs:
        machines = tuple(feasible_machines(job, plant, working))
        feasible_by_id[job.id] = machines
        for machine in machines:
            duration_by_job_machine[job.id, machine] = machine_duration(
                job, machine, plant
            )
    return _V4LocalContext(
        working=working,
        jobs=jobs,
        jobs_by_id=jobs_by_id,
        precedence=list(precedence),
        fixed=fixed,
        feasible_by_id=feasible_by_id,
        duration_by_job_machine=duration_by_job_machine,
    )


def _evaluate_with_context(
    plant: Dict[str, Any],
    context: _V4LocalContext,
    scheduled_ids: set[str],
    sequences: Dict[str, List[str]],
    assignment: Dict[str, str],
    unscheduled: List[Dict[str, Any]],
):
    jobs_by_id = context.jobs_by_id
    if not scheduled_ids <= set(jobs_by_id):
        return None

    predecessors: Dict[str, List[Tuple[str, float]]] = {
        job_id: [] for job_id in scheduled_ids
    }
    successors: Dict[str, List[str]] = {job_id: [] for job_id in scheduled_ids}

    def add_edge(upstream: str, downstream: str, lag: float) -> None:
        if upstream not in scheduled_ids or downstream not in scheduled_ids:
            return
        predecessors[downstream].append((upstream, float(lag)))
        successors[upstream].append(downstream)

    for upstream, downstream in context.precedence:
        if downstream in scheduled_ids and upstream not in scheduled_ids:
            return None
        if upstream in scheduled_ids and downstream in scheduled_ids:
            add_edge(
                upstream,
                downstream,
                precedence_lag(
                    jobs_by_id[upstream], jobs_by_id[downstream], plant
                ),
            )

    for machine, sequence in sequences.items():
        seen = set()
        for job_id in sequence:
            if (
                job_id in seen
                or job_id not in jobs_by_id
                or assignment.get(job_id) != machine
            ):
                return None
            seen.add(job_id)
        for left, right in zip(sequence, sequence[1:]):
            add_edge(
                left,
                right,
                transition_setup_v4(
                    jobs_by_id[left], jobs_by_id[right], machine, plant
                ),
            )

    if set(assignment) != scheduled_ids:
        return None
    flattened = [job_id for seq in sequences.values() for job_id in seq]
    if set(flattened) != scheduled_ids or len(flattened) != len(scheduled_ids):
        return None

    indegree = {
        job_id: len(predecessors[job_id]) for job_id in scheduled_ids
    }
    ready = sorted(job_id for job_id, value in indegree.items() if value == 0)
    rows_by_id: Dict[str, Dict[str, Any]] = {}
    processed = 0

    while ready:
        job_id = ready.pop(0)
        processed += 1
        job = jobs_by_id[job_id]
        machine = assignment[job_id]
        if machine not in context.feasible_by_id.get(job_id, ()):
            return None
        duration = context.duration_by_job_machine.get((job_id, machine))
        if duration is None:
            return None
        earliest = float(job.release_sec)
        for predecessor, lag in predecessors[job_id]:
            row = rows_by_id.get(predecessor)
            if row is None:
                return None
            earliest = max(earliest, float(row["end_sec"]) + float(lag))

        fixed_spec = context.fixed.get(job_id, {})
        if "machine" in fixed_spec and str(fixed_spec["machine"]) != machine:
            return None
        shifts = list(context.working.get("shifts", {}).get(machine, []))
        if "start_sec" in fixed_spec:
            start = float(fixed_spec["start_sec"])
            end = start + float(duration)
            if earliest > start + 1e-6:
                return None
            shift_index = next(
                (
                    index
                    for index, shift in enumerate(shifts)
                    if start >= float(shift["start_sec"]) - 1e-9
                    and end <= float(shift["end_sec"]) + 1e-9
                ),
                None,
            )
            if shift_index is None:
                return None
        else:
            slot = _find_capacity_slot(shifts, earliest, duration)
            if slot is None:
                return None
            shift_index, start, end = slot

        tardiness = 0.0
        if job.due_sec is not None:
            tardiness = max(
                0.0,
                end + float(job.age_after_sec) - float(job.due_sec),
            )
        rows_by_id[job_id] = {
            "job_id": job.id,
            "product": job.product,
            "stage": job.stage_index + 1,
            "compound": job.compound,
            "type": job.compound_type,
            "qty_batches": job.qty,
            "machine": machine,
            "shift_index": shift_index,
            "start_sec": round(start, 3),
            "end_sec": round(end, 3),
            "duration_sec": round(end - start, 3),
            "ready_after_age_sec": round(end + float(job.age_after_sec), 3),
            "due_sec": job.due_sec,
            "tardiness_sec": round(tardiness, 3),
            "source": job.source,
            "fixed": job_id in context.fixed,
        }
        for successor in successors[job_id]:
            indegree[successor] -= 1
            if indegree[successor] == 0:
                ready.append(successor)
        ready.sort()

    if processed != len(scheduled_ids):
        return None

    rows = sorted(
        rows_by_id.values(),
        key=lambda row: (
            str(row["machine"]),
            float(row["start_sec"]),
            str(row["compound"]),
        ),
    )
    overtime_cost, overtime_detail = overtime_tier_usage(
        rows, context.working
    )
    audit: ObjectiveAudit = hierarchical_objective_v4_runtime(
        rows,
        unscheduled,
        jobs_by_id,
        plant,
        context.working,
        overtime_cost=overtime_cost,
    )
    return rows, (0.0, *audit.key), audit.metrics, overtime_detail, context.working


def _evaluate_v4_sequences(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    scheduled_ids: set[str],
    sequences: Dict[str, List[str]],
    assignment: Dict[str, str],
    unscheduled: List[Dict[str, Any]],
):
    """Public-to-tests wrapper that builds one immutable evaluation context."""
    context = _build_context(plant, scenario)
    return _evaluate_with_context(
        plant,
        context,
        scheduled_ids,
        sequences,
        assignment,
        unscheduled,
    )


def improve_schedule_v4(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    base: SolveResult,
) -> SolveResult:
    """Deterministic relocation/cross-machine search ranked by hierarchical_v4."""
    if not base.success or not base.schedule:
        return base

    started = time.perf_counter()
    deadline = resolve_search_deadline(scenario, started_perf=started)
    if deadline_reached(deadline):
        out = deepcopy(base)
        out.kpis["v4_local_search"] = {
            "attempted": False,
            "accepted_moves": 0,
            "evaluations": 0,
            "reason": "deadline_expired_before_initial_evaluation",
            "objective_semantics": "hierarchical_v4",
            "search_budget": budget_snapshot(deadline, started_perf=started),
        }
        return out

    sequences: Dict[str, List[str]] = {
        machine: [] for machine in plant["machines"]
    }
    assignment: Dict[str, str] = {}
    for machine in plant["machines"]:
        machine_rows = sorted(
            [row for row in base.schedule if row.get("machine") == machine],
            key=lambda row: float(row["start_sec"]),
        )
        sequences[machine] = [str(row["job_id"]) for row in machine_rows]
        for row in machine_rows:
            assignment[str(row["job_id"])] = str(machine)

    scheduled_ids = set(assignment)
    context = _build_context(plant, scenario)
    fixed_ids = set(context.fixed)
    unscheduled = list(base.unscheduled)

    current = _evaluate_with_context(
        plant, context, scheduled_ids, sequences, assignment, unscheduled
    )
    if current is None:
        return base
    rows, current_key, current_metrics, current_overtime, _ = current
    initial_key = current_key
    initial_metrics = dict(current_metrics)

    radius = max(1, int(context.working.get("local_search_radius", 8)))
    max_passes = max(1, int(context.working.get("local_search_passes", 6)))
    evaluations = 0
    accepted_moves = 0
    budget_exhausted = False

    def can_evaluate() -> bool:
        nonlocal budget_exhausted
        if deadline_reached(deadline):
            budget_exhausted = True
            return False
        return True

    for _ in range(max_passes):
        if not can_evaluate():
            break
        best = None
        best_key = current_key
        for machine, sequence in sequences.items():
            n = len(sequence)
            for old_position, job_id in enumerate(list(sequence)):
                if not can_evaluate():
                    break
                if job_id in fixed_ids:
                    continue
                lo = max(0, old_position - radius)
                hi = min(n - 1, old_position + radius)
                for new_position in range(lo, hi + 1):
                    if new_position == old_position or not can_evaluate():
                        continue
                    candidate_sequence = list(sequence)
                    candidate_sequence.pop(old_position)
                    candidate_sequence.insert(new_position, job_id)
                    candidate_sequences = {
                        key: list(value) for key, value in sequences.items()
                    }
                    candidate_sequences[machine] = candidate_sequence
                    evaluated = _evaluate_with_context(
                        plant,
                        context,
                        scheduled_ids,
                        candidate_sequences,
                        assignment,
                        unscheduled,
                    )
                    evaluations += 1
                    if evaluated is None:
                        continue
                    candidate_key = evaluated[1]
                    if candidate_key < best_key:
                        best_key = candidate_key
                        best = (machine, candidate_sequence, evaluated)
        if best is None:
            break
        machine, sequence, evaluated = best
        sequences[machine] = sequence
        rows, current_key, current_metrics, current_overtime, _ = evaluated
        accepted_moves += 1

    if bool(context.working.get("local_search_cross_machine", True)) and can_evaluate():
        best = None
        best_key = current_key
        for job_id in sorted(scheduled_ids):
            if not can_evaluate():
                break
            if job_id in fixed_ids:
                continue
            job = context.jobs_by_id[job_id]
            old_machine = assignment[job_id]
            for new_machine in context.feasible_by_id.get(job_id, ()):
                if not can_evaluate():
                    break
                if new_machine == old_machine:
                    continue
                old_sequence = list(sequences[old_machine])
                old_sequence.remove(job_id)
                for position in range(len(sequences[new_machine]) + 1):
                    if not can_evaluate():
                        break
                    target_sequence = list(sequences[new_machine])
                    target_sequence.insert(position, job_id)
                    candidate_sequences = {
                        key: list(value) for key, value in sequences.items()
                    }
                    candidate_sequences[old_machine] = old_sequence
                    candidate_sequences[new_machine] = target_sequence
                    candidate_assignment = dict(assignment)
                    candidate_assignment[job_id] = new_machine
                    evaluated = _evaluate_with_context(
                        plant,
                        context,
                        scheduled_ids,
                        candidate_sequences,
                        candidate_assignment,
                        unscheduled,
                    )
                    evaluations += 1
                    if evaluated is None:
                        continue
                    candidate_key = evaluated[1]
                    if candidate_key < best_key:
                        best_key = candidate_key
                        best = (
                            old_machine,
                            new_machine,
                            job_id,
                            old_sequence,
                            target_sequence,
                            candidate_assignment,
                            evaluated,
                        )
        if best is not None:
            (
                old_machine,
                new_machine,
                job_id,
                old_sequence,
                target_sequence,
                candidate_assignment,
                evaluated,
            ) = best
            sequences[old_machine] = old_sequence
            sequences[new_machine] = target_sequence
            assignment = candidate_assignment
            rows, current_key, current_metrics, current_overtime, _ = evaluated
            accepted_moves += 1

    elapsed = time.perf_counter() - started
    out = deepcopy(base)
    out.solve_seconds = float(base.solve_seconds) + elapsed
    snapshot = budget_snapshot(deadline, started_perf=started)
    snapshot["budget_exhausted"] = budget_exhausted or bool(
        snapshot["deadline_reached"]
    )

    if current_key >= initial_key:
        out.kpis["v4_local_search"] = {
            "attempted": True,
            "accepted_moves": 0,
            "evaluations": evaluations,
            "initial_key": list(initial_key),
            "final_key": list(initial_key),
            "objective_semantics": "hierarchical_v4",
            "cached_evaluation_context": True,
            "search_budget": snapshot,
        }
        return out

    missing_batches = sum(float(row.get("qty", 0) or 0) for row in unscheduled)
    out.schedule = rows
    out.objective = (
        missing_batches * 1_000_000_000.0
        + float(current_metrics.get("total_tardiness_sec", 0.0))
        + float(current_metrics.get("sequence_setup_sec", 0.0))
        + float(current_metrics.get("makespan_sec", 0.0)) * 1e-3
    )
    out.status = "HEURISTIC_V4_LOCAL_IMPROVED"
    out.message = (
        "Validated incumbent improved by native hierarchical_v4 relocation search"
    )
    out.kpis.update(
        {
            "total_tardiness_sec": round(
                float(current_metrics.get("total_tardiness_sec", 0.0)), 3
            ),
            "makespan_sec": round(
                float(current_metrics.get("makespan_sec", 0.0)), 3
            ),
            "sequence_setup_sec": round(
                float(current_metrics.get("sequence_setup_sec", 0.0)), 3
            ),
            "heavy_adjacencies": int(
                current_metrics.get("heavy_adjacencies", 0)
            ),
            "baseline_start_deviation_sec": round(
                float(current_metrics.get("baseline_start_deviation_sec", 0.0)), 3
            ),
            "baseline_machine_changes": int(
                current_metrics.get("baseline_machine_changes", 0)
            ),
        }
    )
    out.kpis["policy_objective_v4"] = {
        **current_metrics,
        "available": True,
        "lexicographic_key": list(current_key[1:]),
        "shift_extension": current_overtime,
    }
    out.kpis["v4_local_search"] = {
        "attempted": True,
        "accepted_moves": accepted_moves,
        "evaluations": evaluations,
        "initial_key": list(initial_key),
        "final_key": list(current_key),
        "initial_policy_metrics": initial_metrics,
        "final_policy_metrics": current_metrics,
        "objective_semantics": "hierarchical_v4",
        "cached_evaluation_context": True,
        "search_budget": snapshot,
    }
    return out
