from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from .lot_sizing import adaptive_split_qty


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


def load_yaml(path: str | Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def split_qty(total: int, max_lot: int) -> List[int]:
    """Legacy max-only splitter retained for backward-compatible callers."""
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
    t = str(t or "").lower()
    return "master" in t


def type_is_final(t: str) -> bool:
    return str(t or "").strip().lower() == "final"


def is_route_final_job(job: Job) -> bool:
    """Route ordinal is a lot identity; the compound type identifies Final."""
    return job.source == "route" and type_is_final(job.compound_type)


def type_is_rework(t: str) -> bool:
    return "rework" in str(t or "").lower()


def interval_overlaps(
    a0: float,
    a1: float,
    b0: float,
    b1: float,
    eps: float = 1e-9,
) -> bool:
    return max(a0, b0) < min(a1, b1) - eps


def eligible_machines(
    compound: str,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> List[str]:
    if compound in set(scenario.get("blocked_compounds", [])):
        return []
    comp = plant["compounds"][compound]
    rules = plant["rules"]
    t = str(comp["type"])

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
        if compound in set(
            rules.get("b_extra_masters", ["DJKUW", "DHSUW"])
        ):
            if "B" not in machines:
                machines.append("B")
        if rules.get("b_permissive_master_mode", False) and type_is_master(t):
            if "B" not in machines:
                machines.append("B")

    c_normal = set(
        rules.get(
            "c_normal_compounds",
            ["CHSUX", "CJKUX", "DHSUW", "DJKUW"],
        )
    )
    c_line_rework = set(
        rules.get(
            "c_line_rework_compounds",
            ["AHSUW", "AHTUW", "ZJKUW", "ZJKVW"],
        )
    )
    if compound in c_normal or compound in c_line_rework:
        machines.append("C")
    if compound == "BINVX" and scenario.get(
        "allow_emergency_binvx_on_c", False
    ):
        machines.append("C")

    if compound in c_line_rework and scenario.get(
        "allow_emergency_line_rework_on_b", False
    ):
        if "B" not in machines:
            machines.append("B")

    if t == "Process Rework":
        machines = [m for m in machines if m == "A"]
    if compound == "BHLVX":
        machines = [m for m in machines if m == "A"]
    if t in {"CQR", "900"}:
        machines = [m for m in machines if m == "B"]
    return list(dict.fromkeys(machines))


def lot_limit(
    compound: str,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> int:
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
    for machine in eligible_machines(compound, plant, scenario):
        windows = scenario.get("shifts", {}).get(machine, [])
        if not windows:
            continue
        win = max(
            int(shift["end_sec"]) - int(shift["start_sec"])
            for shift in windows
        )
        mix = comp["mix_sec"].get(machine)
        if mix is None:
            mix = rules.get("duration_fallback_sec", {}).get(compound, {}).get(
                machine
            )
        if mix is None or int(mix) <= 0:
            continue
        fixed = 0
        if machine == "B" and compound in {"CCQRW", "CKUW"}:
            fixed += int(
                plant["compounds"]["FCQRW"]["mix_sec"].get("B", 240)
            )
        if machine == "C" and compound in {"AHSUW", "AHTUW"}:
            fixed += int(rules.get("c_zflap_clean_sec", 180))
        gap = int(
            comp.get(
                "inter_batch_gap_sec",
                rules.get("default_inter_batch_gap_sec", 0),
            )
        )
        usable = max(0, win - fixed)
        if gap > 0:
            cap = max(0, int((usable + gap) // (int(mix) + gap)))
        else:
            cap = max(0, usable // int(mix))
        if cap > 0:
            cap_candidates.append(cap)
    shift_fit_lim = max(cap_candidates) if cap_candidates else rule_lim
    return max(1, min(rule_lim, shift_fit_lim))


def _route_stage_coeff(
    product: str,
    compound: str,
    plant: Dict[str, Any],
) -> float:
    return float(
        plant.get("route_stage_coefficients", {})
        .get(product, {})
        .get(compound, 1.0)
    )


def generate_jobs(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> Tuple[
    List[Job],
    List[Tuple[str, str]],
    Dict[str, List[str]],
    List[str],
]:
    jobs: List[Job] = []
    precedence: List[Tuple[str, str]] = []
    compound_lot_order: Dict[str, List[str]] = {}
    warnings: List[str] = []

    horizon = int(scenario["horizon_sec"])
    default_due = int(scenario.get("default_due_sec", horizon))
    allow_unmet = bool(scenario.get("allow_unmet", True))
    usable_inventory = {
        key: int(value)
        for key, value in scenario.get("usable_inventory", {}).items()
    }
    inventory_remaining = dict(usable_inventory)
    demand_by_product = {
        key: int(value)
        for key, value in scenario.get("demand_by_product", {}).items()
    }
    product_due = {
        key: int(value)
        for key, value in scenario.get("due_by_product_sec", {}).items()
    }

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
        final_compound = str(route[-1])
        final_spec = plant["compounds"].get(final_compound, {})
        if not type_is_final(final_spec.get("type", "")):
            raise ValueError(
                f"demand for {product!r} requires a Final compound; "
                f"route ends with {final_compound!r} of type {final_spec.get('type')!r}"
            )

        downstream_final_equiv = float(gross_final_demand)
        stage_required: Dict[str, int] = {}
        for compound in reversed(route):
            coeff = _route_stage_coeff(product, compound, plant)
            gross_needed = math.ceil(downstream_final_equiv * coeff - 1e-9)
            inv = min(
                inventory_remaining.get(compound, 0),
                gross_needed,
            )
            inventory_remaining[compound] = max(
                0,
                inventory_remaining.get(compound, 0) - inv,
            )
            net = max(0, gross_needed - inv)
            stage_required[compound] = net
            if coeff > 0:
                downstream_final_equiv = net / coeff
            else:
                downstream_final_equiv = 0

        for stage_index, compound in enumerate(route):
            quantity = stage_required.get(compound, 0)
            if quantity <= 0:
                route_job_groups[(product, stage_index)] = []
                continue
            limit = lot_limit(compound, plant, scenario)
            lots = adaptive_split_qty(
                quantity, compound, plant, scenario, hard_max=limit
            )
            group: List[Job] = []
            for lot_index, lot_quantity in enumerate(lots, start=1):
                job = Job(
                    id=(
                        f"{product}__S{stage_index + 1}__{compound}__L{lot_index}"
                    ),
                    compound=compound,
                    qty=lot_quantity,
                    product=product,
                    stage_index=stage_index,
                    stage_count=len(route),
                    compound_type=plant["compounds"][compound]["type"],
                    age_after_sec=int(
                        plant["compounds"][compound].get("age_after_sec", 0)
                    ),
                    due_sec=(
                        product_due.get(product, default_due)
                        if type_is_final(plant["compounds"][compound]["type"])
                        else None
                    ),
                    release_sec=int(
                        scenario.get("release_by_compound_sec", {}).get(
                            compound, 0
                        )
                    ),
                    mandatory=not allow_unmet,
                    stream_coeff=_route_stage_coeff(
                        product, compound, plant
                    ),
                    source="route",
                )
                jobs.append(job)
                group.append(job)
                compound_lot_order.setdefault(compound, []).append(job.id)
            route_job_groups[(product, stage_index)] = group

        for stage_index in range(len(route) - 1):
            upstream = route_job_groups.get((product, stage_index), [])
            downstream = route_job_groups.get((product, stage_index + 1), [])
            if not upstream or not downstream:
                continue
            upstream_coeff = _route_stage_coeff(
                product, route[stage_index], plant
            )
            downstream_coeff = _route_stage_coeff(
                product, route[stage_index + 1], plant
            )
            upstream_ranges = []
            current = 0.0
            for job in upstream:
                width = job.qty / max(upstream_coeff, 1e-9)
                upstream_ranges.append((job, current, current + width))
                current += width
            downstream_ranges = []
            current = 0.0
            for job in downstream:
                width = job.qty / max(downstream_coeff, 1e-9)
                downstream_ranges.append((job, current, current + width))
                current += width
            for upstream_job, a0, a1 in upstream_ranges:
                for downstream_job, b0, b1 in downstream_ranges:
                    if interval_overlaps(a0, a1, b0, b1):
                        precedence.append(
                            (upstream_job.id, downstream_job.id)
                        )

    for compound, raw_quantity in scenario.get(
        "direct_requirements", {}
    ).items():
        quantity = int(raw_quantity)
        if quantity <= 0:
            continue
        if compound not in plant["compounds"]:
            warnings.append(f"Unknown direct compound {compound}; skipped")
            continue
        limit = lot_limit(compound, plant, scenario)
        lots = adaptive_split_qty(
            quantity, compound, plant, scenario, hard_max=limit
        )
        for lot_index, lot_quantity in enumerate(lots, start=1):
            job = Job(
                id=f"DIRECT__{compound}__L{lot_index}",
                compound=compound,
                qty=lot_quantity,
                product=f"DIRECT:{compound}",
                stage_index=0,
                stage_count=1,
                compound_type=plant["compounds"][compound]["type"],
                age_after_sec=int(
                    plant["compounds"][compound].get("age_after_sec", 0)
                ),
                due_sec=int(scenario.get("direct_due_sec", default_due)),
                release_sec=int(
                    scenario.get("release_by_compound_sec", {}).get(compound, 0)
                ),
                mandatory=not allow_unmet,
                source="direct",
            )
            jobs.append(job)
            compound_lot_order.setdefault(compound, []).append(job.id)

    rework_map = plant.get("line_rework_to_main", {})
    main_plan = scenario.get("main_compound_planned_batches", {})
    for rework, raw_requested in scenario.get(
        "line_rework_requested", {}
    ).items():
        requested = int(raw_requested)
        if requested <= 0:
            continue
        main = rework_map.get(rework)
        capped = requested
        if main:
            base = int(usable_inventory.get(main, 0)) + int(
                main_plan.get(main, 0)
            )
            fraction = float(
                plant["rules"].get("line_rework_daily_fraction", 0.30)
            )
            capped = min(
                requested,
                int(math.floor(fraction * base + 1e-9)),
            )
            if capped < requested:
                warnings.append(
                    f"{rework} capped from {requested} to {capped} by "
                    f"{fraction:.0%} rework rule vs {main}"
                )
        else:
            warnings.append(
                f"No main-compound mapping for line rework {rework}; "
                "30% cap not applied"
            )
        if capped <= 0:
            continue
        limit = lot_limit(rework, plant, scenario)
        lots = adaptive_split_qty(
            capped, rework, plant, scenario, hard_max=limit
        )
        for lot_index, lot_quantity in enumerate(lots, start=1):
            job = Job(
                id=f"REWORK__{rework}__L{lot_index}",
                compound=rework,
                qty=lot_quantity,
                product=f"REWORK:{rework}",
                stage_index=0,
                stage_count=1,
                compound_type=plant["compounds"][rework]["type"],
                due_sec=int(scenario.get("direct_due_sec", default_due)),
                release_sec=int(
                    scenario.get("release_by_compound_sec", {}).get(rework, 0)
                ),
                mandatory=not allow_unmet,
                source="line_rework",
            )
            jobs.append(job)
            compound_lot_order.setdefault(rework, []).append(job.id)

    separation_compounds = set(
        plant["rules"].get(
            "special_final_120min_compounds",
            ["GIKUW", "GILUW", "GJKVW"],
        )
    )
    for compound in separation_compounds:
        # compound_lot_order is already in the generator's physical lot order.
        # String-sorting IDs would place L10 before L2 and corrupt precedence.
        ids = list(compound_lot_order.get(compound, []))
        for left, right in zip(ids, ids[1:]):
            precedence.append((left, right))

    return jobs, precedence, compound_lot_order, warnings


def machine_duration(job: Job, machine: str, plant: Dict[str, Any]) -> int:
    comp = plant["compounds"][job.compound]
    value = comp["mix_sec"].get(machine)
    if value is None:
        fallback = (
            plant["rules"]
            .get("duration_fallback_sec", {})
            .get(job.compound, {})
            .get(machine)
        )
        if fallback is None:
            raise ValueError(f"No duration for {job.compound} on {machine}")
        value = fallback
    inter_batch_gap = int(
        comp.get(
            "inter_batch_gap_sec",
            plant["rules"].get("default_inter_batch_gap_sec", 0),
        )
    )
    duration = int(
        job.qty * int(value)
        + max(0, job.qty - 1) * inter_batch_gap
    )
    if machine == "B" and job.compound in {"CCQRW", "CKUW"}:
        duration += int(
            plant["compounds"]["FCQRW"]["mix_sec"].get("B", 240)
        )
    if machine == "C" and job.compound in {"AHSUW", "AHTUW"}:
        duration += int(plant["rules"].get("c_zflap_clean_sec", 180))
    return duration


def transition_setup(
    first: Job,
    second: Job,
    machine: str,
    plant: Dict[str, Any],
) -> int:
    rules = plant["rules"]
    base = int(rules.get("between_priority_sec", {}).get(machine, 0))
    extra = 0
    if (
        machine == "B"
        and type_is_master(second.compound_type)
        and (
            type_is_final(first.compound_type)
            or type_is_rework(first.compound_type)
        )
    ):
        zflap = int(
            plant["compounds"]["ZFLAP"]["mix_sec"].get("B", 180)
        )
        extra += 2 * zflap
    return base + extra
