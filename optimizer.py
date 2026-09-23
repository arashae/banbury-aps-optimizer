from __future__ import annotations

import argparse
import csv
import json
import time
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Tuple

from banbury_aps import (
    Job,
    SolveResult,
    assert_valid_inputs,
    eligible_machines,
    generate_jobs,
    heuristic_solve,
    improve_pair_swaps,
    improve_schedule,
    load_yaml,
    lot_limit,
    solve,
    validate_result,
)
from banbury_aps.capacity_policy import overtime_tier_usage
from banbury_aps.hierarchical_search import (
    improve_pair_swaps_hierarchical,
    improve_schedule_hierarchical,
)
from banbury_aps.lns import improve_large_neighborhood
from banbury_aps.objective_policy import hierarchical_objective
from banbury_aps.preprocess import feasible_machines, normalized_scenario
from banbury_aps.scenario_policy import prepare_operational_scenario
from banbury_aps.search_budget import inject_search_deadline


_HIERARCHICAL_MODES = {
    "hierarchical",
    "hierarchical_v2",
    "hierarchical_v3",
    "lexicographic",
    "lexicographic_v2",
    "lexicographic_v3",
}
_LEGACY_MODES = {"legacy_weighted"}
_VALID_ENGINES = {
    "auto",
    "milp",
    "heuristic",
    "hybrid",
    "matheuristic",
    "local",
}
_HEURISTIC_ENGINES = {"heuristic", "hybrid", "matheuristic", "local"}
_POLICY_COMPONENT_COUNT = 13


