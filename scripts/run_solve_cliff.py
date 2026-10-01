"""Locate the size at which the exact backend stops returning a usable answer.

The heuristic answers instantly at any size but leaves work unscheduled once the
instance grows, so the practical question is where the exchange happens.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import banbury_aps as o  # noqa: E402
from banbury_aps.api import heuristic_solve  # noqa: E402

# Ordered so that adding one product grows the instance by one route.
LADDER = [
    ("HRU", 24), ("HSU", 20), ("IOV", 20), ("INV", 20), ("IQU", 12),
    ("JKU", 20), ("HRV", 20), ("IQV", 20), ("IQU", 15), ("ILU", 4),
    ("IRU", 6), ("HTU", 6),
]


def main() -> int:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    plant = o.load_yaml(ROOT / "plant.yaml")
    base = o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml")
    base.pop("line_rework_requested", None)

    print(f"per-solve time limit: {limit}s")
    print()
    print(f"{'products':>8} {'batches':>8} {'jobs':>5} | {'v5 time':>9} {'v5 result':<28} {'heur rows':>9}")
    print("-" * 82)

    for count in range(1, len(LADDER) + 1):
        demand = {name: qty for name, qty in LADDER[:count]}
        scenario = dict(base)
        scenario["demand_by_product"] = demand
        scenario["solver_time_limit_sec"] = limit
        try:
            jobs, _, _, _ = o.generate_jobs(plant, dict(scenario))
        except ValueError as exc:
            print(f"{count:>8} {sum(demand.values()):>8} {'-':>5} | rejected: {str(exc)[:40]}")
            continue

        started = time.time()
        try:
            result = o.solve(plant, scenario)
            exact_time = time.time() - started
            unscheduled = int(result.kpis.get("unscheduled_jobs", 0))
            if result.status.startswith("OPTIMAL") and unscheduled == 0:
                verdict = "proven optimal"
            elif result.status.startswith("OPTIMAL"):
                verdict = f"optimal, {unscheduled} priorities short"
            elif "LIMIT" in result.status:
                verdict = f"TIMEOUT, {len(result.schedule)} rows"
            else:
                verdict = result.status[:26]
        except Exception as exc:
            exact_time = time.time() - started
            verdict = f"refused: {str(exc)[:24]}"

        heur = dict(scenario)
        heur["engine"] = "heuristic"
        started = time.time()
        hresult = heuristic_solve(plant, heur, restarts=1)
        heur_time = time.time() - started

        print(
            f"{count:>8} {sum(demand.values()):>8} {len(jobs):>5} | "
            f"{exact_time:>8.2f}s {verdict:<28} {len(hresult.schedule):>4}/{len(jobs):<4} "
            f"{heur_time:>5.2f}s"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
