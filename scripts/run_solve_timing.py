"""How long does one realistic input take to answer?

Reports solve time against instance size for every engine, and separates three
outcomes that all look like "an answer":

  proven optimal   the engine closed the model and can prove it
  timed out        the engine returned nothing, or an unproven partial plan
  partial          it returned a plan that leaves demand unmet
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import banbury_aps as o  # noqa: E402
from banbury_aps.api import heuristic_solve  # noqa: E402


def describe(result, jobs: int, demand_batches: int) -> str:
    rows = len(result.schedule)
    made = sum(int(r["qty_batches"]) for r in result.schedule)
    optimal = bool(result.kpis.get("lexicographic_exact_optimal"))
    unscheduled = int(result.kpis.get("unscheduled_jobs", 0))
    if result.status.startswith("OPTIMAL") and optimal and unscheduled == 0:
        verdict = "proven optimal"
    elif result.status.startswith("OPTIMAL"):
        verdict = "optimal but short"
    elif "LIMIT" in result.status:
        verdict = "timed out"
    else:
        verdict = f"partial ({unscheduled}/{jobs} jobs dropped)"
    return f"{rows:>3}/{jobs} rows, {made:>4} batches, {verdict}"


def timed(fn):
    started = time.time()
    try:
        return fn(), time.time() - started, None
    except Exception as exc:
        return None, time.time() - started, exc


def run_case(plant, template, demand, limit):
    scenario = dict(template)
    scenario["demand_by_product"] = demand
    scenario["solver_time_limit_sec"] = limit
    scenario.pop("line_rework_requested", None)

    jobs, _, _, _ = o.generate_jobs(plant, dict(scenario))
    batches = sum(demand.values())
    print(
        f"\n  demand {batches:>4} batches across {len(demand):>2} products "
        f"-> {len(jobs):>2} priorities"
    )

    for engine in ("heuristic", "v5", "v6"):
        patch = dict(scenario)
        if engine == "heuristic":
            patch["engine"] = "heuristic"
        elif engine == "v6":
            patch["engine"] = "exact_v6"
            patch["objective_mode"] = "hierarchical_v4"
            patch["service_horizon_sec"] = patch.get("horizon_sec")
            patch["planning_horizon_sec"] = patch.get("horizon_sec")

        def call():
            if engine == "heuristic":
                return heuristic_solve(plant, patch, restarts=1)
            return o.solve(plant, patch)

        result, elapsed, error = timed(call)
        if error is not None:
            print(f"    {engine:<11} {elapsed:>6.2f}s  refused: {str(error)[:70]}")
        else:
            print(
                f"    {engine:<11} {elapsed:>6.2f}s  "
                f"{describe(result, len(jobs), batches)}"
            )


def main() -> int:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    plant = o.load_yaml(ROOT / "plant.yaml")
    real_day = o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml")
    small = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")

    print(f"per-solve time limit: {limit}s")

    print("\n=== shipped examples ===")
    for name in ("scenario_small", "scenario_stress"):
        scenario = o.load_yaml(ROOT / "examples" / f"{name}.yaml")
        jobs, _, _, _ = o.generate_jobs(plant, dict(scenario))
        batches = sum(int(v) for v in scenario.get("demand_by_product", {}).values())
        print(
            f"\n  {name}: {batches:>4} batches across "
            f"{len(scenario.get('demand_by_product', {})):>2} products "
            f"-> {len(jobs):>2} priorities"
        )
        for engine in ("heuristic", "v5", "v6"):
            patch = dict(scenario)
            patch["solver_time_limit_sec"] = limit
            if engine == "heuristic":
                patch["engine"] = "heuristic"
            elif engine == "v6":
                patch["engine"] = "exact_v6"
                patch["objective_mode"] = "hierarchical_v4"
                patch["service_horizon_sec"] = patch.get("horizon_sec")
                patch["planning_horizon_sec"] = patch.get("horizon_sec")

            def call(p=patch, e=engine):
                if e == "heuristic":
                    return heuristic_solve(plant, p, restarts=1)
                return o.solve(plant, p)

            result, elapsed, error = timed(call)
            if error is not None:
                print(f"    {engine:<11} {elapsed:>6.2f}s  refused: {str(error)[:70]}")
            else:
                print(
                    f"    {engine:<11} {elapsed:>6.2f}s  "
                    f"{describe(result, len(jobs), batches)}"
                )

    print("\n=== one real day, growing the product count ===")
    waves: List[Dict[str, int]] = [
        {"HRU": 24},
        {"HRU": 24, "HSU": 20},
        {"HRU": 24, "HSU": 20, "IKU": 4, "IQU": 15},
        {"HRU": 24, "HSU": 20, "IKU": 4, "JKU": 20, "IOV": 20, "INV": 20},
        {
            "HRU": 24, "HRV": 20, "HSU": 20, "HTU": 6, "IKU": 4, "ILU": 4,
            "INV": 20, "IOV": 20, "IQU": 12, "IQV": 20, "IRU": 6, "JKU": 20,
        },
    ]
    for demand in waves:
        run_case(plant, real_day, demand, limit)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
