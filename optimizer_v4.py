from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict
from pathlib import Path

from banbury_aps import load_yaml, solve, solve_v4_heuristic


def write_outputs(result, out_dir: str | Path) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    schedule_columns = [
        "machine",
        "shift_index",
        "shift_label",
        "shift_mode",
        "reporting_shift_labels",
        "reporting_shift_modes",
        "reporting_shift_count",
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
    with open(out / "schedule.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=schedule_columns)
        writer.writeheader()
        for row in result.schedule:
            writer.writerow({key: row.get(key) for key in schedule_columns})

    with open(out / "unscheduled.csv", "w", newline="", encoding="utf-8-sig") as fh:
        columns = ["job_id", "product", "compound", "qty", "reason"]
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for row in result.unscheduled:
            writer.writerow({key: row.get(key) for key in columns})

    payload = asdict(result)
    payload["schedule"] = []
    with open(out / "summary.json", "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    with open(out / "validation.json", "w", encoding="utf-8") as fh:
        json.dump(
            result.kpis.get("validation", {}),
            fh,
            ensure_ascii=False,
            indent=2,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Banbury APS hierarchical-v4 runtime. Default is the reviewed heuristic "
            "with continuous event-time recovery ranking; --engine exact_v6 opts into "
            "the checkpoint-exact joint-Q MILP and its documented narrower scope."
        )
    )
    parser.add_argument("--plant", default="plant.yaml")
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--out", default="outputs/v4")
    parser.add_argument(
        "--engine",
        choices=["heuristic", "exact_v6"],
        default=None,
        help="Override scenario engine. exact_v6 is checkpoint-exact, not continuous-recovery exact.",
    )
    parser.add_argument("--time-limit", type=float, default=None)
    parser.add_argument("--candidates", type=int, default=None)
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()

    plant = load_yaml(args.plant)
    scenario = load_yaml(args.scenario)
    scenario["objective_mode"] = "hierarchical_v4"
    if args.engine is not None:
        scenario["engine"] = args.engine
    if args.time_limit is not None:
        scenario["solver_time_limit_sec"] = args.time_limit
    if args.candidates is not None:
        scenario["hierarchical_v4_candidates"] = args.candidates
    if args.seed is not None:
        scenario["heuristic_seed"] = args.seed

    engine = str(scenario.get("engine", "heuristic")).lower()
    if engine == "exact_v6":
        result = solve(plant, scenario)
    elif engine == "heuristic":
        result = solve_v4_heuristic(plant, scenario)
    else:
        raise ValueError(
            "optimizer_v4.py supports engine=heuristic or engine=exact_v6; "
            f"got {engine!r}"
        )

    write_outputs(result, args.out)
    print(
        json.dumps(
            {
                "status": result.status,
                "success": result.success,
                "solve_seconds": round(result.solve_seconds, 3),
                "message": result.message,
                "engine": result.kpis.get("engine"),
                "policy_objective_v4": result.kpis.get("policy_objective_v4"),
                "v4_runtime": result.kpis.get("v4_runtime"),
                "service_shortage_by_checkpoint": result.kpis.get(
                    "service_shortage_by_checkpoint"
                ),
                "implementation_boundary": result.kpis.get(
                    "implementation_boundary"
                ),
                "validation": result.kpis.get("validation"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
