"""Policy-safe large-neighborhood search for operational Banbury schedules."""

from __future__ import annotations

from copy import deepcopy
import math
import random
import time
from typing import Any, Dict, List, Mapping, Tuple

from .capacity_policy import overtime_tier_usage
from .core import Job, SolveResult, generate_jobs, transition_setup
from .heuristic import heuristic_solve
from .objective_policy import hierarchical_objective
from .preprocess import frozen_job_specs, normalized_scenario
from .search_budget import (
    budget_snapshot,
    deadline_reached,
    inject_search_deadline,
    resolve_search_deadline,
)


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
        if not bool(row.get("fixed", False))
        and str(row["job_id"]) not in fixed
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
    """Select a related neighborhood; alternate urgency/setup/diversification."""
    mutable = set(_mutable_ids(base, scenario))
    if not mutable:
        return "none", []

    rows = [
        row for row in base.schedule if str(row["job_id"]) in mutable
    ]
    mode = ("tardy", "setup", "product", "machine_block")[iteration % 4]
    selected: List[str] = []

    if mode == "tardy":
        selected = [
            str(row["job_id"])
            for row in sorted(
                rows,
                key=lambda r: (
                    -float(r.get("tardiness_sec", 0.0)),
                    float(r["start_sec"]),
                ),
            )
            if float(row.get("tardiness_sec", 0.0)) > 0
        ][:count]
        if not selected:
            selected = [
                str(row["job_id"])
                for row in sorted(
                    rows,
                    key=lambda r: float(r["end_sec"]),
                    reverse=True,
                )[:count]
            ]

    elif mode == "setup":
        boundaries = []
        by_machine: Dict[str, List[Dict[str, Any]]] = {}
        for row in rows:
            by_machine.setdefault(str(row["machine"]), []).append(row)
        for machine, sequence in by_machine.items():
            sequence.sort(key=lambda r: float(r["start_sec"]))
            for left, right in zip(sequence, sequence[1:]):
                left_job = jobs_by_id[str(left["job_id"])]
                right_job = jobs_by_id[str(right["job_id"])]
                boundaries.append(
                    (
                        transition_setup(
                            left_job, right_job, machine, dict(plant)
                        ),
                        left,
                        right,
                    )
                )
        for _, left, right in sorted(
            boundaries, key=lambda item: item[0], reverse=True
        ):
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
        selected = [
            str(row["job_id"])
            for row in rows
            if str(row["product"]) == product
        ]

    else:
        machine = rng.choice(
            sorted({str(row["machine"]) for row in rows})
        )
        sequence = sorted(
            (row for row in rows if str(row["machine"]) == machine),
            key=lambda row: float(row["start_sec"]),
        )
        start = rng.randrange(len(sequence))
        selected = [
            str(row["job_id"])
            for row in sequence[start : start + count]
        ]

    # Complete a short related set deterministically with the seeded RNG.
    for job_id in rng.sample(list(mutable), k=len(mutable)):
        if len(selected) >= count:
            break
        if job_id not in selected:
            selected.append(job_id)
    return mode, selected[:count]


