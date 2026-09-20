#!/usr/bin/env python3
"""Reproducible benchmark runner for the Banbury APS solver portfolio."""
from __future__ import annotations
import argparse, copy, json, platform, statistics, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import optimizer as aps

PROFILES: dict[str, dict[str, Any]] = {
    "legacy_exact": {"engine": "milp", "objective_mode": "legacy_weighted",
                     "allow_legacy_exact_for_hierarchical": False},
    "legacy_hybrid": {"engine": "hybrid", "objective_mode": "legacy_weighted"},
    "hierarchical_auto": {"engine": "auto", "objective_mode": "hierarchical_v2",
                          "allow_legacy_exact_for_hierarchical": False},
    "hierarchical_base": {"engine": "auto", "objective_mode": "hierarchical_v2",
                          "allow_legacy_exact_for_hierarchical": False,
                          "lns_enabled": False},
    "hierarchical_lns": {"engine": "auto", "objective_mode": "hierarchical_v2",
                         "allow_legacy_exact_for_hierarchical": False,
                         "lns_enabled": True},
}

def commit_sha() -> str | None:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None

def one_run(plant: dict[str, Any], base: dict[str, Any], profile: str, repetition: int) -> dict[str, Any]:
    scenario = copy.deepcopy(base)
    scenario.update(PROFILES[profile])
    started = time.perf_counter()
    result = aps.solve_auto(plant, scenario)
    validation = aps.validate_result(result, plant, scenario)
    elapsed = time.perf_counter() - started
    kpis = result.kpis
    return {
        "profile": profile, "objective_mode": scenario["objective_mode"],
        "repetition": repetition, "wall_seconds_including_validation": elapsed,
        "status": result.status, "success": result.success,
        "valid": bool(validation.get("valid")),
        "validator_errors": validation.get("errors", []),
        "engine": kpis.get("engine"), "mip_gap": result.mip_gap,
        "objective_value": result.objective,
        "policy_objective": kpis.get("policy_objective", {}),
        "requested_batches": kpis.get("requested_batches"),
        "unscheduled_batches": kpis.get("unscheduled_batches"),
        "mandatory_unscheduled_batches": kpis.get("mandatory_unscheduled_batches"),
        "total_tardiness_sec": kpis.get("total_tardiness_sec"),
        "sequence_setup_sec": kpis.get("sequence_setup_sec"),
        "makespan_sec": kpis.get("makespan_sec"),
        "baseline_machine_changes": kpis.get("baseline_machine_changes"),
        "baseline_start_deviation_sec": kpis.get("baseline_start_deviation_sec"),
        "frozen_jobs": kpis.get("frozen_jobs"), "n_jobs": kpis.get("n_jobs"),
        "large_neighborhood_search": kpis.get("large_neighborhood_search"),
    }

def med(xs: list[Any]) -> float | None:
    ys = [float(x) for x in xs if x is not None]
    return statistics.median(ys) if ys else None

def markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Banbury APS benchmark run", "",
        "Reproducible solver evidence, not a factory-performance claim.", "",
        "## Summary", "",
        "| Profile | Policy | Valid runs | Median seconds | Median shortage | Median tardiness (s) | Median setup (s) | Median makespan (s) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, s in payload["summary"].items():
        lines.append(f"| {name} | {s['objective_mode']} | {s['valid_runs']}/{s['runs']} | {s['median_wall_seconds']} | {s['median_unscheduled_batches']} | {s['median_tardiness_sec']} | {s['median_setup_sec']} | {s['median_makespan_sec']} |")
    lines += ["", "## Rules", "", "- Compare objective values only inside one objective mode.",
        "- legacy_exact proves global optimality only for its legacy weighted MILP when status is OPTIMAL and gap is zero.",
        "- hierarchical_auto is compared by the policy_objective lexicographic tuple, never by a reconstructed scalar score.",
        "- Every accepted run must have valid: true from the independent validator.",
        "- Replanning acceptance additionally requires frozen-job preservation and zero downtime overlap; inspect benchmark.json."]
    return "\n".join(lines) + "\n"

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", required=True, type=Path)
    parser.add_argument("--profiles", default="legacy_exact,legacy_hybrid,hierarchical_base,hierarchical_lns")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/benchmark"))
    args = parser.parse_args()
    names = [x.strip() for x in args.profiles.split(",") if x.strip()]
    if args.repetitions < 1 or any(x not in PROFILES for x in names):
        parser.error("valid profiles: " + ", ".join(PROFILES) + "; repetitions must be >= 1")
    plant = aps.load_yaml(ROOT / "plant.yaml")
    scenario_path = args.scenario if args.scenario.is_absolute() else ROOT / args.scenario
    base = aps.load_yaml(scenario_path)
    records = [one_run(plant, base, name, repeat) for name in names for repeat in range(args.repetitions)]
    summary = {}
    for name in names:
        rows = [r for r in records if r["profile"] == name]
        summary[name] = {
            "objective_mode": PROFILES[name]["objective_mode"], "runs": len(rows),
            "valid_runs": sum(bool(r["valid"]) for r in rows),
            "median_wall_seconds": med([r["wall_seconds_including_validation"] for r in rows]),
            "median_unscheduled_batches": med([r["unscheduled_batches"] for r in rows]),
            "median_tardiness_sec": med([r["total_tardiness_sec"] for r in rows]),
            "median_setup_sec": med([r["sequence_setup_sec"] for r in rows]),
            "median_makespan_sec": med([r["makespan_sec"] for r in rows]),
        }
    payload = {"metadata": {"created_at_utc": datetime.now(timezone.utc).isoformat(),
               "scenario": str(args.scenario), "commit_sha": commit_sha(), "python": sys.version,
               "platform": platform.platform(), "repetitions": args.repetitions, "profiles": names,
               "timing_scope": "solve_auto plus independent validation"},
               "summary": summary, "records": records}
    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    (output / "benchmark.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (output / "BENCHMARK_REPORT.md").write_text(markdown(payload), encoding="utf-8")
    print(json.dumps(summary, indent=2))

if __name__ == "__main__":
    main()
