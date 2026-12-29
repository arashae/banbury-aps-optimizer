"""Policy-native local improvement for hierarchical_v3 schedules."""

from __future__ import annotations

from copy import deepcopy
import time
from typing import Any, Dict, List

from .capacity_policy import overtime_tier_usage
from .core import SolveResult, generate_jobs
from .local_search import _evaluate_sequences
from .objective_policy import hierarchical_objective
from .preprocess import feasible_machines, frozen_job_specs, normalized_scenario
from .search_budget import budget_snapshot, deadline_reached, resolve_search_deadline


def _deadline_skipped(
    base: SolveResult,
    *,
    kpi_name: str,
    deadline: float | None,
    started_perf: float,
) -> SolveResult:
    """Preserve a valid incumbent when no atomic evaluation may start."""
    out = deepcopy(base)
    snapshot = budget_snapshot(deadline, started_perf=started_perf)
    snapshot["budget_exhausted"] = True
    out.kpis[kpi_name] = {
        "attempted": False,
        "accepted_moves": 0,
        "evaluations": 0,
        "reason": "deadline_expired_before_initial_evaluation",
        "objective_semantics": "hierarchical_v3",
        "search_budget": snapshot,
    }
    return out


def _policy_eval(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    scheduled_ids: set[str],
    sequences: Dict[str, List[str]],
    assignment: Dict[str, str],
    unscheduled: List[Dict[str, Any]],
):
    evaluated = _evaluate_sequences(
        plant,
        scenario,
        scheduled_ids,
        sequences,
        assignment,
        unscheduled,
    )
    if evaluated is None:
        return None

    rows, legacy_score, legacy_parts, legacy_metrics = evaluated
    working = normalized_scenario(scenario)
    jobs, _, _, _ = generate_jobs(plant, working)
    jobs_by_id = {job.id: job for job in jobs}
    overtime_cost, overtime_detail = overtime_tier_usage(rows, scenario)
    audit = hierarchical_objective(
        rows,
        unscheduled,
        jobs_by_id,
        plant,
        scenario,
        overtime_cost=overtime_cost,
    )
    key = (0.0, *audit.key)
    return (
        rows,
        legacy_score,
        legacy_parts,
        legacy_metrics,
        key,
        audit.metrics,
        overtime_detail,
    )


