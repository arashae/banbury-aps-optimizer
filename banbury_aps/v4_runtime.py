from __future__ import annotations

import time
from copy import deepcopy
from typing import Any, Dict, Mapping, Tuple

from .api import generate_jobs, heuristic_solve, validate_result
from .capacity_policy import overtime_tier_usage
from .core import SolveResult
from .model_vnext import resolve_horizon_policy, stage_specific_release_sec
from .v4_policy_runtime import (
    hierarchical_objective_v4_runtime,
    transition_setup_violations,
    validate_transition_setup_matrix,
)


_V4_MODES = {"hierarchical_v4", "lexicographic_v4"}


def _nonnegative_int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a non-negative integer")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if parsed < 0 or abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{field} must be a non-negative integer")
    return int(round(parsed))


def prepare_v4_runtime_scenario(
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> Dict[str, Any]:
    """Prepare the reviewed service/planning-horizon contract for executable v4.

    Backward compatibility:
    - without explicit service/planning horizons, both equal ``horizon_sec``;
    - without weighing-pending inputs, release times are unchanged.

    Runtime-specific additions:
    - ``horizon_sec`` is set to the planning horizon so the existing scheduler may
      actually place recovery work after EOD;
    - absent Final due dates default to the service horizon, not the longer planning
      horizon;
    - optional weighing state delays only heavy ``Master 1`` compounds.
    """
    setup_errors = validate_transition_setup_matrix(plant)
    if setup_errors:
        preview = "; ".join(error["detail"] for error in setup_errors[:3])
        raise ValueError(
            f"Invalid setup_sec_by_transition ({len(setup_errors)} error(s)): {preview}"
        )

    out = deepcopy(dict(scenario))
    mode = str(out.get("objective_mode", "hierarchical_v4")).lower()
    if mode not in _V4_MODES:
        raise ValueError(
            f"v4 runtime requires objective_mode in {sorted(_V4_MODES)}, got {mode!r}"
        )
    out["objective_mode"] = mode

    horizons = resolve_horizon_policy(out)
    if horizons.service_horizon_sec <= 0:
        raise ValueError("service_horizon_sec must be positive for v4 runtime")
    if horizons.planning_horizon_sec <= 0:
        raise ValueError("planning_horizon_sec must be positive for v4 runtime")

    out["service_horizon_sec"] = horizons.service_horizon_sec
    out["planning_horizon_sec"] = horizons.planning_horizon_sec
    out["horizon_sec"] = horizons.planning_horizon_sec
    out.setdefault("default_due_sec", horizons.service_horizon_sec)
    out.setdefault("direct_due_sec", horizons.service_horizon_sec)

    pending_raw = out.get("weighing_pending_compounds", ()) or ()
    if isinstance(pending_raw, (str, bytes)) or not isinstance(
        pending_raw, (list, tuple, set)
    ):
        raise ValueError("weighing_pending_compounds must be a sequence")
    pending = {str(value) for value in pending_raw}

    remaining_raw = out.get("weighing_remaining_sec_by_compound", {}) or {}
    if not isinstance(remaining_raw, Mapping):
        raise ValueError("weighing_remaining_sec_by_compound must be a mapping")
    remaining = {
        str(compound): _nonnegative_int(
            value, f"weighing_remaining_sec_by_compound[{compound!r}]"
        )
        for compound, value in remaining_raw.items()
    }

    release_raw = out.get("release_by_compound_sec", {}) or {}
    if not isinstance(release_raw, Mapping):
        raise ValueError("release_by_compound_sec must be a mapping")
    release = {
        str(key): _nonnegative_int(value, f"release_by_compound_sec[{key!r}]")
        for key, value in release_raw.items()
    }

    replan_time = _nonnegative_int(
        out.get("replan_time_sec", 0) or 0, "replan_time_sec"
    )
    default_lead = _nonnegative_int(
        out.get("weighing_lead_sec", 7200) or 0, "weighing_lead_sec"
    )
    compounds = plant.get("compounds", {})
    if not isinstance(compounds, Mapping):
        raise ValueError("plant.compounds must be a mapping")

    known_compounds = {str(compound) for compound in compounds}
    unknown_weighing = (pending | set(remaining)) - known_compounds
    if unknown_weighing:
        raise ValueError(
            "weighing state references unknown compound(s): "
            + ", ".join(sorted(unknown_weighing))
        )
    unknown_release = set(release) - known_compounds
    if unknown_release:
        raise ValueError(
            "release_by_compound_sec references unknown compound(s): "
            + ", ".join(sorted(unknown_release))
        )

    for compound, spec in compounds.items():
        if not isinstance(spec, Mapping):
            continue
        stage_name = str(spec.get("type", ""))
        compound_name = str(compound)
        explicit_remaining = remaining.get(compound_name)
        is_pending = compound_name in pending or explicit_remaining is not None
        if not is_pending:
            continue
        lead = explicit_remaining if explicit_remaining is not None else default_lead
        release[compound_name] = stage_specific_release_sec(
            compound=compound_name,
            stage_name=stage_name,
            base_release_sec=int(release.get(compound_name, 0)),
            replan_time_sec=replan_time,
            weighing_not_done=True,
            plant=plant,
            weighing_lead_sec=lead,
        )

    out["release_by_compound_sec"] = release
    return out


def _audit_candidate(
    result: SolveResult,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    jobs_by_id: Mapping[str, Any],
) -> Tuple[float, ...]:
    if not result.success:
        return (1.0, *([float("inf")] * 14))

    setup_errors = transition_setup_violations(
        result.schedule, jobs_by_id, plant
    )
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

    overtime_cost, overtime_detail = overtime_tier_usage(
        result.schedule, scenario
    )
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
            "criteria. Explicit transition setup matrix entries are audited as hard "
            "feasibility requirements. This is heuristic search; exact optimality "
            "is not claimed."
        ),
    }
    return (0.0, *audit.key)


