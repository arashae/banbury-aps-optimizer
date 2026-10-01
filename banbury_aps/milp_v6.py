from __future__ import annotations

import math
import time
from typing import Any, Dict, Mapping, Tuple

import numpy as np
from scipy.optimize import milp

from .core import SolveResult, eligible_machines
from .plant_rules import resolved_plant_rules
from .final_inventory_milp import add_final_inventory_allocation_model
from .final_service_split_milp import (
    add_final_service_split_model,
    bind_final_service_to_material_outflow,
)
from .joint_checkpoint_milp import add_joint_checkpoint_service_model
from .joint_fixed_milp import add_joint_fixed_slot_model
from .joint_policy_milp import add_joint_policy_objective_model
from .joint_quantity_milp import add_joint_quantity_model
from .joint_stability_milp import add_joint_baseline_stability_model
from .joint_surplus_milp import add_joint_surplus_utility_model
from .lot_sizing import lot_size_bounds
from .machine_sequence_milp import add_machine_sequence_model
from .material_flow_milp import add_material_flow_model
from .material_provenance_milp import (
    DownstreamMaterialLot,
    InventoryMaterialLot,
    MaterialRequirement,
    ProducedMaterialLot,
    add_material_provenance_model,
)
from .milp_v4 import Builder
from .model_vnext import build_route_graph, resolve_horizon_policy
from .shift_extension_milp import add_shift_extension_model
from .v6_contract_policy import resolve_v6_contract_policy
from .v6_slot_requirements import minimum_v6_slots_by_operation
from .v6_stage_policy import exact_v6_stages


_SUPPORTED_MODES = {"hierarchical_v4", "lexicographic_v4"}
_SUPPORTED_ENGINES = {"exact_v6", "milp_v6", "checkpoint_milp_v6"}

# Largest per-product batch demand exact v6 has been verified to satisfy. Above
# this the engine's stage-1 objective is not linked to the demand quantity, so a
# "optimal" answer stops being meaningful and the case is refused instead.
_STAGE_ONE_COVERAGE_LIMIT = 16


def _status_name(status: int) -> str:
    return {
        0: "OPTIMAL",
        1: "LIMIT_REACHED",
        2: "INFEASIBLE",
        3: "UNBOUNDED",
        4: "ERROR",
    }.get(int(status), f"STATUS_{status}")


def _gap_of(result: Any) -> float | None:
    value = getattr(result, "mip_gap", None)
    if value is None:
        return None
    parsed = float(value)
    return parsed if np.isfinite(parsed) else None


def _expr_value(expr: Mapping[int, float], values: np.ndarray) -> float:
    return float(
        sum(float(coef) * float(values[int(idx)]) for idx, coef in expr.items())
    )


def _objective_vector(size: int, expr: Mapping[int, float]) -> np.ndarray:
    out = np.zeros(size, dtype=float)
    for variable, coefficient in expr.items():
        if abs(float(coefficient)) > 1e-15:
            out[int(variable)] = float(coefficient)
    return out


