"""Solve a real one production day at several demand levels.

The plant's own workbook fixes the mix times and routes; only the demand vector
scales. Each level is run through every engine so the practical limit of the
exact backend and the shortfall of the heuristic are both visible.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import banbury_aps as o  # noqa: E402
from banbury_aps.api import heuristic_solve  # noqa: E402

BASE = {
    "HRU": 24, "HRV": 30, "HSU": 50, "HTU": 34, "IKU": 26,
    "ILU": 8, "INV": 30, "IOV": 22, "IQU": 12, "IQV": 26,
    "IRU": 16, "JKU": 60, "JKV": 14,
}


def scaled(factor: float) -> Dict[str, int]:
    return {k: max(0, int(round(v * factor))) for k, v in BASE.items()}


def run(plant, template, demand, engine, limit):
    scenario = dict(template)
    scenario["demand_by_product"] = demand
    scenario["solver_time_limit_sec"] = limit
    if engine == "heuristic":
        scenario["engine"] = "heuristic"
        return heuristic_solve(plant, scenario, restarts=1)
    if engine == "v6":
        scenario["engine"] = "exact_v6"
        scenario["objective_mode"] = "hierarchical_v4"
        scenario["service_horizon_sec"] = scenario.get("horizon_sec", 86400)
        scenario["planning_horizon_sec"] = scenario.get("horizon_sec", 86400)
    return o.solve(plant, scenario)


def main() -> int:
    plant = o.load_yaml(ROOT / "plant.yaml")
    template = o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml")
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 180

    print(f"time limit per exact solve: {limit}s")
    print()
    header = f"{'scale':>6} {'batches':>8} {'jobs':>5} | {'heuristic':<26} {'v5 exact':<26}"
    print(header)
    print("-" * len(header))

    for factor in (0.25, 0.40, 0.55, 0.70, 0.85, 1.00):
        demand = scaled(factor)
        batches = sum(demand.values())
        try:
            jobs, _, _, _ = o.generate_jobs(plant, dict(template, demand_by_product=demand))
            job_count = len(jobs)
        except ValueError as exc:
            print(f"{factor:>6.2f} {batches:>8} {'-':>5} | rejected: {str(exc)[:40]}")
            continue

        cells = []
        for engine in ("heuristic", "v5"):
            started = time.time()
            try:
                result = run(plant, template, demand, engine, limit)
                elapsed = time.time() - started
                cells.append(
                    f"{elapsed:>6.1f}s {result.status[:12]:<12} r={len(result.schedule):<3}"
                )
            except Exception as exc:
                cells.append(f"ERR {type(exc).__name__[:16]}")
        print(f"{factor:>6.2f} {batches:>8} {job_count:>5} | {cells[0]:<26} {cells[1]:<26}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
