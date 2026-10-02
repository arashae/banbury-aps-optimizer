from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import yaml

from .lot_sizing import adaptive_split_qty
from .model_parameters import nonnegative_seconds
from .plant_rules import PlantRules, resolve_plant_rules, resolved_plant_rules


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
    rules = plant["rules"]
    comp = plant["compounds"][compound]
    resolved = resolved_plant_rules(plant, scenario)
    policy = resolved.eligibility
    t = str(comp["type"])

    if compound in policy.blocked:
        return []

    override = policy.overrides.get(compound)
    if override is not None:
        return list(override)

    machines: List[str] = []
    if comp["mix_sec"].get("A") is not None:
        if t not in policy.types_excluded_from_a:
            machines.append("A")

    if comp["mix_sec"].get("B") is not None:
        if t in policy.types_included_on_b:
            machines.append("B")
        if compound in policy.b_extra_masters:
            if "B" not in machines:
                machines.append("B")
        if policy.b_permissive_master_mode and type_is_master(t):
            if "B" not in machines:
                machines.append("B")

    if compound in policy.c_normal_compounds or compound in policy.c_line_rework_compounds:
        machines.append("C")
    if compound in policy.emergency_on_c and policy.allow_emergency_on_c:
        machines.append("C")

    if compound in policy.emergency_on_b and policy.allow_emergency_on_b:
        if "B" not in machines:
            machines.append("B")

    forced = policy.forced_by_type.get(t)
    if forced is None:
        forced = policy.forced_by_compound.get(compound)
    if forced is not None:
        machines = [machine for machine in machines if machine in forced]
    return list(dict.fromkeys(machines))


def _priority_overhead_sec(
    resolved: PlantRules,
    plant: Dict[str, Any],
    compound: str,
    machine: str,
) -> int:
    """Fixed time a priority consumes on top of its batches, symbol phi_ri.

    The 900/CQR pre-clean and the C post-clean are surcharge triggers today. They
    are resolved from the same registry entries everywhere so the batch-cap fit
    and the schedule duration can never disagree.
    """
    fixed = 0
    if resolved.setup.requires_pre_clean(machine, compound):
        fixed += resolved.setup.pre_clean_sec(plant, machine)
    if resolved.setup.requires_c_cleaning(machine, compound):
        fixed += resolved.setup.c_cleaning_trigger_sec
    return fixed