def solve_v4_heuristic(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> SolveResult:
    """Executable hierarchical-v4 portfolio on the current generated-job runtime.

    The function intentionally does not route to MILP v5: v5's service equations
    credit a present Final lot independently of the reviewed service checkpoint.
    Until the exact formulation gains matching checkpoint/recovery variables, using
    it for v4 would mislabel the mathematical problem.

    The current v4 runtime therefore uses multiple one-restart constructive schedules
    and selects the incumbent with the exact v4 audit key. Explicit pairwise setup
    data are independently checked on every candidate before it can be selected.
    """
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
    if requested_engine not in {
        "auto",
        "heuristic",
        "hybrid",
        "matheuristic",
        "local",
    }:
        raise ValueError(
            "hierarchical_v4 runtime engine must be auto/heuristic/hybrid/"
            "matheuristic/local"
        )

    jobs, _, _, _ = generate_jobs(plant, working)
    jobs_by_id = {job.id: job for job in jobs}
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
                "engine": "hierarchical_v4_heuristic_portfolio",
                "objective_mode": working["objective_mode"],
                "service_horizon_sec": working["service_horizon_sec"],
                "planning_horizon_sec": working["planning_horizon_sec"],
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

    for sample in range(requested_candidates):
        if time.perf_counter() >= deadline:
            break
        candidate_scenario = deepcopy(working)
        candidate_scenario["heuristic_seed"] = base_seed + 104729 * sample
        candidate_scenario["heuristic_restarts"] = 1
        remaining = max(0.01, deadline - time.perf_counter())
        candidate_scenario["solver_time_limit_sec"] = remaining

        candidate = heuristic_solve(
            plant, candidate_scenario, restarts=1
        )
        key = _audit_candidate(
            candidate, plant, working, jobs_by_id
        )
        candidate_log.append(
            {
                "sample": sample,
                "seed": candidate_scenario["heuristic_seed"],
                "status": candidate.status,
                "success": bool(candidate.success),
                "key": list(key),
                "v4_setup_valid": bool(
                    candidate.kpis.get(
                        "v4_transition_setup_validation", {}
                    ).get("valid", candidate.success)
                ),
            }
        )
        if best is None or key < best_key:
            best = candidate
            best_key = key

    if best is None or best_key is None:
        return SolveResult(
            "TIME_LIMIT_NO_INCUMBENT",
            False,
            None,
            None,
            time.perf_counter() - started,
            "v4 search budget expired before a constructive candidate completed",
            [],
            [],
            {
                "engine": "hierarchical_v4_heuristic_portfolio",
                "objective_mode": working["objective_mode"],
                "requested_candidates": requested_candidates,
                "evaluated_candidates": 0,
            },
        )

    if best.success:
        _audit_candidate(best, plant, working, jobs_by_id)

    validation = validate_result(best, plant, working)
    setup_errors = transition_setup_violations(
        best.schedule, jobs_by_id, plant
    )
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
    best.kpis["engine"] = "hierarchical_v4_heuristic_portfolio"
    best.kpis["engine_revision"] = "v4-runtime-2"
    best.kpis["objective_mode"] = working["objective_mode"]
    best.kpis["service_horizon_sec"] = working["service_horizon_sec"]
    best.kpis["planning_horizon_sec"] = working["planning_horizon_sec"]
    best.kpis["v4_runtime"] = {
        "requested_engine": requested_engine,
        "requested_candidates": requested_candidates,
        "evaluated_candidates": len(candidate_log),
        "wall_budget_sec": wall_budget,
        "portfolio_wall_seconds": round(portfolio_seconds, 6),
        "selected_key": list(best_key),
        "candidates": candidate_log,
        "exact_optimality_claimed": False,
        "joint_Q_formulation_active": False,
        "transition_setup_matrix_enforced_by_post_validation": True,
        "constructive_setup_semantics": (
            "Current constructor still uses legacy transition logic; explicit matrix "
            "entries are hard-validated before candidate acceptance. Native insertion "
            "with the matrix is the next runtime migration."
        ),
        "implementation_boundary": (
            "Runs the current generated-job scheduler with reviewed v4 service/"
            "recovery ranking. Joint Q[r,k,m] lot sizing/material flow and an exact "
            "v4 MILP remain future runtime migrations."
        ),
    }
    return best
