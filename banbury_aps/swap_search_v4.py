"""Pair-swap neighborhood for the reviewed hierarchical_v4 runtime."""

from __future__ import annotations

import time
from copy import deepcopy
from typing import Any, Dict, List

from .core import SolveResult
from .local_search_v4 import _build_context, _evaluate_with_context
from .search_budget import budget_snapshot, deadline_reached, resolve_search_deadline


def improve_pair_swaps_v4(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    base: SolveResult,
) -> SolveResult:
    """Swap two non-frozen jobs and accept only a strict v4 lexicographic gain."""
    if not base.success or not base.schedule:
        return base

    started = time.perf_counter()
    deadline = resolve_search_deadline(scenario, started_perf=started)
    if deadline_reached(deadline):
        out = deepcopy(base)
        out.kpis["v4_pair_swap"] = {
            "attempted": False,
            "accepted_moves": 0,
            "evaluations": 0,
            "reason": "deadline_expired_before_initial_evaluation",
            "objective_semantics": "hierarchical_v4",
            "search_budget": budget_snapshot(deadline, started_perf=started),
        }
        return out

    context = _build_context(plant, scenario)
    sequences: Dict[str, List[str]] = {
        machine: [
            str(row["job_id"])
            for row in sorted(
                [item for item in base.schedule if item.get("machine") == machine],
                key=lambda item: float(item["start_sec"]),
            )
        ]
        for machine in plant["machines"]
    }
    assignment = {
        str(row["job_id"]): str(row["machine"]) for row in base.schedule
    }
    scheduled_ids = set(assignment)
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

    evaluations = 0
    accepted_moves = 0
    budget_exhausted = False
    max_passes = max(1, int(context.working.get("pair_swap_passes", 3)))
    max_distance = int(context.working.get("pair_swap_max_distance", 0))
    if max_distance < 0:
        raise ValueError("pair_swap_max_distance cannot be negative")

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
                    candidate_sequence = list(sequence)
                    candidate_sequence[left], candidate_sequence[right] = (
                        candidate_sequence[right],
                        candidate_sequence[left],
                    )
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
        machine, candidate_sequence, evaluated = best
        sequences[machine] = candidate_sequence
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
        out.kpis["v4_pair_swap"] = {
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
    out.status = "HEURISTIC_V4_PAIR_SWAP_IMPROVED"
    out.message = "Validated incumbent improved by native hierarchical_v4 pair swap"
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
            "heavy_adjacencies": int(current_metrics.get("heavy_adjacencies", 0)),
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
    out.kpis["v4_pair_swap"] = {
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