def improve_schedule_hierarchical(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    base: SolveResult,
) -> SolveResult:
    """Relocation/cross-machine search ranked directly by hierarchical_v3.

    Every candidate is rebuilt by the same feasibility reconstruction used by the
    legacy local search. Candidate evaluation is atomic: once started it completes,
    but no new evaluation is admitted after the shared monotonic deadline.
    """
    started = time.time()
    started_perf = time.perf_counter()
    deadline = resolve_search_deadline(scenario, started_perf=started_perf)
    if not base.success or not base.schedule:
        return base
    if deadline_reached(deadline):
        return _deadline_skipped(
            base,
            kpi_name="hierarchical_local_search",
            deadline=deadline,
            started_perf=started_perf,
        )

    sequences: Dict[str, List[str]] = {
        machine: [] for machine in plant["machines"]
    }
    assignment: Dict[str, str] = {}
    for machine in plant["machines"]:
        rows = sorted(
            [row for row in base.schedule if row["machine"] == machine],
            key=lambda row: float(row["start_sec"]),
        )
        sequences[machine] = [str(row["job_id"]) for row in rows]
        for row in rows:
            assignment[str(row["job_id"])] = str(machine)

    scheduled_ids = set(assignment)
    fixed_ids = set(frozen_job_specs(scenario))
    unscheduled = list(base.unscheduled)
    # Setup is not an evaluation; re-check immediately before the initial
    # feasibility/objective reconstruction can begin.
    if deadline_reached(deadline):
        return _deadline_skipped(
            base,
            kpi_name="hierarchical_local_search",
            deadline=deadline,
            started_perf=started_perf,
        )

    current = _policy_eval(
        plant, scenario, scheduled_ids, sequences, assignment, unscheduled
    )
    if current is None:
        return base

    (
        rows,
        current_scalar,
        current_parts,
        current_metrics,
        current_key,
        current_policy_metrics,
        current_overtime,
    ) = current
    initial_key = current_key
    initial_scalar = current_scalar
    initial_policy_metrics = dict(current_policy_metrics)

    radius = int(scenario.get("local_search_radius", 10))
    max_passes = int(scenario.get("local_search_passes", 12))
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
            if not can_evaluate():
                break
            n = len(sequence)
            for old_pos, job_id in enumerate(list(sequence)):
                if not can_evaluate():
                    break
                if job_id in fixed_ids:
                    continue
                lo = max(0, old_pos - radius)
                hi = min(n - 1, old_pos + radius)
                for new_pos in range(lo, hi + 1):
                    if new_pos == old_pos:
                        continue
                    if not can_evaluate():
                        break
                    candidate_sequence = list(sequence)
                    candidate_sequence.pop(old_pos)
                    candidate_sequence.insert(new_pos, job_id)
                    candidate_sequences = dict(sequences)
                    candidate_sequences[machine] = candidate_sequence
                    evaluated = _policy_eval(
                        plant,
                        scenario,
                        scheduled_ids,
                        candidate_sequences,
                        assignment,
                        unscheduled,
                    )
                    evaluations += 1
                    if evaluated is None:
                        continue
                    candidate_key = evaluated[4]
                    if candidate_key < best_key:
                        best_key = candidate_key
                        best = (machine, candidate_sequence, evaluated)

        if best is None:
            break

        machine, candidate_sequence, evaluated = best
        sequences[machine] = candidate_sequence
        (
            rows,
            current_scalar,
            current_parts,
            current_metrics,
            current_key,
            current_policy_metrics,
            current_overtime,
        ) = evaluated
        accepted_moves += 1

    if (
        bool(scenario.get("local_search_cross_machine", True))
        and not deadline_reached(deadline)
    ):
        working = normalized_scenario(scenario)
        jobs, _, _, _ = generate_jobs(plant, working)
        jobs_by_id = {job.id: job for job in jobs}
        best = None
        best_key = current_key

        for job_id in sorted(scheduled_ids):
            if not can_evaluate():
                break
            if job_id in fixed_ids:
                continue
            job = jobs_by_id[job_id]
            old_machine = assignment[job_id]
            for new_machine in feasible_machines(job, plant, working):
                if not can_evaluate():
                    break
                if new_machine == old_machine:
                    continue
                old_sequence = list(sequences[old_machine])
                old_sequence.remove(job_id)
                target = sequences[new_machine]
                for pos in range(len(target) + 1):
                    if not can_evaluate():
                        break
                    new_sequence = list(target)
                    new_sequence.insert(pos, job_id)
                    candidate_sequences = dict(sequences)
                    candidate_sequences[old_machine] = old_sequence
                    candidate_sequences[new_machine] = new_sequence
                    candidate_assignment = dict(assignment)
                    candidate_assignment[job_id] = new_machine
                    evaluated = _policy_eval(
                        plant,
                        scenario,
                        scheduled_ids,
                        candidate_sequences,
                        candidate_assignment,
                        unscheduled,
                    )
                    evaluations += 1
                    if evaluated is None:
                        continue
                    candidate_key = evaluated[4]
                    if candidate_key < best_key:
                        best_key = candidate_key
                        best = (
                            old_machine,
                            new_machine,
                            job_id,
                            old_sequence,
                            new_sequence,
                            candidate_assignment,
                            evaluated,
                        )

        if best is not None:
            (
                old_machine,
                new_machine,
                job_id,
                old_sequence,
                new_sequence,
                candidate_assignment,
                evaluated,
            ) = best
            sequences[old_machine] = old_sequence
            sequences[new_machine] = new_sequence
            assignment = candidate_assignment
            (
                rows,
                current_scalar,
                current_parts,
                current_metrics,
                current_key,
                current_policy_metrics,
                current_overtime,
            ) = evaluated
            accepted_moves += 1
    elif deadline_reached(deadline):
        budget_exhausted = True

    elapsed = time.time() - started
    out = deepcopy(base)
    out.solve_seconds = base.solve_seconds + elapsed
    search_budget = budget_snapshot(deadline, started_perf=started_perf)
    search_budget["budget_exhausted"] = budget_exhausted or bool(
        search_budget["deadline_reached"]
    )

    if current_key >= initial_key:
        out.kpis["hierarchical_local_search"] = {
            "attempted": True,
            "accepted_moves": 0,
            "evaluations": evaluations,
            "initial_key": list(initial_key),
            "final_key": list(initial_key),
            "objective_semantics": "hierarchical_v3",
            "search_budget": search_budget,
        }
        return out

    out.schedule = rows
    out.objective = float(current_scalar)
    out.status = "HEURISTIC_HIERARCHICAL_IMPROVED"
    out.message = (
        "Validated incumbent improved by policy-native hierarchical relocation "
        "search"
    )
    out.kpis.update(
        {
            "makespan_sec": round(float(current_metrics["makespan_sec"]), 3),
            "total_tardiness_sec": round(
                float(current_metrics["total_tardiness_sec"]), 3
            ),
            "sequence_setup_sec": round(
                float(current_metrics["sequence_setup_sec"]), 3
            ),
            "heavy_adjacencies": int(current_metrics["heavy_adjacencies"]),
            "baseline_start_deviation_sec": round(
                float(current_metrics["baseline_start_deviation_sec"]), 3
            ),
            "baseline_machine_changes": int(
                current_metrics["baseline_machine_changes"]
            ),
        }
    )
    out.kpis["hierarchical_local_search"] = {
        "attempted": True,
        "accepted_moves": accepted_moves,
        "evaluations": evaluations,
        "initial_key": list(initial_key),
        "final_key": list(current_key),
        "initial_legacy_scalar": float(initial_scalar),
        "final_legacy_scalar": float(current_scalar),
        "initial_policy_metrics": initial_policy_metrics,
        "final_policy_metrics": current_policy_metrics,
        "final_legacy_objective_parts": current_parts,
        "shift_extension": current_overtime,
        "objective_semantics": "hierarchical_v3",
        "search_budget": search_budget,
    }
    return out