def improve_large_neighborhood(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    base: SolveResult,
) -> SolveResult:
    """Destroy/reinsert neighborhoods and accept only a non-worse v3 key.

    The repair step fixes every row outside the selected neighborhood at its
    published machine/start and calls the precedence-aware gap-insertion
    constructor. The scenario is normalized *before* regenerating jobs so LNS uses
    exactly the same downtime-split windows, lot IDs and freeze semantics as the
    incumbent produced by the public solver path.
    """
    if (
        not bool(scenario.get("lns_enabled", False))
        or not base.success
        or not base.schedule
    ):
        return base

    started = time.time()
    started_perf = time.perf_counter()
    deadline = resolve_search_deadline(scenario, started_perf=started_perf)
    if deadline_reached(deadline):
        out = deepcopy(base)
        snapshot = budget_snapshot(deadline, started_perf=started_perf)
        snapshot["budget_exhausted"] = True
        out.kpis["large_neighborhood_search"] = {
            "enabled": True,
            "attempted": False,
            "iterations": 0,
            "reason": "deadline_expired_before_initial_evaluation",
            "search_budget": snapshot,
        }
        return out
    working = normalized_scenario(scenario)
    jobs, _, _, _ = generate_jobs(plant, working)
    jobs_by_id = {job.id: job for job in jobs}

    # A stale/mismatched incumbent must never be repaired against a different job
    # universe. Returning it unchanged lets the outer independent validator remain
    # the final safety boundary without crashing LNS internals.
    scheduled_ids = {str(row["job_id"]) for row in base.schedule}
    if not scheduled_ids <= set(jobs_by_id):
        out = deepcopy(base)
        out.kpis["large_neighborhood_search"] = {
            "enabled": True,
            "attempted": False,
            "reason": "incumbent_job_ids_do_not_match_normalized_scenario",
            "unknown_job_ids": sorted(scheduled_ids - set(jobs_by_id)),
        }
        return out

    mutable = _mutable_ids(base, working)
    if len(mutable) < 2:
        return base

    iterations = max(1, int(working.get("lns_iterations", 12)))
    fraction = min(
        0.8,
        max(0.05, float(working.get("lns_destroy_fraction", 0.20))),
    )
    destroy_count = min(
        len(mutable), max(2, int(math.ceil(fraction * len(mutable))))
    )
    rng = random.Random(
        int(working.get("lns_seed", working.get("heuristic_seed", 1405)))
        + 7919
    )

    # Normalization/job regeneration is setup; do not begin the incumbent audit
    # after the deadline has elapsed.
    if deadline_reached(deadline):
        out = deepcopy(base)
        snapshot = budget_snapshot(deadline, started_perf=started_perf)
        snapshot["budget_exhausted"] = True
        out.kpis["large_neighborhood_search"] = {
            "enabled": True,
            "attempted": False,
            "iterations": 0,
            "reason": "deadline_expired_before_initial_evaluation",
            "search_budget": snapshot,
        }
        return out

    incumbent = base
    incumbent_key = _policy_key(
        incumbent, jobs_by_id, plant, working
    )
    attempts = []
    original_fixed = frozen_job_specs(working)
    budget_exhausted = False

    for iteration in range(iterations):
        if deadline_reached(deadline):
            budget_exhausted = True
            break
        mode, destroy = _destroy_set(
            incumbent,
            jobs_by_id,
            destroy_count,
            rng,
            iteration,
            plant,
            working,
        )
        if not destroy:
            break

        destroy_ids = set(destroy)
        repair_scenario = deepcopy(working)
        repair_fixed = {
            job_id: dict(spec) for job_id, spec in original_fixed.items()
        }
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
        inject_search_deadline(repair_scenario, deadline)
        if deadline_reached(deadline):
            budget_exhausted = True
            break

        candidate = heuristic_solve(
            plant, repair_scenario, restarts=1
        )
        if candidate.status == "TIME_LIMIT_NO_INCUMBENT":
            budget_exhausted = True
            break
        candidate_key = _policy_key(
            candidate, jobs_by_id, plant, working
        )
        accepted = candidate_key <= incumbent_key
        attempts.append(
            {
                "iteration": iteration,
                "neighborhood": mode,
                "destroyed_jobs": len(destroy),
                "accepted": accepted,
                "key": list(candidate_key),
            }
        )
        if accepted:
            incumbent, incumbent_key = candidate, candidate_key

    incumbent.kpis["large_neighborhood_search"] = {
        "enabled": True,
        "iterations": len(attempts),
        "destroy_fraction": fraction,
        "destroy_count": destroy_count,
        "elapsed_seconds": round(time.time() - started, 6),
        "selected_key": list(incumbent_key),
        "search_budget": {
            **budget_snapshot(deadline, started_perf=started_perf),
            "budget_exhausted": budget_exhausted
            or deadline_reached(deadline),
        },
        "attempts": attempts,
        "acceptance": "strictly policy-safe: candidate key must not worsen",
        "scenario_semantics": "normalized downtime/freeze/job universe",
    }
    return incumbent
