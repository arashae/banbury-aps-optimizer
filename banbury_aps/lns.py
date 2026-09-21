"""Policy-safe large-neighborhood search for operational Banbury schedules."""

from __future__ import annotations

from copy import deepcopy
import math
import random
import time
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from .capacity_policy import overtime_tier_usage
from .core import Job, SolveResult, generate_jobs, transition_setup
from .heuristic import heuristic_solve
from .objective_policy import hierarchical_objective
from .preprocess import frozen_job_specs


def _policy_key(
    result: SolveResult,
    jobs_by_id: Mapping[str, Job],
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> Tuple[float, ...]:
    overtime_cost, _ = overtime_tier_usage(result.schedule, scenario)
    audit = hierarchical_objective(
        result.schedule,
        result.unscheduled,
        jobs_by_id,
        plant,
        scenario,
        overtime_cost=overtime_cost,
    )
    return (0.0 if result.success else 1.0, *audit.key)


def _mutable_ids(base: SolveResult, scenario: Mapping[str, Any]) -> List[str]:
    fixed = frozen_job_specs(dict(scenario))
    return [
        str(row["job_id"])
        for row in base.schedule
        if not bool(row.get("fixed", False)) and str(row["job_id"]) not in fixed
    ]


def _destroy_set(
    base: SolveResult,
    jobs_by_id: Mapping[str, Job],
    count: int,
    rng: random.Random,
    iteration: int,
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> Tuple[str, List[str]]:
    """Select a related neighborhood; alternate urgency, setup and diversification."""
    mutable = set(_mutable_ids(base, scenario))
    if not mutable:
        return "none", []

    rows = [row for row in base.schedule if str(row["job_id"]) in mutable]
    mode = ("tardy", "setup", "product", "machine_block")[iteration % 4]
    selected: List[str] = []

    if mode == "tardy":
        selected = [
            str(row["job_id"])
            for row in sorted(
                rows,
                key=lambda r: (-float(r.get("tardiness_sec", 0.0)), float(r["start_sec"])),
            )
            if float(row.get("tardiness_sec", 0.0)) > 0
        ][:count]
        # In an on-time schedule, perturb the latest jobs rather than doing nothing.
        if not selected:
            selected = [str(row["job_id"]) for row in sorted(rows, key=lambda r: float(r["end_sec"]), reverse=True)[:count]]

    elif mode == "setup":
        boundaries = []
        by_machine: Dict[str, List[Dict[str, Any]]] = {}
        for row in rows:
            by_machine.setdefault(str(row["machine"]), []).append(row)
        for machine, sequence in by_machine.items():
            sequence.sort(key=lambda r: float(r["start_sec"]))
            for left, right in zip(sequence, sequence[1:]):
                left_job, right_job = jobs_by_id[str(left["job_id"])], jobs_by_id[str(right["job_id"])]
                boundaries.append((transition_setup(left_job, right_job, machine, dict(plant)), left, right))
        for _, left, right in sorted(boundaries, key=lambda x: x[0], reverse=True):
            for row in (left, right):
                if str(row["job_id"]) not in selected:
                    selected.append(str(row["job_id"]))
                    if len(selected) >= count:
                        break
            if len(selected) >= count:
                break

    elif mode == "product":
        anchor = rng.choice(rows)
        product = str(anchor["product"])
        selected = [str(row["job_id"]) for row in rows if str(row["product"]) == product]

    else:
        machine = rng.choice(sorted({str(row["machine"]) for row in rows}))
        sequence = sorted((row for row in rows if str(row["machine"]) == machine), key=lambda r: float(r["start_sec"]))
        start = rng.randrange(len(sequence))
        selected = [str(row["job_id"]) for row in sequence[start : start + count]]

    # Complete a small neighborhood deterministically if the related set is short.
    for job_id in rng.sample(list(mutable), k=len(mutable)):
        if len(selected) >= count:
            break
        if job_id not in selected:
            selected.append(job_id)
    return mode, selected[:count]


def improve_large_neighborhood(
    plant: Dict[str, Any], scenario: Dict[str, Any], base: SolveResult
) -> SolveResult:
    """Destroy/reinsert neighborhoods, accepting only a non-worse policy key.

    The repair step fixes every row outside the chosen neighborhood at its published
    machine/start and calls the existing precedence-aware gap insertion constructor.
    Thus LNS never relies on a permutation decoder that can silently violate aging,
    setup, calendar, downtime or freeze constraints.
    """
    if not bool(scenario.get("lns_enabled", False)) or not base.success or not base.schedule:
        return base

    started = time.time()
    jobs, _, _, _ = generate_jobs(plant, scenario)
    jobs_by_id = {job.id: job for job in jobs}
    mutable = _mutable_ids(base, scenario)
    if len(mutable) < 2:
        return base

    iterations = max(1, int(scenario.get("lns_iterations", 12)))
    fraction = min(0.8, max(0.05, float(scenario.get("lns_destroy_fraction", 0.20))))
    destroy_count = min(len(mutable), max(2, int(math.ceil(fraction * len(mutable)))))
    rng = random.Random(int(scenario.get("lns_seed", scenario.get("heuristic_seed", 1405))) + 7919)

    incumbent = base
    incumbent_key = _policy_key(incumbent, jobs_by_id, plant, scenario)
    attempts = []
    original_fixed = frozen_job_specs(scenario)

    for iteration in range(iterations):
        mode, destroy = _destroy_set(
            incumbent, jobs_by_id, destroy_count, rng, iteration, plant, scenario
        )
        if not destroy:
            break
        destroy_ids = set(destroy)
        repair_scenario = deepcopy(scenario)
        # Preserve immutable commitments and fix the complement at the incumbent.
        repair_fixed = {job_id: dict(spec) for job_id, spec in original_fixed.items()}
        for row in incumbent.schedule:
            job_id = str(row["job_id"])
            if job_id not in destroy_ids:
                repair_fixed[job_id] = {
                    "machine": str(row["machine"]),
                    "start_sec": float(row["start_sec"]),
                }
        repair_scenario["fixed_jobs"] = repair_fixed
        repair_scenario["heuristic_restarts"] = 1
        repair_scenario["heuristic_seed"] = rng.randrange(1, 2**31 - 1)
        candidate = heuristic_solve(plant, repair_scenario, restarts=1)
        candidate_key = _policy_key(candidate, jobs_by_id, plant, scenario)
        accepted = candidate_key <= incumbent_key
        attempts.append({"iteration": iteration, "neighborhood": mode, "destroyed_jobs": len(destroy), "accepted": accepted, "key": list(candidate_key)})
        if accepted:
            incumbent, incumbent_key = candidate, candidate_key

    incumbent.kpis["large_neighborhood_search"] = {
        "enabled": True,
        "iterations": len(attempts),
        "destroy_fraction": fraction,
        "destroy_count": destroy_count,
        "elapsed_seconds": round(time.time() - started, 6),
        "selected_key": list(incumbent_key),
        "attempts": attempts,
        "acceptance": "strictly policy-safe: candidate key must not worsen",
    }
    return incumbent
