from __future__ import annotations

import time
from copy import deepcopy
from typing import Any, Dict, Mapping, Tuple

from .api import generate_jobs, heuristic_solve, validate_result
from .capacity_policy import overtime_tier_usage
from .core import SolveResult
from .local_search_v4 import improve_schedule_v4
from .search_budget import inject_search_deadline
from .swap_search_v4 import improve_pair_swaps_v4
from .v4_policy_runtime import (
    hierarchical_objective_v4_runtime,
    transition_setup_violations,
)
from .v4_reporting import reporting_shift_membership
from .v4_scenario import prepare_v4_runtime_scenario


def _annotate_shift_reporting(
    result: SolveResult,
    scenario: Mapping[str, Any],
) -> None:
    for row in result.schedule:
        reporting = reporting_shift_membership(
            machine=str(row.get("machine", "")),
            start_sec=float(row.get("start_sec", 0) or 0),
            end_sec=float(row.get("end_sec", 0) or 0),
            scenario=scenario,
        )
        row["shift_label"] = reporting["primary_shift_label"]
        row["shift_mode"] = reporting["primary_shift_mode"]
        row["reporting_shift_labels"] = reporting["reporting_shift_labels"]
        row["reporting_shift_modes"] = reporting["reporting_shift_modes"]
        row["reporting_shift_count"] = reporting["reporting_shift_count"]


def _audit_candidate(
    result: SolveResult,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    jobs_by_id: Mapping[str, Any],
) -> Tuple[float, ...]:
    if not result.success:
        return (1.0, *([float("inf")] * 14))

    _annotate_shift_reporting(result, scenario)
    setup_errors = transition_setup_violations(result.schedule, jobs_by_id, plant)
    result.kpis["v4_transition_setup_validation"] = {
        "valid": not setup_errors,
        "error_count": len(setup_errors),
        "errors": setup_errors,
    }
    if setup_errors:
        result.success = False
        result.status = "V4_SETUP_VALIDATION_FAILED"
        result.message += (
            f" | v4 transition setup validation failed with {len(setup_errors)} "
            "error(s)"
        )
        return (1.0, *([float("inf")] * 14))

    overtime_cost, overtime_detail = overtime_tier_usage(result.schedule, scenario)
    audit = hierarchical_objective_v4_runtime(
        result.schedule,
        result.unscheduled,
        jobs_by_id,
        plant,
        scenario,
        overtime_cost=overtime_cost,
    )
    result.kpis["policy_objective_v4"] = {
        **audit.metrics,
        "available": True,
        "lexicographic_key": list(audit.key),
        "shift_extension": overtime_detail,
        "note": (
            "Candidate ranking uses service-horizon shortage, EOD fairness, exact "
            "post-service shortage area, then production utility and operational "
            "criteria. Transition setup is enforced in construction/search and "
            "independently revalidated. Shift labels/modes are reporting metadata. "
            "This is heuristic/search runtime; exact MILP optimality is not claimed."
        ),
    }
    return (0.0, *audit.key)


def _run_improvement_phase(
    *,
    phase_name: str,
    improve,
    plant: Dict[str, Any],
    working: Dict[str, Any],
    best: SolveResult,
    best_key: Tuple[float, ...],
    jobs_by_id: Mapping[str, Any],
    deadline: float,
):
    if not best.success:
        return best, best_key, {
            "phase": phase_name,
            "admitted": False,
            "reason": "no_successful_incumbent",
        }
    if time.perf_counter() >= deadline:
        return best, best_key, {
            "phase": phase_name,
            "admitted": False,
            "reason": "shared_wall_budget_exhausted",
        }

    phase_scenario = deepcopy(working)
    inject_search_deadline(phase_scenario, deadline)
    started = time.perf_counter()
    candidate = improve(plant, phase_scenario, best)
    candidate_key = _audit_candidate(candidate, plant, working, jobs_by_id)
    accepted = candidate.success and candidate_key <= best_key
    row = {
        "phase": phase_name,
        "admitted": True,
        "accepted": bool(accepted),
        "wall_seconds": round(time.perf_counter() - started, 6),
        "key": list(candidate_key),
    }
    if accepted:
        return candidate, candidate_key, row
    return best, best_key, row


