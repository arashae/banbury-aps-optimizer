from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from copy import deepcopy
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import optimizer as opt


def subtract_intervals(windows: Iterable[Dict[str, int]], blocks: Iterable[Dict[str, int]]):
    output = []
    blocks = sorted((int(b["start_sec"]), int(b["end_sec"])) for b in blocks)
    for window in windows:
        segments = [(int(window["start_sec"]), int(window["end_sec"]))]
        for block_start, block_end in blocks:
            next_segments = []
            for start, end in segments:
                if block_end <= start or block_start >= end:
                    next_segments.append((start, end))
                    continue
                if start < block_start:
                    next_segments.append((start, min(block_start, end)))
                if block_end < end:
                    next_segments.append((max(block_end, start), end))
            segments = next_segments
        output.extend({"start_sec": start, "end_sec": end} for start, end in segments if end > start)
    return sorted(output, key=lambda row: (row["start_sec"], row["end_sec"]))


def legacy_compat_scenario(scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Development-only adapter for replaying v2 synthetic data on the archived v1 runner."""
    out = deepcopy(scenario)
    out["shifts"] = {
        machine: subtract_intervals(
            out.get("shifts", {}).get(machine, []),
            out.get("machine_downtime", {}).get(machine, []),
        )
        for machine in set(out.get("shifts", {})) | set(out.get("machine_downtime", {}))
    }
    demand = out.get("demand_by_product", {})
    due = out.get("due_by_product_sec", {})
    priority = out.get("product_priority", {})
    original = list(demand)
    original_index = {product: index for index, product in enumerate(original)}
    ordered = sorted(
        original,
        key=lambda product: (
            -float(priority.get(product, 0)),
            float(due.get(product, out.get("default_due_sec", out["horizon_sec"]))),
            original_index[product],
        ),
    )
    out["demand_by_product"] = {product: demand[product] for product in ordered}
    return out


def composite_score(result: Any, plant: Dict[str, Any]) -> float:
    kpis = result.kpis
    weights = plant.get("objective_weights", {})
    return (
        float(weights.get("unmet_batch", 10_000_000)) * float(kpis.get("unscheduled_batches", 0))
        + float(weights.get("tardiness_sec", 20)) * float(kpis.get("total_tardiness_sec", 0))
        + float(weights.get("makespan_sec", 1)) * float(kpis.get("makespan_sec", 0))
        + float(weights.get("setup_sec", 0.05)) * float(kpis.get("sequence_setup_sec", 0))
        + float(weights.get("heavy_adjacency", 50_000)) * float(kpis.get("heavy_adjacencies", 0))
    )


def run_one(plant: Dict[str, Any], scenario: Dict[str, Any], legacy_compat: bool = False) -> Dict[str, Any]:
    effective = legacy_compat_scenario(scenario) if legacy_compat else deepcopy(scenario)

    baseline_scenario = deepcopy(effective)
    baseline_scenario["engine"] = "heuristic"
    baseline_scenario["heuristic_restarts"] = 1
    baseline_scenario["local_search_enabled"] = False
    baseline_scenario["pair_swap_enabled"] = False
    started = time.perf_counter()
    if legacy_compat:
        baseline = opt.heuristic_solve(plant, baseline_scenario, restarts=1)
    else:
        baseline = opt.solve_auto(plant, baseline_scenario)
    baseline_wall = time.perf_counter() - started
    baseline_validation = opt.validate_result(baseline, plant, baseline_scenario)

    optimized_scenario = deepcopy(effective)
    optimized_scenario["engine"] = "auto"
    optimized_scenario["heuristic_restarts"] = max(40, int(optimized_scenario.get("heuristic_restarts", 40)))
    started = time.perf_counter()
    optimized = opt.solve_auto(plant, optimized_scenario)
    optimized_wall = time.perf_counter() - started
    optimized_validation = opt.validate_result(optimized, plant, optimized_scenario)

    return {
        "baseline": baseline,
        "optimized": optimized,
        "baseline_validation": baseline_validation,
        "optimized_validation": optimized_validation,
        "baseline_wall_sec": baseline_wall,
        "optimized_wall_sec": optimized_wall,
        "baseline_score": composite_score(baseline, plant),
        "optimized_score": composite_score(optimized, plant),
    }


def _frozen_jobs(schedule: List[Dict[str, Any]], freeze_until: float) -> Dict[str, Dict[str, Any]]:
    return {
        row["job_id"]: {"machine": row["machine"], "start_sec": row["start_sec"]}
        for row in schedule
        if float(row.get("start_sec", 0)) < freeze_until
    }


def run_replan(
    plant: Dict[str, Any], scenario: Dict[str, Any], base_result: Any, legacy_compat: bool = False
) -> Dict[str, Any]:
    effective = legacy_compat_scenario(scenario) if legacy_compat else deepcopy(scenario)
    freeze_until = 6 * 3600
    baseline_map = {
        row["job_id"]: {"machine": row["machine"], "start_sec": row["start_sec"]}
        for row in base_result.schedule
    }
    frozen = _frozen_jobs(base_result.schedule, freeze_until)
    effective["baseline_schedule"] = baseline_map
    effective["freeze_until_sec"] = freeze_until
    if legacy_compat:
        effective["fixed_jobs"] = frozen

    by_machine = base_result.kpis.get("by_machine", {})
    machine = max(by_machine, key=lambda name: by_machine[name].get("processing_sec", 0), default="A")
    outage = {"start_sec": 12 * 3600, "end_sec": 15 * 3600}
    effective.setdefault("machine_downtime", {"A": [], "B": [], "C": []})
    effective["machine_downtime"].setdefault(machine, []).append(outage)
    if legacy_compat:
        effective = legacy_compat_scenario(effective)
        effective["fixed_jobs"] = frozen

    effective["engine"] = "auto"
    started = time.perf_counter()
    result = opt.solve_auto(plant, effective)
    wall = time.perf_counter() - started
    validation = opt.validate_result(result, plant, effective)
    rows_by_id = {row["job_id"]: row for row in result.schedule}
    preserved = sum(
        1
        for job_id, spec in frozen.items()
        if job_id in rows_by_id
        and rows_by_id[job_id]["machine"] == spec["machine"]
        and abs(float(rows_by_id[job_id]["start_sec"]) - float(spec["start_sec"])) < 1e-6
    )
    return {
        "result": result,
        "validation": validation,
        "wall_sec": wall,
        "frozen_jobs": len(frozen),
        "frozen_preserved": preserved,
        "outage_machine": machine,
    }


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    def average(key: str) -> float:
        return mean(float(row[key]) for row in rows) if rows else 0.0

    improved = sum(1 for row in rows if float(row["score_delta"]) > 1e-6)
    return {
        "days": len(rows),
        "baseline_valid_days": sum(1 for row in rows if row["baseline_valid"]),
        "optimized_valid_days": sum(1 for row in rows if row["optimized_valid"]),
        "optimized_better_score_days": improved,
        "optimized_better_score_fraction": improved / len(rows) if rows else 0.0,
        "mean_baseline_score": average("baseline_score"),
        "mean_optimized_score": average("optimized_score"),
        "mean_score_improvement": average("score_delta"),
        "mean_score_improvement_pct": average("score_improvement_pct"),
        "mean_baseline_service": average("baseline_service"),
        "mean_optimized_service": average("optimized_service"),
        "mean_baseline_tardiness_sec": average("baseline_tardiness_sec"),
        "mean_optimized_tardiness_sec": average("optimized_tardiness_sec"),
        "mean_baseline_makespan_sec": average("baseline_makespan_sec"),
        "mean_optimized_makespan_sec": average("optimized_makespan_sec"),
        "mean_baseline_setup_sec": average("baseline_setup_sec"),
        "mean_optimized_setup_sec": average("optimized_setup_sec"),
        "mean_baseline_wall_sec": average("baseline_wall_sec"),
        "mean_optimized_wall_sec": average("optimized_wall_sec"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deterministic synthetic Banbury APS backtests")
    parser.add_argument("--plant", default="plant.yaml")
    parser.add_argument("--suite", default="synthetic/generated")
    parser.add_argument("--out", default="synthetic/results")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--replan-every", type=int, default=7)
    parser.add_argument(
        "--legacy-compat",
        action="store_true",
        help="development only: emulate v2 calendar/inventory semantics on the archived v1 runner",
    )
    args = parser.parse_args()

    plant = opt.load_yaml(args.plant)
    files = sorted(Path(args.suite).glob("day_*.yaml"))
    if args.limit > 0:
        files = files[: args.limit]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rows: List[Dict[str, Any]] = []
    replan_rows: List[Dict[str, Any]] = []
    for index, path in enumerate(files):
        scenario = yaml.safe_load(path.read_text(encoding="utf-8"))
        run = run_one(plant, scenario, legacy_compat=args.legacy_compat)
        baseline, optimized = run["baseline"], run["optimized"]
        baseline_score, optimized_score = run["baseline_score"], run["optimized_score"]
        meta = scenario.get("synthetic_meta", {})
        rows.append({
            "file": path.name,
            "day_index": meta.get("day_index", index),
            "regime": meta.get("regime", "unknown"),
            "final_demand": sum(int(value) for value in scenario.get("demand_by_product", {}).values()),
            "baseline_status": baseline.status,
            "optimized_status": optimized.status,
            "baseline_valid": bool(run["baseline_validation"]["valid"]),
            "optimized_valid": bool(run["optimized_validation"]["valid"]),
            "baseline_score": round(baseline_score, 3),
            "optimized_score": round(optimized_score, 3),
            "score_delta": round(baseline_score - optimized_score, 3),
            "score_improvement_pct": round(100 * (baseline_score - optimized_score) / baseline_score, 4)
            if baseline_score > 0
            else 0.0,
            "baseline_service": baseline.kpis.get("service_level_batches", 0),
            "optimized_service": optimized.kpis.get("service_level_batches", 0),
            "baseline_unscheduled_batches": baseline.kpis.get("unscheduled_batches", 0),
            "optimized_unscheduled_batches": optimized.kpis.get("unscheduled_batches", 0),
            "baseline_tardiness_sec": baseline.kpis.get("total_tardiness_sec", 0),
            "optimized_tardiness_sec": optimized.kpis.get("total_tardiness_sec", 0),
            "baseline_makespan_sec": baseline.kpis.get("makespan_sec", 0),
            "optimized_makespan_sec": optimized.kpis.get("makespan_sec", 0),
            "baseline_setup_sec": baseline.kpis.get("sequence_setup_sec", 0),
            "optimized_setup_sec": optimized.kpis.get("sequence_setup_sec", 0),
            "baseline_heavy_adjacencies": baseline.kpis.get("heavy_adjacencies", 0),
            "optimized_heavy_adjacencies": optimized.kpis.get("heavy_adjacencies", 0),
            "baseline_wall_sec": round(run["baseline_wall_sec"], 4),
            "optimized_wall_sec": round(run["optimized_wall_sec"], 4),
        })

        if args.replan_every > 0 and (index + 1) % args.replan_every == 0 and optimized.success:
            replay = run_replan(plant, scenario, optimized, legacy_compat=args.legacy_compat)
            replay_result = replay["result"]
            replan_rows.append({
                "file": path.name,
                "regime": meta.get("regime", "unknown"),
                "status": replay_result.status,
                "valid": bool(replay["validation"]["valid"]),
                "frozen_jobs": replay["frozen_jobs"],
                "frozen_preserved": replay["frozen_preserved"],
                "outage_machine": replay["outage_machine"],
                "unscheduled_batches": replay_result.kpis.get("unscheduled_batches", 0),
                "tardiness_sec": replay_result.kpis.get("total_tardiness_sec", 0),
                "wall_sec": round(replay["wall_sec"], 4),
            })

    if rows:
        with open(out / "daily_results.csv", "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    if replan_rows:
        with open(out / "replan_results.csv", "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(replan_rows[0]))
            writer.writeheader()
            writer.writerows(replan_rows)

    summary = summarize(rows)
    summary["replan_cases"] = len(replan_rows)
    summary["replan_valid_cases"] = sum(1 for row in replan_rows if row["valid"])
    summary["replan_all_frozen_preserved_cases"] = sum(
        1 for row in replan_rows if row["frozen_jobs"] == row["frozen_preserved"]
    )
    by_regime: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        by_regime.setdefault(str(row["regime"]), []).append(row)
    summary["by_regime"] = {regime: summarize(group) for regime, group in by_regime.items()}
    with open(out / "summary.json", "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
