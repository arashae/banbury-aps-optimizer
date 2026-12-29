from __future__ import annotations

from copy import deepcopy
import time
from typing import Any, Dict

from .core import SolveResult
from .local_search import _evaluate_sequences
from .preprocess import frozen_job_specs


def improve_pair_swaps(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    base: SolveResult,
) -> SolveResult:
    """Deterministic pair-swap search on each machine sequence.

    This neighborhood can escape a one-insertion local optimum because two distant
    priorities move simultaneously. Every candidate is evaluated by the same full
    feasibility reconstruction used by the primary local search.
    """
    started = time.time()
    if not base.success or not base.schedule:
        return base

    sequences = {
        machine: [
            row["job_id"]
            for row in sorted(
                [r for r in base.schedule if r["machine"] == machine],
                key=lambda r: float(r["start_sec"]),
            )
        ]
        for machine in plant["machines"]
    }
    assignment = {row["job_id"]: row["machine"] for row in base.schedule}
    scheduled_ids = set(assignment)
    fixed_ids = set(frozen_job_specs(scenario))
    unscheduled = base.unscheduled

    current = _evaluate_sequences(
        plant, scenario, scheduled_ids, sequences, assignment, unscheduled
    )
    if current is None:
        return base
    rows, current_score, parts, metrics = current
    initial_score = current_score
    initial_metrics = dict(metrics)

    evaluations = 0
    accepted = 0
    max_passes = int(scenario.get("pair_swap_passes", 3))
    max_distance = int(scenario.get("pair_swap_max_distance", 0))

    for _ in range(max_passes):
        best = None
        best_score = current_score
        for machine, sequence in sequences.items():
            n = len(sequence)
            for left in range(n):
                if sequence[left] in fixed_ids:
                    continue
                right_max = n if max_distance <= 0 else min(n, left + max_distance + 1)
                for right in range(left + 1, right_max):
                    if sequence[right] in fixed_ids:
                        continue
                    candidate = list(sequence)
                    candidate[left], candidate[right] = candidate[right], candidate[left]
                    candidate_sequences = dict(sequences)
                    candidate_sequences[machine] = candidate
                    evaluated = _evaluate_sequences(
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
                    _, score, _, _ = evaluated
                    if score + 1e-6 < best_score:
                        best_score = score
                        best = (machine, candidate, evaluated)
        if best is None:
            break
        machine, candidate, evaluated = best
        sequences[machine] = candidate
        rows, current_score, parts, metrics = evaluated
        accepted += 1

    elapsed = time.time() - started
    if current_score + 1e-6 >= initial_score:
        out = deepcopy(base)
        out.solve_seconds += elapsed
        out.kpis["pair_swap_search"] = {
            "attempted": True,
            "accepted_moves": 0,
            "evaluations": evaluations,
            "initial_score": initial_score,
            "final_score": initial_score,
        }
        return out

    out = deepcopy(base)
    out.schedule = rows
    out.objective = current_score
    out.solve_seconds += elapsed
    out.status = "HEURISTIC_LOCAL_IMPROVED"
    out.message = "Validated incumbent improved by insertion and pair-swap local search"
    out.kpis.update(
        {
            "makespan_sec": round(metrics["makespan_sec"], 3),
            "total_tardiness_sec": round(metrics["total_tardiness_sec"], 3),
            "sequence_setup_sec": round(metrics["sequence_setup_sec"], 3),
            "heavy_adjacencies": int(metrics["heavy_adjacencies"]),
            "baseline_start_deviation_sec": round(
                metrics["baseline_start_deviation_sec"], 3
            ),
            "baseline_machine_changes": int(metrics["baseline_machine_changes"]),
        }
    )
    out.kpis["pair_swap_search"] = {
        "attempted": True,
        "accepted_moves": accepted,
        "evaluations": evaluations,
        "initial_score": initial_score,
        "final_score": current_score,
        "improvement": initial_score - current_score,
        "initial_metrics": initial_metrics,
        "final_metrics": metrics,
        "final_objective_parts": parts,
    }
    return out