def _nonnegative_float(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be finite and non-negative")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError(f"{field} must be finite and non-negative")
    return parsed


def _positive_int(value: Any, field: str) -> int:
    parsed = _nonnegative_float(value, field)
    if parsed <= 0 or abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{field} must be a positive integer")
    return int(round(parsed))


def _positive_mapping(raw: Any, field: str) -> Dict[str, float]:
    if not isinstance(raw, Mapping):
        raise ValueError(f"{field} must be a mapping")
    out: Dict[str, float] = {}
    for key, value in raw.items():
        quantity = _nonnegative_float(value, f"{field}[{key!r}]")
        if quantity > 0:
            out[str(key)] = quantity
    return out


def _service_and_production_targets(
    scenario: Mapping[str, Any],
) -> tuple[Dict[str, float], Dict[str, float]]:
    """Separate customer demand from the prepared optional production cap."""
    production = _positive_mapping(
        scenario.get("demand_by_product", {}), "demand_by_product"
    )
    service = _positive_mapping(
        scenario.get("_service_demand_by_product", production),
        "_service_demand_by_product",
    )
    missing = sorted(set(service) - set(production))
    if missing:
        raise ValueError(
            "service demand is missing from prepared production target for: "
            + ", ".join(missing)
        )
    below = {
        product: (service[product], production.get(product, 0.0))
        for product in service
        if production.get(product, 0.0) + 1e-9 < service[product]
    }
    if below:
        raise ValueError(
            "prepared production target cannot be below service demand: "
            f"{below}"
        )
    return service, production


def _due_by_product(
    scenario: Mapping[str, Any],
    products: Mapping[str, float],
    default_due_sec: float,
) -> Dict[str, float]:
    raw = scenario.get("due_by_product_sec", {}) or {}
    if not isinstance(raw, Mapping):
        raise ValueError("due_by_product_sec must be a mapping")
    due: Dict[str, float] = {}
    for product in products:
        due[product] = _nonnegative_float(
            raw.get(product, default_due_sec),
            f"due_by_product_sec[{product!r}]",
        )
    return due


def _validate_supported_scope(
    plant: Mapping[str, Any], scenario: Mapping[str, Any]
) -> None:
    mode = str(scenario.get("objective_mode", "hierarchical_v4")).lower()
    if mode not in _SUPPORTED_MODES:
        raise ValueError(
            f"MILP v6 requires objective_mode in {sorted(_SUPPORTED_MODES)}"
        )
    engine = str(scenario.get("engine", "")).lower()
    if engine not in _SUPPORTED_ENGINES:
        raise ValueError(
            "MILP v6 is opt-in; set engine to one of "
            + ", ".join(sorted(_SUPPORTED_ENGINES))
        )

    unsupported = []
    if any(
        float(v) > 0
        for v in (scenario.get("direct_requirements", {}) or {}).values()
    ):
        unsupported.append("direct_requirements")
    if any(
        float(v) > 0
        for v in (scenario.get("line_rework_requested", {}) or {}).values()
    ):
        unsupported.append("line_rework_requested")
    if unsupported:
        raise ValueError(
            "exact_v6 checkpoint solver does not yet implement: "
            + ", ".join(unsupported)
        )

    if not isinstance(plant.get("machines", {}), Mapping) or not plant.get(
        "machines"
    ):
        raise ValueError("plant.machines must be a non-empty mapping")

    # tau_sep, the minimum separation between two lots of the same special final
    # compound, has no constraint in this model. Every other engine enforces it
    # through precedence lag (see time_bounds.precedence_lag); the joint-Q
    # formulation would need a chain constraint between consecutive slots of one
    # compound, which is not built.
    #
    # The rule only binds once a compound needs more than one lot, so that is the
    # only case worth refusing. Honouring the 8-batch cap while silently packing
    # two lots back to back would return a schedule that breaks a plant rule.
    splitting = _special_finals_needing_multiple_lots(plant, scenario)
    if splitting:
        rules = resolved_plant_rules(plant, scenario)
        detail = ", ".join(
            f"{compound} needs {lots} lots at a cap of {cap}"
            for compound, lots, cap in splitting
        )
        raise ValueError(
            "exact_v6 does not yet implement the special-final minimum separation "
            f"(rules.special_final_min_separation_sec="
            f"{rules.special_final_separation_sec}s). The batch cap is enforced, "
            "but the separation between consecutive lots of the same compound is "
            f"not. Refusing rather than returning a schedule that breaks the rule: "
            f"{detail}. Use another engine, or clear demand on those compounds."
        )

    _stage_one_must_cover_demand(plant, scenario)


def _special_finals_needing_multiple_lots(
    plant: Mapping[str, Any], scenario: Mapping[str, Any]
) -> List[Tuple[str, int, int]]:
    """Special finals whose demand would split into more than one lot."""
    rules = resolved_plant_rules(plant, scenario)
    routes = plant.get("routes", {})
    demand = scenario.get("demand_by_product", {}) or {}
    opening = scenario.get("usable_inventory", {}) or {}

    needed: Dict[str, int] = {}
    for product, raw in demand.items():
        try:
            quantity = float(raw)
        except (TypeError, ValueError):
            continue
        if quantity <= 0:
            continue
        route = routes.get(product) or []
        if not route:
            continue
        final = str(route[-1])
        if final not in rules.special_final_compounds:
            continue
        try:
            already = float(opening.get(final, 0) or 0)
        except (TypeError, ValueError):
            already = 0.0
        needed[final] = needed.get(final, 0) + max(0.0, quantity - already)

    out: List[Tuple[str, int, int]] = []
    for compound, remaining in needed.items():
        cap = rules.caps.cap(compound, "Final", "B")
        lots = int(math.ceil(remaining - 1e-9))
        if lots > max(1, cap):
            out.append((compound, lots, cap))
    return sorted(out)


def _stage_one_must_cover_demand(plant: Mapping[str, Any], scenario: Mapping[str, Any]) -> None:
    """Refuse an instance whose stage 1 would declare optimality while ignoring demand.

    exact v6 reports a correct ``eod_shortage_by_product`` but does not link that
    quantity to the stage-1 objective, so it stops at a fixed small production and
    still reports ``lexicographic_exact_optimal: True``. On a demand of 24 it
    produced 5 batches; on 96 it produced the same 5. Until the linkage exists the
    honest behaviour is to refuse rather than return an "optimal" schedule that
    ignores the demand entirely.
    """
    demand = scenario.get("demand_by_product", {}) or {}
    opening = scenario.get("usable_inventory", {}) or {}
    routes = plant.get("routes", {})
    for product, raw in demand.items():
        try:
            quantity = float(raw)
        except (TypeError, ValueError):
            continue
        if quantity <= 0:
            continue
        route = routes.get(product) or []
        if not route:
            continue
        final = str(route[-1])
        try:
            already = float(opening.get(final, 0) or 0)
        except (TypeError, ValueError):
            already = 0.0
        if quantity - already > _STAGE_ONE_COVERAGE_LIMIT:
            product_name = str(product)
            raise ValueError(
                "exact_v6 does not yet link demand satisfaction to its stage-1 "
                "objective, so it can report lexicographic_exact_optimal=True "
                "while producing a small fraction of the required batches. "
                f"{product_name} asks for {quantity - already:.0f} batches of "
                f"{final}, above the {int(_STAGE_ONE_COVERAGE_LIMIT)} batch limit "
                "this engine is currently verified for. Use engine=exact_v6 with "
                "smaller demand, or another engine."
            )


def _rule_lot_max(
    compound: str, compound_type: str, plant: Mapping[str, Any]
) -> int:
    rules = plant.get("rules", {})
    explicit = rules.get("max_batches_per_priority", {}) or {}
    if compound in explicit:
        return _positive_int(
            explicit[compound], f"max_batches_per_priority[{compound!r}]"
        )
    if compound_type == "Final":
        return _positive_int(
            rules.get("final_default_max_batches_per_priority", 60),
            "final_default_max_batches_per_priority",
        )
    if compound_type == "Line Rework":
        return _positive_int(
            rules.get("line_rework_max_batches_per_priority", 30),
            "line_rework_max_batches_per_priority",
        )
    return _positive_int(
        rules.get("default_max_batches_per_priority", 999999),
        "default_max_batches_per_priority",
    )


def _processing_parameters(
    compound: str,
    machine: str,
    plant: Mapping[str, Any],
) -> Tuple[float, float, float]:
    compounds = plant.get("compounds", {})
    spec = compounds[compound]
    rules = plant.get("rules", {})
    raw_mix = (spec.get("mix_sec", {}) or {}).get(machine)
    if raw_mix is None:
        raw_mix = (
            (rules.get("duration_fallback_sec", {}) or {})
            .get(compound, {})
            .get(machine)
        )
    if raw_mix is None:
        raise ValueError(f"No processing time for {compound} on {machine}")
    processing = _nonnegative_float(
        raw_mix, f"mix_sec[{compound}][{machine}]"
    )
    if processing <= 0:
        raise ValueError(f"mix_sec[{compound}][{machine}] must be > 0")
    gap = _nonnegative_float(
        spec.get(
            "inter_batch_gap_sec",
            rules.get("default_inter_batch_gap_sec", 0),
        ),
        f"inter_batch_gap_sec[{compound}]",
    )
    fixed = 0.0
    if machine == "B" and compound in {"CCQRW", "CKUW"}:
        fixed += float(
            plant["compounds"]["FCQRW"]["mix_sec"].get("B", 240)
        )
    if machine == "C" and compound in {"AHSUW", "AHTUW"}:
        fixed += float(rules.get("c_zflap_clean_sec", 180))
    return processing, gap, fixed


def _machine_lot_bounds(
    compound: str,
    machine: str,
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> Tuple[int, int]:
    spec = plant["compounds"][compound]
    processing, gap, fixed = _processing_parameters(compound, machine, plant)
    windows = list((scenario.get("shifts", {}) or {}).get(machine, []))
    fit_caps = []
    for window in windows:
        width = max(
            0.0,
            float(window["end_sec"])
            - float(window["start_sec"])
            - fixed,
        )
        if width <= 0:
            continue
        if gap > 0:
            cap = int(
                math.floor((width + gap + 1e-9) / (processing + gap))
            )
        else:
            cap = int(math.floor(width / processing + 1e-9))
        if cap > 0:
            fit_caps.append(cap)
    if not fit_caps:
        raise ValueError(
            f"{compound} has no positive lot that fits a {machine} capacity window"
        )
    hard_max = min(
        _rule_lot_max(compound, str(spec.get("type", "")), plant),
        max(fit_caps),
    )
    minimum, maximum, _ = lot_size_bounds(
        compound, dict(plant), dict(scenario), hard_max
    )
    return int(minimum), int(maximum)


def _gross_upper_by_operation(
    operations: Mapping[str, Any],
    production_target: Mapping[str, float],
) -> Dict[str, int]:
    own: Dict[str, int] = {}
    pool_total: Dict[str, int] = {}
    for op_id, operation in operations.items():
        product_target = float(production_target.get(operation.product, 0.0))
        quantity = int(
            math.ceil(
                product_target
                * float(operation.batches_per_final_equivalent)
                - 1e-9
            )
        )
        own[op_id] = max(0, quantity)
        pool_total[operation.compound] = (
            pool_total.get(operation.compound, 0) + max(0, quantity)
        )
    out: Dict[str, int] = {}
    for op_id, operation in operations.items():
        if operation.stage_index == operation.stage_count - 1:
            out[op_id] = max(1, own[op_id])
        else:
            out[op_id] = max(1, pool_total.get(operation.compound, own[op_id]))
    return out


def _build_model_inputs(
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
    operations: Mapping[str, Any],
    production_target: Mapping[str, float],
    minimum_slots_by_operation: Mapping[str, int] | None = None,
) -> Dict[str, Any]:
    machines = [str(machine) for machine in plant["machines"]]
    gross_upper = _gross_upper_by_operation(operations, production_target)
    minimum_slots_raw = minimum_slots_by_operation or {}
    if not isinstance(minimum_slots_raw, Mapping):
        raise ValueError("minimum_slots_by_operation must be a mapping")

    eligible: Dict[str, list[str]] = {}
    lot_bounds: Dict[Tuple[str, str], Tuple[int, int]] = {}
    processing: Dict[Tuple[str, str], float] = {}
    gap: Dict[Tuple[str, str], float] = {}
    fixed: Dict[Tuple[str, str], float] = {}
    slots: Dict[str, int] = {}
    quantity_ub_by_slot: Dict[Tuple[str, int], float] = {}

    for op_id, operation in operations.items():
        candidates = [
            str(machine)
            for machine in eligible_machines(
                operation.compound, dict(plant), dict(scenario)
            )
            if str(machine) in machines
            and (scenario.get("shifts", {}) or {}).get(str(machine))
        ]
        if not candidates:
            raise ValueError(
                f"operation {op_id!r}/{operation.compound} has no eligible machine"
            )
        eligible[op_id] = candidates
        machine_maxima = []
        for machine in candidates:
            minimum, maximum = _machine_lot_bounds(
                operation.compound, machine, plant, scenario
            )
            lot_bounds[op_id, machine] = (minimum, maximum)
            p, g, f = _processing_parameters(
                operation.compound, machine, plant
            )
            processing[op_id, machine] = p
            gap[op_id, machine] = g
            fixed[op_id, machine] = f
            machine_maxima.append(maximum)

        conservative_slot_capacity = max(1, min(machine_maxima))
        slot_count = max(
            1,
            int(
                math.ceil(
                    gross_upper[op_id] / conservative_slot_capacity
                )
            ),
        )
        raw_floor = minimum_slots_raw.get(op_id, 0)
        if isinstance(raw_floor, bool):
            raise ValueError(
                f"minimum_slots_by_operation[{op_id!r}] must be a non-negative integer"
            )
        try:
            parsed_floor = float(raw_floor)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"minimum_slots_by_operation[{op_id!r}] must be numeric"
            ) from exc
        if (
            not math.isfinite(parsed_floor)
            or parsed_floor < 0
            or abs(parsed_floor - round(parsed_floor)) > 1e-9
        ):
            raise ValueError(
                f"minimum_slots_by_operation[{op_id!r}] must be a non-negative integer"
            )
        slot_count = max(slot_count, int(round(parsed_floor)))

        configured_cap = int(scenario.get("v6_max_slots_per_operation", 80))
        if slot_count > configured_cap:
            raise ValueError(
                f"operation {op_id!r} requires {slot_count} priority slots, above "
                f"v6_max_slots_per_operation={configured_cap}"
            )
        slots[op_id] = slot_count
        slot_ub = float(max(machine_maxima))
        for slot in range(slot_count):
            quantity_ub_by_slot[op_id, slot] = slot_ub

    release_by_compound = scenario.get("release_by_compound_sec", {}) or {}
    release = {
        op_id: _nonnegative_float(
            release_by_compound.get(operation.compound, 0),
            f"release_by_compound_sec[{operation.compound!r}]",
        )
        for op_id, operation in operations.items()
    }
    return {
        "machines": machines,
        "eligible": eligible,
        "lot_bounds": lot_bounds,
        "processing": processing,
        "gap": gap,
        "fixed": fixed,
        "slots": slots,
        "quantity_ub_by_slot": quantity_ub_by_slot,
        "release": release,
        "gross_upper": gross_upper,
    }


def _final_operations(operations: Mapping[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for operation in operations.values():
        if operation.stage_index != operation.stage_count - 1:
            continue
        if operation.product in out:
            raise ValueError(
                f"product {operation.product!r} has multiple Final operations"
            )
        out[operation.product] = operation
    return out


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    """Solve the reviewed joint-Q target as a checkpoint-exact staged MILP."""
    started = time.time()
    _validate_supported_scope(plant, scenario)
    contract_policy = resolve_v6_contract_policy(scenario)
    horizons = resolve_horizon_policy(scenario)
    service_demand, production_target = _service_and_production_targets(scenario)
    due_by_product = _due_by_product(
        scenario,
        production_target,
        float(horizons.service_horizon_sec),
    )
    operations, arcs = build_route_graph(plant)

    unknown_products = sorted(set(production_target) - set(plant.get("routes", {})))
    if unknown_products:
        raise ValueError(
            "unknown modeled product route(s): " + ", ".join(unknown_products)
        )
    if not service_demand:
        return SolveResult(
            "NO_JOBS",
            True,
            0.0,
            0.0,
            0.0,
            "No positive customer service demand",
            [],
            [],
            {
                "engine": "highs_checkpoint_joint_q_v6",
                "engine_revision": "v6",
                "objective_mode": str(
                    scenario.get("objective_mode", "hierarchical_v4")
                ),
                "lexicographic_stages": [],
                "checkpoint_exact": True,
                "continuous_recovery_exact": False,
                "contract_policy": contract_policy,
            },
        )

    operations = {
        op_id: operation
        for op_id, operation in operations.items()
        if operation.product in production_target
    }
    arcs = tuple(
        arc
        for arc in arcs
        if arc.upstream in operations and arc.downstream in operations
    )
    final_by_product = _final_operations(operations)
    missing_final = sorted(set(service_demand) - set(final_by_product))
    if missing_final:
        raise ValueError(
            "service product has no modeled Final operation: "
            + ", ".join(missing_final)
        )

    slot_floor = minimum_v6_slots_by_operation(scenario)
    unknown_slot_operations = sorted(set(slot_floor) - set(operations))
    if unknown_slot_operations:
        raise ValueError(
            "baseline/fixed state references operation(s) outside the modeled "
            "exact_v6 production target: " + ", ".join(unknown_slot_operations)
        )

    inputs = _build_model_inputs(
        plant,
        scenario,
        operations,
        production_target,
        minimum_slots_by_operation=slot_floor,
    )
    builder = Builder()

    joint = add_joint_quantity_model(
        builder=builder,
        operations=operations,
        machines=inputs["machines"],
        slots_by_operation=inputs["slots"],
        eligible_machines_by_operation=inputs["eligible"],
        lot_bounds=inputs["lot_bounds"],
        processing_sec_per_batch=inputs["processing"],
        inter_batch_gap_sec=inputs["gap"],
        fixed_inside_priority_sec=inputs["fixed"],
        availability_windows_by_machine=scenario.get("shifts", {}),
        release_sec_by_operation=inputs["release"],
        horizon_sec=horizons.planning_horizon_sec,
    )
    fixed_slots = add_joint_fixed_slot_model(
        builder=builder,
        joint=joint,
        fixed_jobs=scenario.get("fixed_jobs", {}),
    )
    stability = add_joint_baseline_stability_model(
        builder=builder,
        joint=joint,
        scenario=scenario,
        horizon_sec=horizons.planning_horizon_sec,
    )
    extension = add_shift_extension_model(
        builder=builder,
        joint=joint,
        scenario=scenario,
        machines=inputs["machines"],
    )

    operation_total_var: Dict[str, int] = {}
    operation_total_ub: Dict[str, float] = {}
    for op_id, slot_ids in joint.slot_ids_by_operation.items():
        slot_upper = sum(
            inputs["quantity_ub_by_slot"][op_id, slot]
            for slot in slot_ids
        )
        upper = min(float(inputs["gross_upper"][op_id]), float(slot_upper))
        total = builder.var(f"QOP[{op_id}]", 0.0, upper, integer=True)
        expression = {total: 1.0}
        for slot in slot_ids:
            expression[joint.q_total_var[op_id, slot]] = -1.0
        builder.eq(expression, 0.0)
        operation_total_var[op_id] = total
        operation_total_ub[op_id] = upper

    sequence = add_machine_sequence_model(
        builder=builder,
        joint=joint,
        operations=operations,
        machines=inputs["machines"],
        plant=plant,
        horizon_sec=horizons.planning_horizon_sec,
        earliest_start_by_operation=inputs["release"],
    )

    usable_inventory = _positive_mapping(
        scenario.get("usable_inventory", {}), "usable_inventory"
    )
    final_compounds = {
        operation.compound for operation in final_by_product.values()
    }
    upstream_compounds = {operations[arc.upstream].compound for arc in arcs}
    final_inventory = add_final_inventory_allocation_model(
        builder=builder,
        operations=operations,
        products=service_demand,
        initial_inventory_by_compound=usable_inventory,
    )

    for product, target in production_target.items():
        operation = final_by_product[product]
        gamma = float(operation.batches_per_final_equivalent)
        expression: Dict[int, float] = {
            operation_total_var[operation.id]: 1.0 / gamma
        }
        for variable, coefficient in final_inventory.allocation_equiv_expr_by_product.get(
            product, {}
        ).items():
            expression[variable] = expression.get(variable, 0.0) + float(
                coefficient
            )
        builder.le(expression, float(target))

    operation_compounds = {operation.compound for operation in operations.values()}
    shared_initial_final_material = (
        final_compounds & upstream_compounds & set(usable_inventory)
    )
    material = add_material_flow_model(
        builder=builder,
        operations=operations,
        arcs=arcs,
        production_var=operation_total_var,
        production_ub=operation_total_ub,
        initial_inventory_by_compound={
            compound: quantity
            for compound, quantity in usable_inventory.items()
            if compound in operation_compounds
            and compound not in final_compounds
        },
        initial_inventory_var_by_compound={
            compound: final_inventory.unallocated_physical_var[compound]
            for compound in shared_initial_final_material
        },
        initial_inventory_ub_by_compound={
            compound: usable_inventory[compound]
            for compound in shared_initial_final_material
        },
    )

    produced_lots: Dict[str, ProducedMaterialLot] = {}
    downstream_lots: Dict[str, DownstreamMaterialLot] = {}
    requirements: list[MaterialRequirement] = []
    incoming_by_downstream: Dict[str, list[Any]] = {}
    for arc in arcs:
        incoming_by_downstream.setdefault(arc.downstream, []).append(arc)

    for op_id, operation in operations.items():
        age = _nonnegative_float(
            plant["compounds"][operation.compound].get("age_after_sec", 0),
            f"age_after_sec[{operation.compound!r}]",
        )
        for slot in joint.slot_ids_by_operation[op_id]:
            lot_id = f"{op_id}::K{slot}"
            produced_lots[lot_id] = ProducedMaterialLot(
                id=lot_id,
                compound=operation.compound,
                quantity_var=joint.q_total_var[op_id, slot],
                quantity_ub=inputs["quantity_ub_by_slot"][op_id, slot],
                end_var=joint.end_var[op_id, slot],
                latest_end_sec=float(horizons.planning_horizon_sec),
                age_after_sec=age,
            )
            if incoming_by_downstream.get(op_id):
                downstream_lots[lot_id] = DownstreamMaterialLot(
                    id=lot_id,
                    quantity_var=joint.q_total_var[op_id, slot],
                    quantity_ub=inputs["quantity_ub_by_slot"][op_id, slot],
                    start_var=joint.start_var[op_id, slot],
                    earliest_start_sec=float(
                        inputs["release"].get(op_id, 0.0)
                    ),
                )
                for arc in incoming_by_downstream[op_id]:
                    upstream = operations[arc.upstream]
                    requirements.append(
                        MaterialRequirement(
                            sink_lot_id=lot_id,
                            upstream_compound=upstream.compound,
                            upstream_batches_per_downstream_batch=float(
                                arc.upstream_batches_per_downstream_batch
                            ),
                        )
                    )

    inventory_lots = {
        f"INV::{compound}": InventoryMaterialLot(
            id=f"INV::{compound}",
            compound=compound,
            quantity=(
                quantity
                if compound not in shared_initial_final_material
                else None
            ),
            ready_sec=0.0,
            quantity_var=(
                final_inventory.unallocated_physical_var[compound]
                if compound in shared_initial_final_material
                else None
            ),
            quantity_ub=(
                quantity if compound in shared_initial_final_material else None
            ),
        )
        for compound, quantity in usable_inventory.items()
        if quantity > 0
        and compound in operation_compounds
        and (
            compound not in final_compounds
            or compound in upstream_compounds
        )
    }
    provenance = add_material_provenance_model(
        builder=builder,
        produced_lots=produced_lots,
        inventory_lots=inventory_lots,
        downstream_lots=downstream_lots,
        requirements=requirements,
    )

    final_service_split = add_final_service_split_model(
        builder=builder,
        joint=joint,
        operations=operations,
        material_consumed_compounds=upstream_compounds,
        quantity_ub_by_slot=inputs["quantity_ub_by_slot"],
    )
    bind_final_service_to_material_outflow(
        builder=builder,
        split=final_service_split,
        joint=joint,
        provenance=provenance,
        produced_lot_id_by_slot={
            (op_id, int(slot)): f"{op_id}::K{slot}"
            for op_id, slot in joint.q_total_var
        },
    )

    age_by_operation = {
        op_id: float(
            plant["compounds"][operation.compound].get("age_after_sec", 0)
            or 0
        )
        for op_id, operation in operations.items()
    }

    checkpoint = add_joint_checkpoint_service_model(
        builder=builder,
        joint=joint,
        operations=operations,
        demand_by_product=service_demand,
        initial_final_inventory_equiv_by_product={},
        initial_final_inventory_equiv_expr_by_product=(
            final_inventory.allocation_equiv_expr_by_product
        ),
        quantity_ub_by_slot=inputs["quantity_ub_by_slot"],
        age_after_sec_by_operation=age_by_operation,
        service_horizon_sec=horizons.service_horizon_sec,
        planning_horizon_sec=horizons.planning_horizon_sec,
        recovery_checkpoints_sec=horizons.recovery_checkpoints_sec,
        service_quantity_var_by_slot=final_service_split.service_quantity_var,
    )

    surplus = add_joint_surplus_utility_model(
        builder=builder,
        joint=joint,
        checkpoint=checkpoint,
        operations=operations,
        service_demand_by_product=service_demand,
        initial_final_inventory_equiv_by_product={},
        initial_final_inventory_equiv_expr_by_product=(
            final_inventory.allocation_equiv_expr_by_product
        ),
        initial_final_inventory_equiv_ub_by_product=(
            final_inventory.allocation_equiv_ub_by_product
        ),
        quantity_ub_by_slot=inputs["quantity_ub_by_slot"],
        production_utility_policy=scenario.get(
            "production_utility_policy", {}
        ),
    )

    policy = add_joint_policy_objective_model(
        builder=builder,
        joint=joint,
        operations=operations,
        plant=plant,
        due_sec_by_product=due_by_product,
        age_after_sec_by_operation=age_by_operation,
        planning_horizon_sec=horizons.planning_horizon_sec,
    )

    makespan = builder.var(
        "V6_CMAX", 0.0, float(horizons.planning_horizon_sec)
    )
    for end_var in joint.end_var.values():
        builder.ge({makespan: 1.0, end_var: -1.0}, 0.0)

    stages = list(
        exact_v6_stages(
            checkpoint=checkpoint,
            policy=policy,
            sequence=sequence,
            makespan_var=makespan,
            negative_production_utility_expr=surplus.negative_utility_expr,
            extension_cost_expr=extension.cost_expr,
            machine_change_expr=stability.machine_change_expr,
            start_deviation_expr=stability.start_deviation_expr,
        )
    )

    total_limit = max(
        0.01, float(scenario.get("solver_time_limit_sec", 120.0))
    )
    requested_gap = float(scenario.get("lexicographic_mip_rel_gap", 0.0))
    proof_gap = float(scenario.get("lexicographic_proof_gap", 1e-9))
    fix_tolerance = max(
        0.0,
        float(scenario.get("lexicographic_fix_tolerance", 1e-7)),
    )
    if requested_gap > 1e-15 and not bool(
        scenario.get("allow_approximate_lexicographic_proof", False)
    ):
        raise ValueError(
            "nonzero lexicographic_mip_rel_gap requires "
            "allow_approximate_lexicographic_proof=true"
        )

    stage_log = []
    last_result = None
    all_proven = True
    for stage_index, (name, expression) in enumerate(stages, start=1):
        if not expression or all(
            abs(float(value)) <= 1e-15 for value in expression.values()
        ):
            stage_log.append(
                {
                    "stage": stage_index,
                    "name": name,
                    "status": "TRIVIAL_ZERO",
                    "objective_value": 0.0,
                    "mip_gap": 0.0,
                    "proven_optimal": True,
                    "solve_seconds": 0.0,
                    "fix_tolerance_abs": 0.0,
                }
            )
            continue

        remaining = total_limit - (time.time() - started)
        if remaining <= 1e-6:
            all_proven = False
            stage_log.append(
                {
                    "stage": stage_index,
                    "name": name,
                    "status": "NOT_STARTED_TIME_BUDGET",
                    "proven_optimal": False,
                }
            )
            break

        _, integrality, bounds, constraints = builder.build()
        stage_started = time.time()
        result = milp(
            c=_objective_vector(len(builder.names), expression),
            integrality=integrality,
            bounds=bounds,
            constraints=constraints,
            options={
                "time_limit": max(0.01, remaining),
                "mip_rel_gap": max(0.0, requested_gap),
                "presolve": True,
                "disp": bool(scenario.get("solver_log", False)),
            },
        )
        elapsed = time.time() - stage_started
        gap_value = _gap_of(result)
        status = _status_name(int(result.status))
        if result.x is None:
            return SolveResult(
                f"V6_{status}",
                False,
                None,
                gap_value,
                time.time() - started,
                str(result.message),
                [],
                [],
                {
                    "engine": "highs_checkpoint_joint_q_v6",
                    "engine_revision": "v6",
                    "objective_mode": str(scenario.get("objective_mode")),
                    "lexicographic_stages": stage_log
                    + [
                        {
                            "stage": stage_index,
                            "name": name,
                            "status": status,
                            "proven_optimal": False,
                        }
                    ],
                    "checkpoint_exact": True,
                    "continuous_recovery_exact": False,
                    "contract_policy": contract_policy,
                },
            )

        value = _expr_value(expression, result.x)
        proven = int(result.status) == 0 and (
            gap_value is None or gap_value <= proof_gap + 1e-15
        )
        stage_log.append(
            {
                "stage": stage_index,
                "name": name,
                "status": status,
                "objective_value": value,
                "reported_fun": (
                    float(result.fun) if result.fun is not None else None
                ),
                "mip_gap": gap_value,
                "proven_optimal": proven,
                "solve_seconds": round(elapsed, 6),
                "fix_tolerance_abs": fix_tolerance if proven else None,
            }
        )
        last_result = result
        if not proven:
            all_proven = False
            break
        builder.add(
            dict(expression), value - fix_tolerance, value + fix_tolerance
        )

    if last_result is None:
        _, integrality, bounds, constraints = builder.build()
        last_result = milp(
            c=np.zeros(len(builder.names), dtype=float),
            integrality=integrality,
            bounds=bounds,
            constraints=constraints,
            options={
                "time_limit": max(0.01, total_limit),
                "mip_rel_gap": 0.0,
                "presolve": True,
            },
        )
        if last_result.x is None:
            return SolveResult(
                "V6_INFEASIBLE",
                False,
                None,
                _gap_of(last_result),
                time.time() - started,
                str(last_result.message),
                [],
                [],
                {
                    "engine": "highs_checkpoint_joint_q_v6",
                    "engine_revision": "v6",
                    "contract_policy": contract_policy,
                },
            )

    solution = last_result.x
    schedule = []
    for op_id, operation in operations.items():
        age = float(
            plant["compounds"][operation.compound].get("age_after_sec", 0)
            or 0
        )
        for slot in joint.slot_ids_by_operation[op_id]:
            if solution[joint.y_var[op_id, slot]] <= 0.5:
                continue
            machine = next(
                (
                    candidate
                    for candidate in inputs["eligible"][op_id]
                    if (op_id, slot, candidate) in joint.x_var
                    and solution[joint.x_var[op_id, slot, candidate]] > 0.5
                ),
                None,
            )
            shift_index = None
            if machine is not None:
                shift_index = next(
                    (
                        index
                        for (
                            candidate_op,
                            candidate_slot,
                            candidate_machine,
                            index,
                        ), variable in joint.window_var.items()
                        if candidate_op == op_id
                        and candidate_slot == slot
                        and candidate_machine == machine
                        and solution[variable] > 0.5
                    ),
                    None,
                )
            start_value = float(solution[joint.start_var[op_id, slot]])
            end_value = float(solution[joint.end_var[op_id, slot]])
            quantity = int(
                round(float(solution[joint.q_total_var[op_id, slot]]))
            )
            due = (
                due_by_product.get(operation.product)
                if operation.stage_index == operation.stage_count - 1
                else None
            )
            ready = end_value + age
            tardiness = (
                float(solution[policy.tardiness_var[op_id, slot]])
                if (op_id, slot) in policy.tardiness_var
                else 0.0
            )
            schedule.append(
                {
                    "job_id": f"V6__{op_id}__K{slot + 1}",
                    "product": operation.product,
                    "stage": operation.stage_index + 1,
                    "compound": operation.compound,
                    "type": operation.stage_name,
                    "qty_batches": quantity,
                    "machine": machine,
                    "shift_index": shift_index,
                    "start_sec": round(start_value, 3),
                    "end_sec": round(end_value, 3),
                    "duration_sec": round(end_value - start_value, 3),
                    "ready_after_age_sec": round(ready, 3),
                    "due_sec": due,
                    "tardiness_sec": round(tardiness, 3),
                    "source": "route",
                    "fixed": (op_id, slot) in fixed_slots.fixed_by_slot,
                }
            )
    schedule.sort(
        key=lambda row: (
            row["machine"] or "Z",
            row["start_sec"],
            row["compound"],
        )
    )

    shortage_by_checkpoint: Dict[int, Dict[str, float]] = {}
    for h_index, checkpoint_sec in enumerate(checkpoint.checkpoints_sec):
        shortage_by_checkpoint[int(checkpoint_sec)] = {
            product: round(
                float(solution[checkpoint.shortage[product, h_index]]), 6
            )
            for product in service_demand
        }
    eod_shortage = shortage_by_checkpoint[int(checkpoint.checkpoints_sec[0])]
    unscheduled = [
        {
            "job_id": f"SERVICE_SHORTAGE::{product}",
            "product": product,
            "compound": final_by_product[product].compound,
            "qty": quantity,
            "reason": "service_horizon_shortage",
        }
        for product, quantity in eod_shortage.items()
        if quantity > 1e-7
    ]

    fully_proven = all_proven and len(stage_log) == len(stages)
    final_gap = _gap_of(last_result)
    model_size = {
        "variables": len(builder.names),
        "binary_or_integer_variables": int(
            np.count_nonzero(np.asarray(builder.integer, dtype=np.int8))
        ),
        "constraints": len(builder.clb),
        "nonzeros": len(builder.vals),
        "route_operations": len(operations),
        "route_arcs": len(arcs),
        "priority_slots": sum(
            len(v) for v in joint.slot_ids_by_operation.values()
        ),
        "machine_sequence_arcs": len(sequence.arc_var),
        "produced_material_links": len(provenance.produced_flow_var),
        "inventory_material_links": len(provenance.inventory_flow_var),
        "final_inventory_allocations": len(
            final_inventory.allocation_physical_var
        ),
        "shift_extension_tier_variables": len(extension.tier_var),
        "fixed_priority_slots": len(fixed_slots.fixed_by_slot),
        "baseline_priority_slots": len(stability.baseline_by_slot),
        "baseline_start_deviation_variables": len(
            stability.start_deviation_var
        ),
    }
    material_ending_nonfinal = {
        compound: round(float(solution[var]), 6)
        for compound, var in material.ending_inventory_var.items()
        if compound not in final_compounds
    }
    final_inventory_allocation_physical = {
        product: round(float(solution[var]), 6)
        for product, var in final_inventory.allocation_physical_var.items()
    }
    final_inventory_allocation_equiv = {
        product: round(_expr_value(expression, solution), 6)
        for product, expression in (
            final_inventory.allocation_equiv_expr_by_product.items()
        )
    }
    planning_surplus = {
        product: round(float(solution[var]), 6)
        for product, var in surplus.surplus_var.items()
    }
    surplus_to_target = sum(
        float(solution[var]) for var in surplus.first_band_var.values()
    )
    surplus_beyond_target = sum(
        float(solution[var]) for var in surplus.beyond_band_var.values()
    )
    production_utility = (
        surplus.alpha * surplus_to_target
        + surplus.beta * surplus_beyond_target
    )
    total_tardiness = _expr_value(policy.tardiness_expr, solution)
    extension_cost = _expr_value(extension.cost_expr, solution)
    baseline_machine_changes = _expr_value(
        stability.machine_change_expr, solution
    )
    baseline_start_deviation = _expr_value(
        stability.start_deviation_expr, solution
    )
    used_nominal_shifts = set()
    for (op_id, slot, machine, effective_index), z in joint.window_var.items():
        if solution[z] <= 0.5 or not extension.enabled:
            continue
        nominal = extension.nominal_by_effective_window[
            (str(machine), int(effective_index))
        ]
        used_nominal_shifts.add((str(machine), int(nominal)))
    selected_extension_tiers = []
    if extension.enabled:
        for key, variable in extension.tier_var.items():
            if solution[variable] <= 0.5:
                continue
            machine, nominal_index, _ = key
            if (machine, nominal_index) not in used_nominal_shifts:
                continue
            selected_extension_tiers.append(dict(extension.tier_metadata[key]))
        selected_extension_tiers.sort(
            key=lambda row: (row["machine"], row["nominal_shift_index"])
        )
    emergency_batches = _expr_value(policy.emergency_expr, solution)
    contamination_batches = _expr_value(policy.contamination_expr, solution)
    weighing_relief = _expr_value(sequence.weighing_relief_expr, solution)
    heavy_adjacencies = _expr_value(
        sequence.heavy_adjacency_expr, solution
    )
    sequence_setup = _expr_value(sequence.setup_expr, solution)

    status = (
        "OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6"
        if fully_proven
        else "CHECKPOINT_LEXICOGRAPHIC_V6_LIMIT_REACHED"
    )
    message = (
        "HiGHS joint-Q checkpoint MILP v6; exact for implemented checkpoint "
        "formulation/policy stages; "
        f"{sum(1 for row in stage_log if row.get('proven_optimal'))}/"
        f"{len(stages)} stages proved optimal; continuous event-time recovery "
        "exactness is not claimed"
    )
    return SolveResult(
        status,
        True,
        float(last_result.fun) if last_result.fun is not None else None,
        final_gap,
        time.time() - started,
        message,
        schedule,
        unscheduled,
        {
            "engine": "highs_checkpoint_joint_q_v6",
            "engine_revision": "v6",
            "objective_mode": str(scenario.get("objective_mode")),
            "checkpoint_exact": True,
            "continuous_recovery_exact": False,
            "contract_policy": contract_policy,
            "full_v4_hierarchy_exact": False,
            "lexicographic_optimal": fully_proven,
            "lexicographic_stages": stage_log,
            "service_horizon_sec": horizons.service_horizon_sec,
            "planning_horizon_sec": horizons.planning_horizon_sec,
            "due_by_product_sec": due_by_product,
            "service_demand_by_product": service_demand,
            "production_target_by_product": production_target,
            "service_shortage_by_checkpoint": shortage_by_checkpoint,
            "eod_shortage_by_product": eod_shortage,
            "planning_horizon_surplus_by_product": planning_surplus,
            "surplus_to_target_batches": round(surplus_to_target, 6),
            "surplus_beyond_target_batches": round(
                surplus_beyond_target, 6
            ),
            "production_utility": round(production_utility, 6),
            "allocated_final_inventory_physical_by_product": (
                final_inventory_allocation_physical
            ),
            "allocated_final_inventory_equiv_by_product": (
                final_inventory_allocation_equiv
            ),
            "unallocated_final_inventory_physical_by_compound": {
                compound: round(float(solution[var]), 6)
                for compound, var in (
                    final_inventory.unallocated_physical_var.items()
                )
            },
            "ending_nonfinal_inventory_by_compound": material_ending_nonfinal,
            "total_tardiness_sec": round(total_tardiness, 6),
            "extension_cost": round(extension_cost, 6),
            "shift_extension": {
                "enabled": extension.enabled,
                "selected_used_tiers": selected_extension_tiers,
            },
            "baseline_machine_changes": round(
                baseline_machine_changes, 6
            ),
            "baseline_start_deviation_sec": round(
                baseline_start_deviation, 6
            ),
            "fixed_priority_slots": len(fixed_slots.fixed_by_slot),
            "emergency_batches": round(emergency_batches, 6),
            "c_contamination_batches": round(contamination_batches, 6),
            "weighing_relief_violations": round(weighing_relief, 6),
            "heavy_adjacencies": round(heavy_adjacencies, 6),
            "sequence_setup_sec": round(sequence_setup, 6),
            "makespan_sec": round(
                max(
                    (float(row["end_sec"]) for row in schedule),
                    default=0.0,
                ),
                3,
            ),
            "model_size": model_size,
            "implementation_boundary": {
                "exact": [
                    "joint_Q_quantity_assignment_timing",
                    "availability_windows_with_machine_downtime",
                    "endogenous_shift_extension_tier_choice_and_cost",
                    "machine_nonoverlap_pairwise_setup",
                    "pooled_material_conservation",
                    "lot_material_provenance_and_aging",
                    "endogenous_shared_final_inventory_allocation",
                    "service_shortage_at_checkpoints",
                    "checkpoint_recovery_right_endpoint_objective",
                    "planning_horizon_surplus_utility",
                    "product_specific_final_priority_tardiness_due_dates",
                    "emergency_machine_eligibility_and_quantity_penalties",
                    "c_contamination_quantity_penalty",
                    "weighing_relief_state_objective",
                    "heavy_adjacency_objective",
                    "explicit_v6_and_legacy_route_slot_baseline_stability",
                    "explicit_v6_and_legacy_route_slot_fixed_replanning",
                    "replanning_referenced_slot_universe_floor",
                    "sequence_setup_objective",
                    "makespan_objective",
                ],
                "not_claimed_exact": [
                    "continuous_event_time_recovery_area",
                    "direct_and_line_rework_customer_service",
                    "full_running_WIP_resource_state",
                    "partial_within_priority_consumption",
                ],
            },
        },
    )
