from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any, Dict, List

import yaml

BASE_DEMAND = {
    "RT01": 24, "RT02": 43, "RT03": 91, "RT04": 59, "RT05": 26,
    "RT06": 8, "RT07": 52, "RT08": 22, "RT09": 16, "RT10": 43,
    "RT11": 16, "RT12": 194, "RT13": 14,
}

REGIMES = ("normal", "peak", "downtime", "tight_due", "shared_inventory", "material_delay")


def build_shifts(days: int = 3) -> Dict[str, List[Dict[str, int]]]:
    shifts: Dict[str, List[Dict[str, int]]] = {"A": [], "B": [], "C": []}
    for day in range(days):
        base = day * 86400
        for start, end in ((0, 25200), (28800, 54000), (57600, 82800)):
            for machine in shifts:
                shifts[machine].append({"start_sec": base + start, "end_sec": base + end})
    return shifts


def _bounded_int(value: float, lo: int = 0) -> int:
    return max(lo, int(round(value)))


def _regime_for_day(day_index: int) -> str:
    return REGIMES[day_index % len(REGIMES)]


def _demand_vector(rng: random.Random, regime: str) -> Dict[str, int]:
    if regime == "normal":
        load = rng.uniform(0.55, 0.82)
    elif regime == "peak":
        load = rng.uniform(0.95, 1.18)
    else:
        load = rng.uniform(0.68, 0.95)
    out: Dict[str, int] = {}
    for product, base in BASE_DEMAND.items():
        out[product] = _bounded_int(base * load * rng.uniform(0.82, 1.18))
    if regime == "shared_inventory":
        out["RT04"] = max(out["RT04"], 40)
        out["RT06"] = max(out["RT06"], 18)
        out["RT11"] = max(out["RT11"], 20)
    return out


def _due_map(rng: random.Random, demand: Dict[str, int], regime: str, horizon: int) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for product, quantity in demand.items():
        if quantity <= 0:
            continue
        if regime == "tight_due":
            due = rng.randint(34 * 3600, 48 * 3600)
        elif regime == "peak":
            due = rng.randint(46 * 3600, 64 * 3600)
        else:
            due = rng.randint(44 * 3600, 68 * 3600)
        out[product] = min(horizon, due)
    return out


def _product_priority(rng: random.Random, regime: str) -> Dict[str, int]:
    priority: Dict[str, int] = {}
    if regime == "shared_inventory":
        priority[rng.choice(["RT04", "RT06", "RT11"])] = 100
    elif regime in {"peak", "tight_due"}:
        for product in rng.sample(["RT12", "RT03", "RT07", "RT04"], k=2):
            priority[product] = rng.choice([20, 50])
    return priority


def _inventory(rng: random.Random, regime: str) -> Dict[str, int]:
    inventory: Dict[str, int] = {}
    pool = ["MS01", "M108", "M208", "M103", "M203", "M104", "M204", "MS06"]
    for compound in rng.sample(pool, k=rng.randint(1, 4)):
        inventory[compound] = rng.randint(2, 18)
    if regime == "shared_inventory":
        inventory["MS01"] = rng.randint(5, 20)
    if regime == "peak":
        inventory = {key: max(0, value // 2) for key, value in inventory.items()}
    return {key: value for key, value in inventory.items() if value > 0}


def _downtime(rng: random.Random, regime: str, horizon: int) -> Dict[str, List[Dict[str, int]]]:
    out: Dict[str, List[Dict[str, int]]] = {"A": [], "B": [], "C": []}
    if regime != "downtime":
        return out
    machine = rng.choice(["A", "B", "C"])
    day = rng.randint(0, 1)
    nominal_start = day * 86400 + 28800
    start = nominal_start + rng.randint(900, 7200)
    duration = rng.randint(5400, 14400)
    end = min(day * 86400 + 54000, start + duration, horizon)
    if end > start:
        out[machine].append({"start_sec": start, "end_sec": end})
    return out


def _release_delays(rng: random.Random, regime: str) -> Dict[str, int]:
    if regime != "material_delay":
        return {}
    pool = ["M108", "M208", "M103", "M104", "MS01", "MS06"]
    return {compound: rng.randint(2 * 3600, 10 * 3600) for compound in rng.sample(pool, k=2)}


def make_scenario(day_index: int, seed: int, horizon: int = 259200) -> Dict[str, Any]:
    rng = random.Random(seed * 100003 + day_index * 1009)
    regime = _regime_for_day(day_index)
    demand = _demand_vector(rng, regime)
    return {
        "horizon_sec": horizon,
        "default_due_sec": horizon,
        "allow_unmet": True,
        "engine": "auto",
        "exact_job_threshold": 40,
        "exact_arc_threshold": 1800,
        "solver_time_limit_sec": 45,
        "mip_rel_gap": 0.02,
        "heuristic_restarts": 40,
        "heuristic_lookahead_sec": 3600,
        "heuristic_seed": seed + day_index,
        "local_search_enabled": True,
        "local_search_radius": 10,
        "local_search_passes": 12,
        "local_search_cross_machine": True,
        "pair_swap_enabled": True,
        "pair_swap_passes": 3,
        "pair_swap_max_distance": 0,
        "allow_emergency_ms06_on_c": False,
        "allow_emergency_line_rework_on_b": False,
        "shifts": build_shifts(3),
        "machine_downtime": _downtime(rng, regime, horizon),
        "demand_by_product": demand,
        "usable_inventory": _inventory(rng, regime),
        "due_by_product_sec": _due_map(rng, demand, regime, horizon),
        "product_priority": _product_priority(rng, regime),
        "release_by_compound_sec": _release_delays(rng, regime),
        "blocked_compounds": [],
        "direct_requirements": {},
        "direct_due_sec": horizon,
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
        "baseline_schedule": {},
        "freeze_until_sec": None,
        "synthetic_meta": {"synthetic": True, "day_index": day_index, "seed": seed, "regime": regime},
    }


def generate_suite(out_dir: Path, days: int, seed: int) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: Dict[str, Any] = {"seed": seed, "days": days, "scenarios": []}
    counts = {regime: 0 for regime in REGIMES}
    for day in range(days):
        scenario = make_scenario(day, seed)
        regime = scenario["synthetic_meta"]["regime"]
        counts[regime] += 1
        name = f"day_{day + 1:03d}_{regime}.yaml"
        with open(out_dir / name, "w", encoding="utf-8") as handle:
            yaml.safe_dump(scenario, handle, sort_keys=False, allow_unicode=True)
        manifest["scenarios"].append({
            "file": name,
            "day_index": day,
            "regime": regime,
            "total_final_demand": sum(scenario["demand_by_product"].values()),
            "downtime_blocks": sum(len(value) for value in scenario["machine_downtime"].values()),
            "usable_inventory_batches": sum(scenario["usable_inventory"].values()),
        })
    manifest["regime_counts"] = counts
    with open(out_dir / "manifest.json", "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic synthetic Banbury APS backtest scenarios")
    parser.add_argument("--out", default="synthetic/generated")
    parser.add_argument("--days", type=int, default=42)
    parser.add_argument("--seed", type=int, default=1405)
    args = parser.parse_args()
    manifest = generate_suite(Path(args.out), args.days, args.seed)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