def lot_limit(
    compound: str,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> int:
    comp = plant["compounds"][compound]
    resolved = resolved_plant_rules(plant, scenario)
    rule_lim = resolved.caps.cap(compound, str(comp["type"]), "A")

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
            mix = plant["rules"].get("duration_fallback_sec", {}).get(compound, {}).get(
                machine
            )
        if mix is None or int(mix) <= 0:
            continue
        usable = max(0, win - _priority_overhead_sec(resolved, plant, compound, machine))
        gap = resolved.processing.inter_batch_gap_sec(compound)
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


def _planned_batches_by_final(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, int]:
    """Batches the day must make of each final compound, from demand minus stock.

    The plant rule caps rework at 30% of "the inventory and the planned production
    of the main compound that day". Both terms are needed: without the planned
    production term the cap would collapse to zero for any parent with no opening
    stock, and all line rework would be dropped without a word.
    """
    routes = plant.get("routes", {})
    demand = scenario.get("demand_by_product", {}) or {}
    opening = scenario.get("usable_inventory", {}) or {}
    total: Dict[str, int] = {}
    for product, raw in demand.items():
        route = routes.get(product) or []
        if not route:
            continue
        final = str(route[-1])
        try:
            total[final] = total.get(final, 0) + max(0, int(raw))
        except (TypeError, ValueError):
            continue
    return {
        final: max(0, required - int(opening.get(final, 0) or 0))
        for final, required in total.items()
    }


def _line_rework_base_quantity(
    main_compound: str,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    usable_inventory: Mapping[str, int],
    main_plan: Mapping[str, int],
) -> int:
    """Reference quantity Q_p^base for the line-rework coverage cap.

    Resolution order, most explicit first:

    1. ``scenario.line_rework_base_by_compound`` for that compound,
    2. ``scenario.main_compound_planned_batches`` for that compound,
    3. the parent's opening inventory plus the batches the day must still make.

    ``main_compound_planned_batches`` was the only route to the planned-production
    term before it was derived from demand, which left every parent without
    opening stock with a base of zero.
    """
    explicit = scenario.get("line_rework_base_by_compound") or {}
    if isinstance(explicit, Mapping) and main_compound in explicit:
        return max(0, int(explicit[main_compound]))
    if main_compound in main_plan:
        return max(0, int(usable_inventory.get(main_compound, 0)) + int(
            main_plan[main_compound]
        ))
    to_make = _planned_batches_by_final(plant, scenario).get(main_compound)
    if to_make is not None:
        return int(usable_inventory.get(main_compound, 0)) + int(to_make)
    return int(usable_inventory.get(main_compound, 0))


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
    main_plan = scenario.get("main_compound_planned_batches", {}) or {}
    for rework, raw_requested in scenario.get(
        "line_rework_requested", {}
    ).items():
        requested = int(raw_requested)
        if requested <= 0:
            continue
        main = rework_map.get(rework)
        capped = requested
        if main:
            base = _line_rework_base_quantity(
                main, plant, scenario, usable_inventory, main_plan
            )
            fraction = resolved_plant_rules(plant, scenario).line_rework_fraction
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

    for compound in resolved_plant_rules(plant, scenario).special_final_compounds:
        # compound_lot_order is already in the generator's physical lot order.
        # String-sorting IDs would place L10 before L2 and corrupt precedence.
        ids = list(compound_lot_order.get(compound, []))
        for left, right in zip(ids, ids[1:]):
            precedence.append((left, right))

    return jobs, precedence, compound_lot_order, warnings


def machine_duration(job: Job, machine: str, plant: Dict[str, Any]) -> int:
    comp = plant["compounds"][job.compound]
    resolved = resolved_plant_rules(plant)
    value = comp["mix_sec"].get(machine)
    if value is None:
        value = (
            plant["rules"]
            .get("duration_fallback_sec", {})
            .get(job.compound, {})
            .get(machine)
        )
        if value is None:
            raise ValueError(f"No duration for {job.compound} on {machine}")
    duration = (
        job.qty * int(value)
        + resolved.processing.gap_total_sec(job.compound, job.qty)
        + resolved.processing.load_unload_total_sec(job.compound, machine, job.qty)
        + resolved.processing.fixed_inside_priority_total_sec(
            job.compound, machine, job.qty
        )
        + _priority_overhead_sec(resolved, plant, job.compound, machine)
    )
    return int(duration)


def transition_setup(
    first: Job,
    second: Job,
    machine: str,
    plant: Dict[str, Any],
) -> int:
    resolved = resolved_plant_rules(plant)
    explicit = resolved.setup.pairwise_sec(
        machine, first.compound, second.compound
    )
    if explicit is not None:
        return int(explicit)

    total = resolved.setup.base_sec(machine)
    if resolved.setup.requires_b_cleaning(
        machine, first.compound_type, second.compound_type
    ):
        compounds = plant["compounds"]
        cleaner = compounds.get(resolved.setup.cleaner_compound)
        if not isinstance(cleaner, dict) or "mix_sec" not in cleaner:
            raise ValueError(
                "B Final/Rework -> Master setup requires compound "
                f"{resolved.setup.cleaner_compound!r} with a mix_sec mapping"
            )
        mix = cleaner["mix_sec"]
        if not isinstance(mix, Mapping):
            raise ValueError(
                f"plant.compounds[{resolved.setup.cleaner_compound!r}].mix_sec "
                "must be a mapping"
            )
        total += resolved.setup.cleaning_batches() * int(
            nonnegative_seconds(
                mix.get(machine, 0),
                f"compounds[{resolved.setup.cleaner_compound}].mix_sec[{machine}]",
            )
        )
    return int(total)