def improve_pair_swaps_hierarchical(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    base: SolveResult,
) -> SolveResult:
    """Pair-swap neighborhood selected directly by hierarchical_v3."""
    started = time.time()
    started_perf = time.perf_counter()
    deadline = resolve_search_deadline(scenario, started_perf=started_perf)
    if not base.success or not base.schedule:
        return base
    if deadline_reached(deadline):
        return _deadline_skipped(
            base,
            kpi_name="hierarchical_pair_swap",
            deadline=deadline,
            started_perf=started_perf,
        )

    sequences: Dict[str, List[str]] = {
        machine: [
            str(row["job_id"])
            for row in sorted(
                [item for item in base.schedule if item["machine"] == machine],
                key=lambda item: float(item["start_sec"]),
            )
        ]
        for machine in plant["machines"]
    }
    assignment = {
        str(row["job_id"]): str(row["machine"]) for row in base.schedule
    }
    scheduled_ids = set(assignment)
    fixed_ids = set(frozen_job_specs(scenario))
    unscheduled = list(base.unscheduled)
    if deadline_reached(deadline):
        return _deadline_skipped(
            base,
            kpi_name="hierarchical_pair_swap",
            deadline=deadline,
            started_perf=started_perf,
        )

    current = _policy_eval(
        plant, scenario, scheduled_ids, sequences, assignment, unscheduled
    )
    if current is None:
        return base

    (
        rows,
        current_scalar,
        current_parts,
        current_metrics,
        current_key,
        current_policy_metrics,
        current_overtime,
    ) = current
    initial_key = current_key
    initial_scalar = current_scalar
    initial_policy_metrics = dict(current_policy_metrics)

    evaluations = 0
    accepted = 0
    max_passes = int(scenario.get("pair_swap_passes", 3))
    max_distance = int(scenario.get("pair_swap_max_distance", 0))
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
            if not can_evaluate():
                break
            n = len(sequence)
            for left in range(n):
                if not can_evaluate():
                    break
                if sequence[left] in fixed_ids:
                    continue
                right_max = (
                    n
                    if max_distance <= 0
                    else min(n, left + max_distance + 1)
                )
                for right in range(left + 1, right_max):
                    if not can_evaluate():
                        break
                    if sequence[right] in fixed_ids:
                        continue
                    candidate = list(sequence)
                    candidate[left], candidate[right] = (
                        candidate[right],
                        candidate[left],
                    )
                    candidate_sequences = dict(sequences)
                    candidate_sequences[machine] = candidate
                    evaluated = _policy_eval(
                        plant,
                        scenario,
                        scheduled_ids,
                        candidate_sequences,
                        assignment,
                        unscheduled,
                    )
                    evaluations += 1
                    if evaluated is None:
                        continue
                    candidate_key = evaluated[4]
                    if candidate_key < best_key:
                        best_key = candidate_key
                        best = (machine, candidate, evaluated)

        if best is None:
            break

        machine, candidate, evaluated = best
        sequences[machine] = candidate
        (
            rows,
            current_scalar,
            current_parts,
            current_metrics,
            current_key,
            current_policy_metrics,
            current_overtime,
        ) = evaluated
        accepted += 1

    elapsed = time.time() - started
    out = deepcopy(base)
    out.solve_seconds = base.solve_seconds + elapsed
    search_budget = budget_snapshot(deadline, started_perf=started_perf)
    search_budget["budget_exhausted"] = budget_exhausted or bool(
        search_budget["deadline_reached"]
    )

    if current_key >= initial_key:
        out.kpis["hierarchical_pair_swap"] = {
            "attempted": True,
            "accepted_moves": 0,
            "evaluations": evaluations,
            "initial_key": list(initial_key),
            "final_key": list(initial_key),
            "objective_semantics": "hierarchical_v3",
            "search_budget": search_budget,
        }
        return out

    out.schedule = rows
    out.objective = float(current_scalar)
    out.status = "HEURISTIC_HIERARCHICAL_IMPROVED"
    out.message = (
        "Validated incumbent improved by policy-native hierarchical pair-swap "
        "search"
    )
    out.kpis.update(
        {
            "makespan_sec": round(float(current_metrics["makespan_sec"]), 3),
            "total_tardiness_sec": round(
                float(current_metrics["total_tardiness_sec"]), 3
            ),
            "sequence_setup_sec": round(
                float(current_metrics["sequence_setup_sec"]), 3
            ),
            "heavy_adjacencies": int(current_metrics["heavy_adjacencies"]),
            "baseline_start_deviation_sec": round(
                float(current_metrics["baseline_start_deviation_sec"]), 3
            ),
            "baseline_machine_changes": int(
                current_metrics["baseline_machine_changes"]
            ),
        }
    )
    out.kpis["hierarchical_pair_swap"] = {
        "attempted": True,
        "accepted_moves": accepted,
        "evaluations": evaluations,
        "initial_key": list(initial_key),
        "final_key": list(current_key),
        "initial_legacy_scalar": float(initial_scalar),
        "final_legacy_scalar": float(current_scalar),
        "initial_policy_metrics": initial_policy_metrics,
        "final_policy_metrics": current_policy_metrics,
        "final_legacy_objective_parts": current_parts,
        "shift_extension": current_overtime,
        "objective_semantics": "hierarchical_v3",
        "search_budget": search_budget,
    }
    return out
