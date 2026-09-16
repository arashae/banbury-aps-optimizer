from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict

from banbury_aps import (
    Job,
    SolveResult,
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
from banbury_aps.preprocess import feasible_machines


def estimate_exact_complexity(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Estimate exact-MILP sequencing size before building the full model."""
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


def _hybrid_with_local_search(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> SolveResult:
    incumbent = heuristic_solve(plant, scenario)
    if not bool(scenario.get("local_search_enabled", True)):
        return incumbent
    improved = improve_schedule(plant, scenario, incumbent)
    if bool(scenario.get("pair_swap_enabled", True)):
        improved = improve_pair_swaps(plant, scenario, improved)
    return improved


def solve_auto(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    engine = str(scenario.get("engine", "auto")).lower()
    complexity = estimate_exact_complexity(plant, scenario)
    selected_engine = engine

    if engine == "heuristic":
        result = heuristic_solve(plant, scenario)
        selected_engine = "heuristic"
    elif engine in {"hybrid", "matheuristic", "local"}:
        result = _hybrid_with_local_search(plant, scenario)
        selected_engine = "hybrid_local_search"
    elif engine == "milp":
        result = solve(plant, scenario)
        selected_engine = "highs_milp"
    else:
        job_limit = int(scenario.get("exact_job_threshold", 40))
        arc_limit = int(scenario.get("exact_arc_threshold", 1800))
        use_exact = (
            complexity["jobs"] <= job_limit
            and complexity["estimated_directed_arcs"] <= arc_limit
        )
        if use_exact:
            result = solve(plant, scenario)
            selected_engine = "highs_milp"
        else:
            result = _hybrid_with_local_search(plant, scenario)
            selected_engine = "hybrid_local_search"

    result.kpis.setdefault("solver_selection", {})
    result.kpis["solver_selection"].update(
        {
            "requested_engine": engine,
            "selected_engine": selected_engine,
            "exact_job_threshold": int(scenario.get("exact_job_threshold", 40)),
            "exact_arc_threshold": int(scenario.get("exact_arc_threshold", 1800)),
            "local_search_enabled": bool(scenario.get("local_search_enabled", True)),
            "pair_swap_enabled": bool(scenario.get("pair_swap_enabled", True)),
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
    with open(out / "schedule.csv", "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=sched_cols)
        writer.writeheader()
        for row in result.schedule:
            writer.writerow({key: row.get(key) for key in sched_cols})

    with open(out / "unscheduled.csv", "w", newline="", encoding="utf-8-sig") as file:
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
        description="Banbury APS optimizer (HiGHS MILP + gap insertion + insertion/pair-swap local search)"
    )
    parser.add_argument("--plant", default="plant.yaml")
    parser.add_argument("--scenario", default="scenario_template.yaml")
    parser.add_argument("--out", default="outputs")
    parser.add_argument("--time-limit", type=float, default=None)
    parser.add_argument("--mip-gap", type=float, default=None)
    parser.add_argument("--log", action="store_true")
    args = parser.parse_args()

    plant = load_yaml(args.plant)
    scenario = load_yaml(args.scenario)
    if args.time_limit is not None:
        scenario["solver_time_limit_sec"] = args.time_limit
    if args.mip_gap is not None:
        scenario["mip_rel_gap"] = args.mip_gap
    if args.log:
        scenario["solver_log"] = True

    result = solve_auto(plant, scenario)
    validation = validate_result(result, plant, scenario)
    result.kpis["validation"] = validation
    if not validation["valid"]:
        result.success = False
        result.message += (
            f" | VALIDATION FAILED with {validation['error_count']} error(s)"
        )

    write_outputs(result, args.out)
    with open(Path(args.out) / "validation.json", "w", encoding="utf-8") as file:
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