def estimate_exact_complexity(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Estimate exact-MILP sequencing size on the solver-ready job universe."""
    jobs, _, _, _ = generate_jobs(plant, scenario)
    machine_candidates = {machine: 0 for machine in plant["machines"]}
    assignments = 0
    impossible_jobs = 0

    for job in jobs:
        machines = feasible_machines(job, plant, scenario)
        if not machines:
            impossible_jobs += 1
        assignments += len(machines)
        for machine in machines:
            machine_candidates[machine] += 1

    directed_arcs = sum(
        count * (count - 1) for count in machine_candidates.values()
    )
    return {
        "jobs": len(jobs),
        "feasible_assignments": assignments,
        "estimated_directed_arcs": directed_arcs,
        "candidate_jobs_by_machine": machine_candidates,
        "jobs_without_feasible_machine": impossible_jobs,
    }


def _annotate_policy_objective(
    result: SolveResult,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> Tuple[float, ...]:
    """Attach the operational key only to an actual solver incumbent."""
    if not result.success:
        result.kpis["policy_objective"] = {
            "available": False,
            "reason": "solver_did_not_return_a_successful_incumbent",
            "solver_status": result.status,
        }
        return (1.0, *([float("inf")] * _POLICY_COMPONENT_COUNT))

    jobs, _, _, _ = generate_jobs(plant, scenario)
    jobs_by_id = {job.id: job for job in jobs}
    overtime_cost, overtime_detail = overtime_tier_usage(
        result.schedule, scenario
    )
    audit = hierarchical_objective(
        result.schedule,
        result.unscheduled,
        jobs_by_id,
        plant,
        scenario,
        overtime_cost=overtime_cost,
    )
    result.kpis["policy_objective"] = {
        **audit.metrics,
        "available": True,
        "lexicographic_key": list(audit.key),
        "shift_extension": overtime_detail,
        "note": (
            "Operational comparison key. Later components never compensate an "
            "earlier shortage/fairness component. result.objective remains the "
            "engine-native scalar for backward compatibility."
        ),
    }
    return (0.0, *audit.key)


def _legacy_hybrid_with_local_search(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> SolveResult:
    incumbent = heuristic_solve(plant, scenario)
    if not bool(scenario.get("local_search_enabled", True)):
        return incumbent
    improved = improve_schedule(plant, scenario, incumbent)
    if bool(scenario.get("pair_swap_enabled", True)):
        improved = improve_pair_swaps(plant, scenario, improved)
    return improved


def _hierarchical_hybrid(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> SolveResult:
    """Generate/improve v3 candidates under one shared phase-admission budget.

    A phase already in progress is allowed to finish so it cannot leave a partial
    schedule state. Once the shared wall-clock budget is exhausted, no additional
    candidate or improvement phase is admitted. Any overrun by the final admitted
    phase is recorded explicitly.
    """
    portfolio_started = time.perf_counter()
    wall_budget = max(
        0.01, float(scenario.get("solver_time_limit_sec", 120.0))
    )
    deadline = portfolio_started + wall_budget

    def elapsed() -> float:
        return time.perf_counter() - portfolio_started

    def can_admit() -> bool:
        return time.perf_counter() < deadline

    base_seed = int(scenario.get("heuristic_seed", 1405))
    candidate_runs = max(
        1, int(scenario.get("hierarchical_candidate_runs", 12))
    )
    per_candidate = max(
        1, int(scenario.get("hierarchical_restarts_per_candidate", 8))
    )
    total_candidates = candidate_runs * per_candidate

    best: SolveResult | None = None
    best_key: Tuple[float, ...] | None = None
    candidate_meta = []
    phase_log = []

    for sample in range(total_candidates):
        # A constructive restart is one atomic candidate. Never begin one after
        # the shared monotonic deadline, including candidate zero.
        if not can_admit():
            break
        phase_started = time.perf_counter()
        candidate_scenario = deepcopy(scenario)
        inject_search_deadline(candidate_scenario, deadline)
        candidate_scenario["heuristic_seed"] = base_seed + 104729 * sample
        candidate_scenario["heuristic_restarts"] = 1
        candidate = heuristic_solve(
            plant, candidate_scenario, restarts=1
        )
        # The lower-level constructor may observe expiry after this phase was
        # admitted but before its restart begins. It is not a completed candidate.
        if candidate.status == "TIME_LIMIT_NO_INCUMBENT":
            break
        key = _annotate_policy_objective(candidate, plant, scenario)
        candidate_seconds = time.perf_counter() - phase_started
        candidate_meta.append(
            {
                "sample": sample,
                "seed": candidate_scenario["heuristic_seed"],
                "success": candidate.success,
                "status": candidate.status,
                "key": list(key),
                "wall_seconds": round(candidate_seconds, 6),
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
            elapsed(),
            "Shared search deadline expired before any atomic constructive candidate started",
            [],
            [],
            {
                "engine": "hierarchical_hybrid",
                "hierarchical_candidate_search": {
                    "candidate_runs": candidate_runs,
                    "restarts_per_candidate": per_candidate,
                    "requested_candidates": total_candidates,
                    "evaluated_candidates": 0,
                    "wall_budget_sec": wall_budget,
                    "portfolio_wall_seconds": round(elapsed(), 6),
                    "budget_exhausted": True,
                    "budget_overrun_sec": round(max(0.0, elapsed() - wall_budget), 6),
                    "budget_semantics": (
                        "no atomic candidate starts after the shared monotonic deadline"
                    ),
                    "candidates": candidate_meta,
                    "phases": phase_log,
                },
            },
        )
    selected = best
    selected_key = best_key

    improvement_phases = [
        (
            "hierarchical_local_search",
            bool(scenario.get("local_search_enabled", True)),
            improve_schedule_hierarchical,
        ),
        (
            "hierarchical_pair_swap",
            bool(scenario.get("pair_swap_enabled", True)),
            improve_pair_swaps_hierarchical,
        ),
        (
            "large_neighborhood_search",
            bool(scenario.get("lns_enabled", False)),
            improve_large_neighborhood,
        ),
    ]

    for phase_name, enabled, improve in improvement_phases:
        if not enabled or not selected.success:
            phase_log.append(
                {
                    "phase": phase_name,
                    "admitted": False,
                    "reason": "disabled_or_no_successful_incumbent",
                }
            )
            continue
        if not can_admit():
            phase_log.append(
                {
                    "phase": phase_name,
                    "admitted": False,
                    "reason": "shared_wall_budget_exhausted",
                }
            )
            continue

        phase_started = time.perf_counter()
        phase_scenario = deepcopy(scenario)
        inject_search_deadline(phase_scenario, deadline)
        candidate = improve(plant, phase_scenario, selected)
        candidate_key = _annotate_policy_objective(
            candidate, plant, scenario
        )
        accepted = candidate_key <= selected_key
        if accepted:
            selected = candidate
            selected_key = candidate_key
        phase_log.append(
            {
                "phase": phase_name,
                "admitted": True,
                "accepted": accepted,
                "wall_seconds": round(
                    time.perf_counter() - phase_started, 6
                ),
                "key": list(candidate_key),
            }
        )

    _annotate_policy_objective(selected, plant, scenario)
    portfolio_seconds = elapsed()
    previous_selected_solve_seconds = float(selected.solve_seconds)
    # Report the whole portfolio effort, not only the chosen candidate's own timer.
    selected.solve_seconds = portfolio_seconds
    selected.kpis["hierarchical_candidate_search"] = {
        "candidate_runs": candidate_runs,
        "restarts_per_candidate": per_candidate,
        "requested_candidates": total_candidates,
        "evaluated_candidates": len(candidate_meta),
        "wall_budget_sec": wall_budget,
        "portfolio_wall_seconds": round(portfolio_seconds, 6),
        "budget_exhausted": portfolio_seconds >= wall_budget,
        "budget_overrun_sec": round(
            max(0.0, portfolio_seconds - wall_budget), 6
        ),
        "budget_semantics": (
            "shared phase-admission wall budget; an admitted phase finishes "
            "atomically and any overrun is reported"
        ),
        "selected_candidate_internal_solve_seconds": (
            previous_selected_solve_seconds
        ),
        "selection_semantics": (
            "Every completed candidate/improvement is evaluated by "
            "hierarchical_v3; failed solver results rank after every successful "
            "incumbent and are not assigned a fabricated policy key."
        ),
        "selected_key": list(selected_key),
        "phases": phase_log,
        "candidates": candidate_meta,
    }
    return selected


def _hierarchical_constructive_portfolio(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> SolveResult:
    """Run explicit heuristic mode without falling back to legacy restart ranking.

    ``heuristic_solve`` still has a backward-compatible weighted scalar used to pick
    the best result when it performs several internal restarts. That behavior is
    correct for legacy mode but is not the selection contract for hierarchical_v3.

    For an explicit hierarchical ``engine: heuristic`` request, therefore run one
    constructive restart per candidate and let the same full v3 policy key used by
    the hybrid portfolio choose the incumbent. Improvement neighborhoods are disabled
    so the engine remains a constructive-heuristic request rather than silently
    becoming hybrid/local search.
    """
    working = deepcopy(scenario)
    requested_restarts = max(1, int(working.get("heuristic_restarts", 80)))
    working["hierarchical_candidate_runs"] = 1
    working["hierarchical_restarts_per_candidate"] = requested_restarts
    working["local_search_enabled"] = False
    working["pair_swap_enabled"] = False
    working["lns_enabled"] = False
    result = _hierarchical_hybrid(plant, working)
    result.kpis.setdefault("hierarchical_candidate_search", {})
    result.kpis["hierarchical_candidate_search"].update(
        {
            "mode": "constructive_only",
            "requested_engine": "heuristic",
            "requested_heuristic_restarts": requested_restarts,
        }
    )
    return result


def solve_auto(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    prepared = prepare_operational_scenario(scenario)
    working = normalized_scenario(prepared)
    engine = str(working.get("engine", "auto")).lower()
    objective_mode = str(
        working.get("objective_mode", "hierarchical_v3")
    ).lower()

    if engine not in _VALID_ENGINES:
        raise ValueError(
            f"Unknown engine {engine!r}. Expected one of: "
            + ", ".join(sorted(_VALID_ENGINES))
        )

    allowed_objectives = _HIERARCHICAL_MODES | _LEGACY_MODES
    if objective_mode not in allowed_objectives:
        raise ValueError(
            f"Unknown objective_mode {objective_mode!r}. Expected one of: "
            + ", ".join(sorted(allowed_objectives))
        )

    assert_valid_inputs(plant, working)

    hierarchical = objective_mode in _HIERARCHICAL_MODES
    hard_due = bool(working.get("hard_due_dates", False))
    complexity = estimate_exact_complexity(plant, working)
    selected_engine = engine

    if hard_due and engine in _HEURISTIC_ENGINES:
        raise ValueError(
            "hard_due_dates=true requires the exact MILP feasibility path. "
            "Use engine='milp' or engine='auto'. The current heuristic/local-search "
            "engines optimize soft tardiness and therefore do not claim native "
            "hard-due feasibility."
        )

    if engine == "heuristic":
        result = (
            _hierarchical_constructive_portfolio(plant, working)
            if hierarchical
            else heuristic_solve(plant, working)
        )
        selected_engine = (
            "hierarchical_heuristic_portfolio"
            if hierarchical
            else "heuristic"
        )

    elif engine in {"hybrid", "matheuristic", "local"}:
        result = (
            _hierarchical_hybrid(plant, working)
            if hierarchical
            else _legacy_hybrid_with_local_search(plant, working)
        )
        selected_engine = (
            "hierarchical_hybrid"
            if hierarchical
            else "hybrid_local_search"
        )

    elif engine == "milp":
        result = solve(plant, working)
        selected_engine = str(
            result.kpis.get("engine", "highs_milp")
        )

    else:
        job_limit = int(working.get("exact_job_threshold", 40))
        arc_limit = int(working.get("exact_arc_threshold", 1800))
        threshold_exact = (
            complexity["jobs"] <= job_limit
            and complexity["estimated_directed_arcs"] <= arc_limit
        )
        use_exact = hard_due or threshold_exact

        if use_exact:
            result = solve(plant, working)
            selected_engine = str(
                result.kpis.get("engine", "highs_milp")
            )
        else:
            result = (
                _hierarchical_hybrid(plant, working)
                if hierarchical
                else _legacy_hybrid_with_local_search(plant, working)
            )
            selected_engine = (
                "hierarchical_hybrid"
                if hierarchical
                else "hybrid_local_search"
            )

    if result.success:
        _annotate_policy_objective(result, plant, working)

    validation = validate_result(result, plant, working)
    validation["solver_success"] = bool(result.success)
    validation["release_eligible"] = bool(result.success and validation["valid"])
    result.kpis["validation"] = validation

    if result.success and not validation["valid"]:
        result.success = False
        result.status = "VALIDATION_FAILED"
        result.message += (
            f" | VALIDATION FAILED with {validation['error_count']} error(s)"
        )
    elif not result.success:
        validation["diagnostic_only"] = True
        result.kpis.setdefault(
            "policy_objective",
            {
                "available": False,
                "reason": "solver_did_not_return_a_successful_incumbent",
                "solver_status": result.status,
            },
        )

    result.kpis.setdefault("solver_selection", {})
    result.kpis["solver_selection"].update(
        {
            "requested_engine": engine,
            "selected_engine": selected_engine,
            "objective_mode": objective_mode,
            "scenario_semantics": "prepared_and_normalized_before_job_generation",
            "hard_due_dates": hard_due,
            "hard_due_forced_exact": bool(hard_due and engine == "auto"),
            "exact_job_threshold": int(
                working.get("exact_job_threshold", 40)
            ),
            "exact_arc_threshold": int(
                working.get("exact_arc_threshold", 1800)
            ),
            "local_search_enabled": bool(
                working.get("local_search_enabled", True)
            ),
            "pair_swap_enabled": bool(
                working.get("pair_swap_enabled", True)
            ),
            "lns_enabled": bool(working.get("lns_enabled", False)),
            "lns_iterations": int(working.get("lns_iterations", 12)),
            "exact_backend": (
                "staged_lexicographic_v5"
                if hierarchical
                else "legacy_weighted_v4"
            ),
            **complexity,
        }
    )
    return result


def write_outputs(result: SolveResult, out_dir: str | Path):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    sched_cols = [
        "machine",
        "shift_index",
        "start_sec",
        "end_sec",
        "duration_sec",
        "ready_after_age_sec",
        "job_id",
        "product",
        "stage",
        "compound",
        "type",
        "qty_batches",
        "due_sec",
        "tardiness_sec",
        "source",
        "fixed",
    ]
    with open(
        out / "schedule.csv", "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=sched_cols)
        writer.writeheader()
        for row in result.schedule:
            writer.writerow({key: row.get(key) for key in sched_cols})

    with open(
        out / "unscheduled.csv", "w", newline="", encoding="utf-8-sig"
    ) as file:
        cols = ["job_id", "product", "compound", "qty", "reason"]
        writer = csv.DictWriter(file, fieldnames=cols)
        writer.writeheader()
        for row in result.unscheduled:
            writer.writerow({key: row.get(key) for key in cols})

    payload = asdict(result)
    payload["schedule"] = []
    payload["unscheduled"] = result.unscheduled
    with open(out / "summary.json", "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Banbury APS optimizer (legacy MILP v4 + exact lexicographic v5 "
            "+ hierarchical hybrid/LNS)"
        )
    )
    parser.add_argument("--plant", default="plant.yaml")
    parser.add_argument("--scenario", default="scenario_template.yaml")
    parser.add_argument("--out", default="outputs")
    parser.add_argument("--time-limit", type=float, default=None)
    parser.add_argument(
        "--mip-gap",
        type=float,
        default=None,
        help="Legacy MILP v4 relative MIP gap.",
    )
    parser.add_argument(
        "--lexicographic-mip-gap",
        type=float,
        default=None,
        help=(
            "HiGHS relative gap for each exact-v5 stage. Nonzero values require "
            "--allow-approximate-lexicographic-proof."
        ),
    )
    parser.add_argument(
        "--lexicographic-proof-gap",
        type=float,
        default=None,
        help="APS closure threshold for exact-v5 stage gaps.",
    )
    parser.add_argument(
        "--allow-approximate-lexicographic-proof",
        action="store_true",
        help="Explicitly permit approximate lexicographic stage closure.",
    )
    parser.add_argument("--log", action="store_true")
    args = parser.parse_args()

    plant = load_yaml(args.plant)
    scenario = load_yaml(args.scenario)
    if args.time_limit is not None:
        scenario["solver_time_limit_sec"] = args.time_limit
    if args.mip_gap is not None:
        scenario["mip_rel_gap"] = args.mip_gap
    if args.lexicographic_mip_gap is not None:
        scenario["lexicographic_mip_rel_gap"] = args.lexicographic_mip_gap
    if args.lexicographic_proof_gap is not None:
        scenario["lexicographic_proof_gap"] = args.lexicographic_proof_gap
    if args.allow_approximate_lexicographic_proof:
        scenario["allow_approximate_lexicographic_proof"] = True
    if args.log:
        scenario["solver_log"] = True

    result = solve_auto(plant, scenario)
    validation = result.kpis.get("validation", {})

    write_outputs(result, args.out)
    with open(
        Path(args.out) / "validation.json", "w", encoding="utf-8"
    ) as file:
        json.dump(validation, file, ensure_ascii=False, indent=2)

    print(
        json.dumps(
            {
                "status": result.status,
                "success": result.success,
                "objective": result.objective,
                "mip_gap": result.mip_gap,
                "solve_seconds": round(result.solve_seconds, 3),
                "message": result.message,
                "kpis": result.kpis,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
