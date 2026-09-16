from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple, Optional

import yaml

# -----------------------------
# Data structures
# -----------------------------
@dataclass
class Job:
    id: str
    compound: str
    qty: int
    product: str
    stage_index: int
    stage_count: int
    compound_type: str
    age_after_sec: int = 0
    due_sec: Optional[int] = None
    release_sec: int = 0
    mandatory: bool = True
    stream_coeff: float = 1.0
    preferred_machine: Optional[str] = None
    source: str = "route"


@dataclass
class SolveResult:
    status: str
    success: bool
    objective: Optional[float]
    mip_gap: Optional[float]
    solve_seconds: float
    message: str
    schedule: List[Dict[str, Any]]
    unscheduled: List[Dict[str, Any]]
    kpis: Dict[str, Any]


# -----------------------------
# Utility helpers
# -----------------------------
def load_yaml(path: str | Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def split_qty(total: int, max_lot: int) -> List[int]:
    if total <= 0:
        return []
    if max_lot <= 0:
        return [total]
    out = []
    q = total
    while q > 0:
        z = min(max_lot, q)
        out.append(z)
        q -= z
    return out


def type_is_master(t: str) -> bool:
    t = (t or "").lower()
    return "master" in t


def type_is_final(t: str) -> bool:
    return (t or "").lower() == "final"


def type_is_rework(t: str) -> bool:
    return "rework" in (t or "").lower()


def interval_overlaps(a0: float, a1: float, b0: float, b1: float, eps: float = 1e-9) -> bool:
    return max(a0, b0) < min(a1, b1) - eps


# -----------------------------
# Lot generation and plant policy
# -----------------------------
def eligible_machines(compound: str, plant: Dict[str, Any], scenario: Dict[str, Any]) -> List[str]:
    if compound in set(scenario.get("blocked_compounds", [])):
        return []
    comp = plant["compounds"][compound]
    rules = plant["rules"]
    t = comp["type"]

    override = rules.get("eligibility_overrides", {}).get(compound)
    if override is not None:
        return list(override)

    machines: List[str] = []
    if comp["mix_sec"].get("A") is not None:
        if not type_is_final(t) and t not in {"CQR", "900", "MSL", "White"}:
            machines.append("A")

    if comp["mix_sec"].get("B") is not None:
        if type_is_final(t) or t in {"CQR", "900", "MSL", "White"}:
            machines.append("B")
        if compound in set(rules.get("b_extra_masters", ["DJKUW", "DHSUW"])):
            if "B" not in machines:
                machines.append("B")
        if rules.get("b_permissive_master_mode", False) and type_is_master(t):
            if "B" not in machines:
                machines.append("B")

    c_normal = set(rules.get("c_normal_compounds", ["CHSUX", "CJKUX", "DHSUW", "DJKUW"]))
    c_line_rework = set(rules.get("c_line_rework_compounds", ["AHSUW", "AHTUW", "ZJKUW", "ZJKVW"]))
    if compound in c_normal or compound in c_line_rework:
        machines.append("C")
    if compound == "BINVX" and scenario.get("allow_emergency_binvx_on_c", False):
        machines.append("C")

    if compound in c_line_rework and scenario.get("allow_emergency_line_rework_on_b", False):
        if "B" not in machines:
            machines.append("B")

    if t == "Process Rework":
        machines = [m for m in machines if m == "A"]
    if compound == "BHLVX":
        machines = [m for m in machines if m == "A"]
    if t in {"CQR", "900"}:
        machines = [m for m in machines if m == "B"]
    return list(dict.fromkeys(machines))


def lot_limit(compound: str, plant: Dict[str, Any], scenario: Dict[str, Any]) -> int:
    comp = plant["compounds"][compound]
    rules = plant["rules"]
    t = comp["type"]

    if compound in rules.get("max_batches_per_priority", {}):
        rule_lim = int(rules["max_batches_per_priority"][compound])
    elif t == "Final":
        rule_lim = int(rules.get("final_default_max_batches_per_priority", 60))
    elif t == "Line Rework":
        rule_lim = int(rules.get("line_rework_max_batches_per_priority", 30))
    else:
        rule_lim = int(rules.get("default_max_batches_per_priority", 999999))

    cap_candidates = []
    for m in eligible_machines(compound, plant, scenario):
        windows = scenario.get("shifts", {}).get(m, [])
        if not windows:
            continue
        win = max(int(sh["end_sec"])-int(sh["start_sec"]) for sh in windows)
        mix = comp["mix_sec"].get(m)
        if mix is None:
            mix = rules.get("duration_fallback_sec", {}).get(compound, {}).get(m)
        if mix is None or int(mix) <= 0:
            continue
        fixed = 0
        if m == "B" and compound in {"CCQRW", "CKUW"}:
            fixed += int(plant["compounds"]["FCQRW"]["mix_sec"].get("B", 240))
        if m == "C" and compound in {"AHSUW", "AHTUW"}:
            fixed += int(rules.get("c_zflap_clean_sec", 180))
        gap = int(comp.get("inter_batch_gap_sec", rules.get("default_inter_batch_gap_sec", 0)))
        usable = max(0, win-fixed)
        if gap > 0:
            cap = max(0, int((usable + gap)//(int(mix)+gap)))
        else:
            cap = max(0, usable//int(mix))
        if cap > 0:
            cap_candidates.append(cap)
    shift_fit_lim = max(cap_candidates) if cap_candidates else rule_lim
    return max(1, min(rule_lim, shift_fit_lim))


def _route_stage_coeff(product: str, compound: str, plant: Dict[str, Any]) -> float:
    return float(plant.get("route_stage_coefficients", {}).get(product, {}).get(compound, 1.0))


def generate_jobs(plant: Dict[str, Any], scenario: Dict[str, Any]) -> Tuple[List[Job], List[Tuple[str, str]], Dict[str, List[str]], List[str]]:
    jobs: List[Job] = []
    precedence: List[Tuple[str, str]] = []
    compound_lot_order: Dict[str, List[str]] = {}
    warnings: List[str] = []

    horizon = int(scenario["horizon_sec"])
    default_due = int(scenario.get("default_due_sec", horizon))
    allow_unmet = bool(scenario.get("allow_unmet", True))
    usable_inventory = {k: int(v) for k, v in scenario.get("usable_inventory", {}).items()}
    inventory_remaining = dict(usable_inventory)
    demand_by_product = {k: int(v) for k, v in scenario.get("demand_by_product", {}).items()}
    product_due = {k: int(v) for k, v in scenario.get("due_by_product_sec", {}).items()}

    route_job_groups: Dict[Tuple[str, int], List[Job]] = {}
    for product, gross_final_demand in demand_by_product.items():
        if gross_final_demand <= 0:
            continue
        if product not in plant["routes"]:
            warnings.append(f"Unknown product route {product}; skipped")
            continue
        route = plant["routes"][product]
        if not route:
            continue

        downstream_final_equiv = float(gross_final_demand)
        stage_required: Dict[str, int] = {}
        for compound in reversed(route):
            coeff = _route_stage_coeff(product, compound, plant)
            gross_needed = math.ceil(downstream_final_equiv * coeff - 1e-9)
            inv = min(inventory_remaining.get(compound, 0), gross_needed)
            inventory_remaining[compound] = max(0, inventory_remaining.get(compound, 0) - inv)
            net = max(0, gross_needed - inv)
            stage_required[compound] = net
            if coeff > 0:
                downstream_final_equiv = net / coeff
            else:
                downstream_final_equiv = 0

        for si, compound in enumerate(route):
            q = stage_required.get(compound, 0)
            if q <= 0:
                route_job_groups[(product, si)] = []
                continue
            lim = lot_limit(compound, plant, scenario)
            lots = split_qty(q, lim)
            group: List[Job] = []
            for li, lotq in enumerate(lots, start=1):
                j = Job(
                    id=f"{product}__S{si+1}__{compound}__L{li}",
                    compound=compound,
                    qty=lotq,
                    product=product,
                    stage_index=si,
                    stage_count=len(route),
                    compound_type=plant["compounds"][compound]["type"],
                    age_after_sec=int(plant["compounds"][compound].get("age_after_sec", 0)),
                    due_sec=product_due.get(product, default_due) if si == len(route)-1 else None,
                    release_sec=int(scenario.get("release_by_compound_sec", {}).get(compound, 0)),
                    mandatory=not allow_unmet,
                    stream_coeff=_route_stage_coeff(product, compound, plant),
                    source="route",
                )
                jobs.append(j)
                group.append(j)
                compound_lot_order.setdefault(compound, []).append(j.id)
            route_job_groups[(product, si)] = group

        for si in range(len(route) - 1):
            up = route_job_groups.get((product, si), [])
            dn = route_job_groups.get((product, si + 1), [])
            if not up or not dn:
                continue
            up_coeff = _route_stage_coeff(product, route[si], plant)
            dn_coeff = _route_stage_coeff(product, route[si+1], plant)
            up_ranges = []
            cur = 0.0
            for j in up:
                width = j.qty / max(up_coeff, 1e-9)
                up_ranges.append((j, cur, cur + width))
                cur += width
            dn_ranges = []
            cur = 0.0
            for j in dn:
                width = j.qty / max(dn_coeff, 1e-9)
                dn_ranges.append((j, cur, cur + width))
                cur += width
            for uj, a0, a1 in up_ranges:
                for dj, b0, b1 in dn_ranges:
                    if interval_overlaps(a0, a1, b0, b1):
                        precedence.append((uj.id, dj.id))

    for compound, q0 in scenario.get("direct_requirements", {}).items():
        q = int(q0)
        if q <= 0:
            continue
        if compound not in plant["compounds"]:
            warnings.append(f"Unknown direct compound {compound}; skipped")
            continue
        lim = lot_limit(compound, plant, scenario)
        for li, lotq in enumerate(split_qty(q, lim), start=1):
            j = Job(
                id=f"DIRECT__{compound}__L{li}",
                compound=compound,
                qty=lotq,
                product=f"DIRECT:{compound}",
                stage_index=0,
                stage_count=1,
                compound_type=plant["compounds"][compound]["type"],
                age_after_sec=int(plant["compounds"][compound].get("age_after_sec", 0)),
                due_sec=int(scenario.get("direct_due_sec", default_due)),
                release_sec=int(scenario.get("release_by_compound_sec", {}).get(compound, 0)),
                mandatory=not allow_unmet,
                source="direct",
            )
            jobs.append(j)
            compound_lot_order.setdefault(compound, []).append(j.id)

    rework_map = plant.get("line_rework_to_main", {})
    main_plan = scenario.get("main_compound_planned_batches", {})
    for rw, req0 in scenario.get("line_rework_requested", {}).items():
        req = int(req0)
        if req <= 0:
            continue
        main = rework_map.get(rw)
        capped = req
        if main:
            base = int(usable_inventory.get(main, 0)) + int(main_plan.get(main, 0))
            frac = float(plant["rules"].get("line_rework_daily_fraction", 0.30))
            capped = min(req, int(math.floor(frac * base + 1e-9)))
            if capped < req:
                warnings.append(f"{rw} capped from {req} to {capped} by {frac:.0%} rework rule vs {main}")
        else:
            warnings.append(f"No main-compound mapping for line rework {rw}; 30% cap not applied")
        if capped <= 0:
            continue
        lim = int(plant["rules"].get("line_rework_max_batches_per_priority", 30))
        for li, lotq in enumerate(split_qty(capped, lim), start=1):
            j = Job(
                id=f"REWORK__{rw}__L{li}",
                compound=rw,
                qty=lotq,
                product=f"REWORK:{rw}",
                stage_index=0,
                stage_count=1,
                compound_type=plant["compounds"][rw]["type"],
                due_sec=int(scenario.get("direct_due_sec", default_due)),
                release_sec=int(scenario.get("release_by_compound_sec", {}).get(rw, 0)),
                mandatory=not allow_unmet,
                source="line_rework",
            )
            jobs.append(j)
            compound_lot_order.setdefault(rw, []).append(j.id)

    sep_set = set(plant["rules"].get("special_final_120min_compounds", ["GIKUW", "GILUW", "GJKVW"]))
    for c in sep_set:
        ids = sorted(compound_lot_order.get(c, []))
        for a, b in zip(ids, ids[1:]):
            precedence.append((a, b))

    return jobs, precedence, compound_lot_order, warnings


def machine_duration(job: Job, machine: str, plant: Dict[str, Any]) -> int:
    comp = plant["compounds"][job.compound]
    v = comp["mix_sec"].get(machine)
    if v is None:
        fallback = plant["rules"].get("duration_fallback_sec", {}).get(job.compound, {}).get(machine)
        if fallback is None:
            raise ValueError(f"No duration for {job.compound} on {machine}")
        v = fallback
    ib = int(comp.get("inter_batch_gap_sec", plant["rules"].get("default_inter_batch_gap_sec", 0)))
    dur = int(job.qty * int(v) + max(0, job.qty - 1) * ib)
    if machine == "B" and job.compound in {"CCQRW", "CKUW"}:
        dur += int(plant["compounds"]["FCQRW"]["mix_sec"].get("B", 240))
    if machine == "C" and job.compound in {"AHSUW", "AHTUW"}:
        dur += int(plant["rules"].get("c_zflap_clean_sec", 180))
    return dur


def transition_setup(i: Job, j: Job, machine: str, plant: Dict[str, Any]) -> int:
    rules = plant["rules"]
    base = int(rules.get("between_priority_sec", {}).get(machine, 0))
    extra = 0
    if machine == "B" and type_is_master(j.compound_type) and (type_is_final(i.compound_type) or type_is_rework(i.compound_type)):
        z = int(plant["compounds"]["ZFLAP"]["mix_sec"].get("B", 180))
        extra += 2 * z
    return base + extra
