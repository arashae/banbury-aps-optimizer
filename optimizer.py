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
    load_yaml,
    generate_jobs,
    eligible_machines,
    lot_limit,
    solve,
    heuristic_solve,
    validate_result,
)
from banbury_aps.preprocess import normalized_scenario


def solve_auto(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    engine_scenario = normalized_scenario(scenario)
    jobs, _, _, _ = generate_jobs(plant, engine_scenario)
    engine = str(engine_scenario.get("engine", "auto")).lower()
    threshold = int(engine_scenario.get("exact_job_threshold", 28))
    if engine == "heuristic":
        return heuristic_solve(plant, engine_scenario)
    if engine == "milp":
        return solve(plant, engine_scenario)
    if len(jobs) <= threshold:
        return solve(plant, engine_scenario)
    return heuristic_solve(plant, engine_scenario)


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
    with open(out / "schedule.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=sched_cols)
        w.writeheader()
        for r in result.schedule:
            w.writerow({k: r.get(k) for k in sched_cols})

    with open(out / "unscheduled.csv", "w", newline="", encoding="utf-8-sig") as f:
        cols = ["job_id", "product", "compound", "qty", "reason"]
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in result.unscheduled:
            w.writerow({k: r.get(k) for k in cols})

    payload = asdict(result)
    payload["schedule"] = []
    payload["unscheduled"] = result.unscheduled
    with open(out / "summary.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def main():
    ap = argparse.ArgumentParser(description="Banbury APS optimizer (HiGHS MILP + v2 gap-insertion scheduler)")
    ap.add_argument("--plant", default="plant.yaml")
    ap.add_argument("--scenario", default="scenario_template.yaml")
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--time-limit", type=float, default=None)
    ap.add_argument("--mip-gap", type=float, default=None)
    ap.add_argument("--log", action="store_true")
    args = ap.parse_args()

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
        result.message += f" | VALIDATION FAILED with {validation['error_count']} error(s)"
    write_outputs(result, args.out)
    with open(Path(args.out) / "validation.json", "w", encoding="utf-8") as f:
        json.dump(validation, f, ensure_ascii=False, indent=2)
    print(json.dumps({
        "status": result.status,
        "success": result.success,
        "objective": result.objective,
        "mip_gap": result.mip_gap,
        "solve_seconds": round(result.solve_seconds, 3),
        "message": result.message,
        "kpis": result.kpis,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()