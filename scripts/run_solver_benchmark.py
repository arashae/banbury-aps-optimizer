#!/usr/bin/env python3
"""Reproducible benchmark runner for the Banbury APS solver portfolio."""
from __future__ import annotations

import argparse
import copy
import json
import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import optimizer as aps


PROFILES: dict[str, dict[str, Any]] = {
    "legacy_exact": {
        "engine": "milp",
        "objective_mode": "legacy_weighted",
    },
    "legacy_hybrid": {
        "engine": "hybrid",
        "objective_mode": "legacy_weighted",
    },
    "hierarchical_exact": {
        "engine": "milp",
        "objective_mode": "hierarchical_v3",
        "lexicographic_mip_rel_gap": 0.0,
        "lexicographic_proof_gap": 1.0e-9,
        "allow_approximate_lexicographic_proof": False,
    },
    "hierarchical_auto": {
        "engine": "auto",
        "objective_mode": "hierarchical_v3",
    },
    "hierarchical_base": {
        "engine": "hybrid",
        "objective_mode": "hierarchical_v3",
        "lns_enabled": False,
    },
    "hierarchical_lns": {
        "engine": "hybrid",
        "objective_mode": "hierarchical_v3",
        "lns_enabled": True,
    },
}


def commit_sha() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def one_run(
    plant: dict[str, Any],
    base: dict[str, Any],
    profile: str,
    repetition: int,
) -> dict[str, Any]:
    scenario = copy.deepcopy(base)
    scenario.update(PROFILES[profile])
    started = time.perf_counter()
    result = aps.solve_auto(plant, scenario)
    elapsed = time.perf_counter() - started

    # solve_auto owns the canonical prepared/normalized scenario and already runs
    # the independent release validator exactly once. Re-validating here used to
    # duplicate work, distort wall time, and risk evaluating against a separately
    # prepared state. Fallback is retained only for compatibility with old results.
    validation = result.kpis.get("validation")
    if not isinstance(validation, dict):
        validation = aps.validate_result(result, plant, scenario)

    kpis = result.kpis
    policy = kpis.get("policy_objective", {})
    return {
        "profile": profile,
        "objective_mode": scenario["objective_mode"],
        "repetition": repetition,
        "wall_seconds_including_validation": elapsed,
        "status": result.status,
        "success": result.success,
        "valid": bool(validation.get("valid")),
        "release_eligible": bool(validation.get("release_eligible", False)),
        "validator_errors": validation.get("errors", []),
        "engine": kpis.get("engine"),
        "engine_revision": kpis.get("engine_revision"),
        "mip_gap": result.mip_gap,
        "objective_value": result.objective,
        "policy_objective": policy,
        "service_shortage_batches": policy.get(
            "total_service_shortage_batches"
        ),
        "max_shortage_ratio": policy.get("max_shortage_ratio"),
        "production_utility": policy.get("production_utility"),
        "lexicographic_optimal": kpis.get("lexicographic_optimal"),
        "lexicographic_stages": kpis.get("lexicographic_stages"),
        "lexicographic_proof_contract": kpis.get(
            "lexicographic_proof_contract"
        ),
        "solver_selection": kpis.get("solver_selection", {}),
        "requested_batches": kpis.get("requested_batches"),
        "unscheduled_batches": kpis.get("unscheduled_batches"),
        "mandatory_unscheduled_batches": kpis.get(
            "mandatory_unscheduled_batches"
        ),
        "total_tardiness_sec": policy.get(
            "total_tardiness_sec", kpis.get("total_tardiness_sec")
        ),
        "sequence_setup_sec": policy.get(
            "sequence_setup_sec", kpis.get("sequence_setup_sec")
        ),
        "makespan_sec": policy.get(
            "makespan_sec", kpis.get("makespan_sec")
        ),
        "baseline_machine_changes": policy.get(
            "baseline_machine_changes",
            kpis.get("baseline_machine_changes"),
        ),
        "baseline_start_deviation_sec": policy.get(
            "baseline_start_deviation_sec",
            kpis.get("baseline_start_deviation_sec"),
        ),
        "frozen_jobs": kpis.get("frozen_jobs"),
        "n_jobs": kpis.get("n_jobs"),
        "hierarchical_local_search": kpis.get("hierarchical_local_search"),
        "hierarchical_pair_swap": kpis.get("hierarchical_pair_swap"),
        "large_neighborhood_search": kpis.get(
            "large_neighborhood_search"
        ),
    }


def med(xs: list[Any]) -> float | None:
    ys = [float(x) for x in xs if x is not None]
    return statistics.median(ys) if ys else None


def markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Banbury APS benchmark run",
        "",
        "Reproducible solver evidence, not a factory-performance claim.",
        "",
        "## Summary",
        "",
        "| Profile | Policy | Valid runs | Fully proven | Median seconds | Median service shortage | Median worst shortage ratio | Median production utility | Median tardiness (s) | Median setup (s) | Median makespan (s) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, summary in payload["summary"].items():
        lines.append(
            f"| {name} | {summary['objective_mode']} | "
            f"{summary['valid_runs']}/{summary['runs']} | "
            f"{summary['fully_proven_runs']}/{summary['runs']} | "
            f"{summary['median_wall_seconds']} | "
            f"{summary['median_service_shortage_batches']} | "
            f"{summary['median_max_shortage_ratio']} | "
            f"{summary['median_production_utility']} | "
            f"{summary['median_tardiness_sec']} | "
            f"{summary['median_setup_sec']} | "
            f"{summary['median_makespan_sec']} |"
        )
    lines += [
        "",
        "## Rules",
        "",
        "- The headline shortage metric is `policy_objective.total_service_shortage_batches`; raw `unscheduled_batches` is retained only as a diagnostic because it can include upstream or optional work.",
        "- Compare engine-native objective values only inside the same objective mode.",
        "- `legacy_exact` proves global optimality only for the frozen weighted MILP when status is `OPTIMAL` and the reported gap is zero.",
        "- `hierarchical_exact` is lexicographic-optimal only when status is `OPTIMAL_LEXICOGRAPHIC` and every recorded stage has `proven_optimal: true` under its recorded proof contract.",
        "- `LEXICOGRAPHIC_LIMIT_REACHED` is a feasible partial-proof result, not a global-optimality certificate.",
        "- Hierarchical hybrid/LNS profiles are compared by `policy_objective.lexicographic_key`, never by the legacy scalar diagnostic.",
        "- Every accepted run must have solver success, `valid: true`, and `release_eligible: true` from the single independent release validation performed by `solve_auto`.",
        "- Replanning acceptance additionally requires frozen-job preservation and zero downtime overlap; inspect `benchmark.json`.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", required=True, type=Path)
    parser.add_argument(
        "--profiles",
        default=(
            "legacy_exact,hierarchical_exact,hierarchical_auto,"
            "hierarchical_base,hierarchical_lns"
        ),
    )
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("artifacts/benchmark")
    )
    args = parser.parse_args()
    names = [x.strip() for x in args.profiles.split(",") if x.strip()]
    if args.repetitions < 1 or any(x not in PROFILES for x in names):
        parser.error(
            "valid profiles: "
            + ", ".join(PROFILES)
            + "; repetitions must be >= 1"
        )

    plant = aps.load_yaml(ROOT / "plant.yaml")
    scenario_path = (
        args.scenario
        if args.scenario.is_absolute()
        else ROOT / args.scenario
    )
    base = aps.load_yaml(scenario_path)
    records = [
        one_run(plant, base, name, repeat)
        for name in names
        for repeat in range(args.repetitions)
    ]

    summary = {}
    for name in names:
        rows = [row for row in records if row["profile"] == name]
        summary[name] = {
            "objective_mode": PROFILES[name]["objective_mode"],
            "runs": len(rows),
            "valid_runs": sum(
                bool(row["valid"] and row["release_eligible"]) for row in rows
            ),
            "fully_proven_runs": sum(
                bool(row.get("lexicographic_optimal"))
                or (
                    row.get("objective_mode") == "legacy_weighted"
                    and row.get("status") == "OPTIMAL"
                    and (
                        row.get("mip_gap") is None
                        or float(row["mip_gap"]) <= 1e-12
                    )
                )
                for row in rows
            ),
            "median_wall_seconds": med(
                [row["wall_seconds_including_validation"] for row in rows]
            ),
            "median_service_shortage_batches": med(
                [row["service_shortage_batches"] for row in rows]
            ),
            "median_max_shortage_ratio": med(
                [row["max_shortage_ratio"] for row in rows]
            ),
            "median_production_utility": med(
                [row["production_utility"] for row in rows]
            ),
            "median_unscheduled_batches": med(
                [row["unscheduled_batches"] for row in rows]
            ),
            "median_tardiness_sec": med(
                [row["total_tardiness_sec"] for row in rows]
            ),
            "median_setup_sec": med(
                [row["sequence_setup_sec"] for row in rows]
            ),
            "median_makespan_sec": med(
                [row["makespan_sec"] for row in rows]
            ),
        }

    payload = {
        "metadata": {
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "scenario": str(args.scenario),
            "commit_sha": commit_sha(),
            "python": sys.version,
            "platform": platform.platform(),
            "repetitions": args.repetitions,
            "profiles": names,
            "timing_scope": (
                "one solve_auto call including its single independent release validation"
            ),
            "primary_shortage_metric": (
                "policy_objective.total_service_shortage_batches"
            ),
        },
        "summary": summary,
        "records": records,
    }
    output = (
        args.output_dir
        if args.output_dir.is_absolute()
        else ROOT / args.output_dir
    )
    output.mkdir(parents=True, exist_ok=True)
    (output / "benchmark.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
    (output / "BENCHMARK_REPORT.md").write_text(
        markdown(payload), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