def solve_v4_heuristic(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> SolveResult:
    """Executable hierarchical-v4 constructive/hybrid search portfolio."""
    working = prepare_v4_runtime_scenario(plant, scenario)
    if bool(working.get("hard_due_dates", False)):
        raise ValueError(
            "hierarchical_v4 runtime currently has no exact hard-due backend. "
            "Disable hard_due_dates or use hierarchical_v3 exact MILP until the "
            "v4 exact formulation is implemented."
        )

    requested_engine = str(working.get("engine", "auto")).lower()
    if requested_engine == "milp":
        raise ValueError(
            "engine='milp' is not yet supported for hierarchical_v4 because MILP v5 "
            "does not implement service-checkpoint/recovery-area semantics."
        )
    if requested_engine == "matheuristic":
        raise ValueError(
            "engine='matheuristic' is not yet a native hierarchical_v4 backend; "
            "the v4 MILP repair model has not been implemented. Use auto, heuristic, "
            "hybrid or local."
        )
    if requested_engine not in {"auto", "heuristic", "hybrid", "local"}:
        raise ValueError(
            "hierarchical_v4 runtime engine must be auto/heuristic/hybrid/local"
        )

    jobs, _, _, _ = generate_jobs(plant, working)
    jobs_by_id = {job.id: job for job in jobs}
    local_requested = (
        requested_engine in {"hybrid", "local"}
        or (
            requested_engine == "auto"
            and bool(working.get("local_search_enabled", True))
        )
    )
    pair_requested = local_requested and bool(working.get("pair_swap_enabled", True))
    selected_engine_label = (
        "hierarchical_v4_hybrid"
        if local_requested
        else "hierarchical_v4_heuristic_portfolio"
    )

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
            {
                "engine": selected_engine_label,
                "objective_mode": working["objective_mode"],
                "service_horizon_sec": working["service_horizon_sec"],
                "planning_horizon_sec": working["planning_horizon_sec"],
                "v4_runtime": {
                    "requested_engine": requested_engine,
                    "selected_engine": selected_engine_label,
                    "exact_optimality_claimed": False,
                    "joint_Q_formulation_active": False,
                    "native_local_search_available": True,
                    "native_pair_swap_available": True,
                },
            },
        )

    started = time.perf_counter()
    wall_budget = max(0.01, float(working.get("solver_time_limit_sec", 120.0)))
    deadline = started + wall_budget
    base_seed = int(working.get("heuristic_seed", 1405))
    requested_candidates = max(
        1,
        int(
            working.get(
                "hierarchical_v4_candidates",
                working.get("heuristic_restarts", 80),
            )
        ),
    )

    best: SolveResult | None = None
    best_key: Tuple[float, ...] | None = None
    candidate_log = []
    phase_log = []

    for sample in range(requested_candidates):
        if time.perf_counter() >= deadline:
            break
        candidate_started = time.perf_counter()
        candidate_scenario = deepcopy(working)
        candidate_scenario["heuristic_seed"] = base_seed + 104729 * sample
        candidate_scenario["heuristic_restarts"] = 1
        candidate_scenario["solver_time_limit_sec"] = max(
            0.01, deadline - time.perf_counter()
        )
        inject_search_deadline(candidate_scenario, deadline)
        candidate = heuristic_solve(plant, candidate_scenario, restarts=1)
        key = _audit_candidate(candidate, plant, working, jobs_by_id)
        candidate_log.append(
            {
                "sample": sample,
                "seed": candidate_scenario["heuristic_seed"],
                "status": candidate.status,
                "success": bool(candidate.success),
                "key": list(key),
                "wall_seconds": round(time.perf_counter() - candidate_started, 6),
                "v4_setup_valid": bool(
                    candidate.kpis.get("v4_transition_setup_validation", {}).get(
                        "valid", candidate.success
                    )
                ),
                "constructor": candidate.kpis.get("engine"),
            }
        )
        if best is None or key < best_key:
            best = candidate
            best_key = key

    if best is None or best_key is None:
        elapsed = time.perf_counter() - started
        return SolveResult(
            "TIME_LIMIT_NO_INCUMBENT",
            False,
            None,
            None,
            elapsed,
            "v4 search budget expired before a constructive candidate completed",
            [],
            [],
            {
                "engine": selected_engine_label,
                "objective_mode": working["objective_mode"],
                "requested_candidates": requested_candidates,
                "evaluated_candidates": 0,
                "v4_runtime": {
                    "requested_engine": requested_engine,
                    "selected_engine": selected_engine_label,
                    "wall_budget_sec": wall_budget,
                    "portfolio_wall_seconds": round(elapsed, 6),
                    "budget_exhausted": True,
                    "budget_overrun_sec": round(max(0.0, elapsed - wall_budget), 6),
                    "exact_optimality_claimed": False,
                    "native_local_search_available": True,
                    "native_pair_swap_available": True,
                },
            },
        )

    if local_requested:
        best, best_key, phase = _run_improvement_phase(
            phase_name="v4_local_search",
            improve=improve_schedule_v4,
            plant=plant,
            working=working,
            best=best,
            best_key=best_key,
            jobs_by_id=jobs_by_id,
            deadline=deadline,
        )
        phase_log.append(phase)

    if pair_requested:
        best, best_key, phase = _run_improvement_phase(
            phase_name="v4_pair_swap",
            improve=improve_pair_swaps_v4,
            plant=plant,
            working=working,
            best=best,
            best_key=best_key,
            jobs_by_id=jobs_by_id,
            deadline=deadline,
        )
        phase_log.append(phase)

    if best.success:
        _audit_candidate(best, plant, working, jobs_by_id)

    validation = validate_result(best, plant, working)
    setup_errors = transition_setup_violations(best.schedule, jobs_by_id, plant)
    if setup_errors:
        validation = dict(validation)
        validation["errors"] = list(validation.get("errors", [])) + setup_errors
        validation["error_count"] = len(validation["errors"])
        validation["valid"] = False
        validation["v4_transition_setup_error_count"] = len(setup_errors)
    validation["solver_success"] = bool(best.success)
    validation["release_eligible"] = bool(best.success and validation["valid"])
    best.kpis["validation"] = validation
    if best.success and not validation["valid"]:
        best.success = False
        best.status = "VALIDATION_FAILED"
        best.message += (
            f" | VALIDATION FAILED with {validation['error_count']} error(s)"
        )

    portfolio_seconds = time.perf_counter() - started
    best.solve_seconds = portfolio_seconds
    best.kpis["engine"] = selected_engine_label
    best.kpis["engine_revision"] = "v4-runtime-7"
    best.kpis["objective_mode"] = working["objective_mode"]
    best.kpis["service_horizon_sec"] = working["service_horizon_sec"]
    best.kpis["planning_horizon_sec"] = working["planning_horizon_sec"]
    best.kpis["v4_runtime"] = {
        "requested_engine": requested_engine,
        "selected_engine": selected_engine_label,
        "requested_candidates": requested_candidates,
        "evaluated_candidates": len(candidate_log),
        "wall_budget_sec": wall_budget,
        "portfolio_wall_seconds": round(portfolio_seconds, 6),
        "budget_exhausted": portfolio_seconds >= wall_budget,
        "budget_overrun_sec": round(max(0.0, portfolio_seconds - wall_budget), 6),
        "budget_semantics": (
            "shared phase-admission budget: an admitted constructor/neighborhood "
            "evaluation finishes atomically; no new phase starts after deadline"
        ),
        "selected_key": list(best_key),
        "candidates": candidate_log,
        "phases": phase_log,
        "exact_optimality_claimed": False,
        "joint_Q_formulation_active": False,
        "transition_setup_native_in_constructor": True,
        "transition_setup_independent_post_validation": True,
        "shift_reporting_labels_enabled": True,
        "native_local_search_available": True,
        "native_pair_swap_available": True,
        "matheuristic_available": False,
        "implementation_boundary": (
            "Uses current generated fixed lots/routes with native v4 setup, exact "
            "continuous v4 audit ranking, relocation and pair-swap neighborhoods. "
            "Joint Q[r,k,m] material flow, v4 LNS/MILP repair and an exact "
            "v4/checkpoint scheduling MILP remain separate migrations."
        ),
    }
    return best
