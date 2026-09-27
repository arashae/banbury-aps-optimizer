from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any, Iterable, Mapping, Sequence


@dataclass(frozen=True)
class HorizonPolicy:
    service_horizon_sec: int
    planning_horizon_sec: int
    recovery_checkpoints_sec: tuple[int, ...]


@dataclass(frozen=True)
class RouteOperation:
    id: str
    product: str
    stage_index: int
    stage_count: int
    stage_name: str
    compound: str
    batches_per_final_equivalent: float


def is_final_operation(operation: RouteOperation) -> bool:
    """The compound's registered type, not its route position, identifies Final."""
    return str(operation.stage_name).strip().lower() == "final"


@dataclass(frozen=True)
class RouteArc:
    upstream: str
    downstream: str
    upstream_batches_per_downstream_batch: float


def _nonnegative_int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a non-negative integer")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not isfinite(parsed) or parsed < 0 or abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{field} must be a non-negative integer")
    return int(round(parsed))


def _positive_float(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be finite and > 0")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not isfinite(parsed) or parsed <= 0:
        raise ValueError(f"{field} must be finite and > 0")
    return parsed


def resolve_horizon_policy(scenario: Mapping[str, Any]) -> HorizonPolicy:
    """Resolve customer-service and planning horizons without changing legacy use."""
    legacy = _nonnegative_int(scenario.get("horizon_sec", 0), "horizon_sec")
    service = _nonnegative_int(
        scenario.get("service_horizon_sec", legacy), "service_horizon_sec"
    )
    planning = _nonnegative_int(
        scenario.get("planning_horizon_sec", legacy), "planning_horizon_sec"
    )
    if planning < service:
        raise ValueError("planning_horizon_sec must be >= service_horizon_sec")

    raw = scenario.get("recovery_checkpoints_sec", ())
    if raw is None:
        raw = ()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise ValueError("recovery_checkpoints_sec must be a sequence")
    checkpoints = tuple(
        sorted({_nonnegative_int(v, "recovery_checkpoints_sec[]") for v in raw})
    )
    for checkpoint in checkpoints:
        if checkpoint <= service:
            raise ValueError(
                "recovery checkpoints must be strictly after service_horizon_sec"
            )
        if checkpoint > planning:
            raise ValueError(
                "recovery checkpoints cannot exceed planning_horizon_sec"
            )
    return HorizonPolicy(service, planning, checkpoints)


def build_route_graph(
    plant: Mapping[str, Any],
) -> tuple[dict[str, RouteOperation], tuple[RouteArc, ...]]:
    """Build explicit route-operation identities and sparse predecessor arcs.

    ``route_stage_coefficients[p][c]`` is the current repository convention:
    physical batches of compound ``c`` per one final-equivalent product batch.
    Therefore an adjacent material coefficient is ``gamma_upstream/gamma_downstream``.

    Compound type identifies the physical stage. ``stage_index`` is only the
    position in this product's material route and is never used to infer type.
    The current coefficient schema is compound-keyed, not stage-indexed. A route
    that repeats the same compound would therefore be ambiguous if the two
    occurrences needed different coefficients, so vNext rejects repeats.
    """
    routes = plant.get("routes", {})
    compounds = plant.get("compounds", {})
    coeffs = plant.get("route_stage_coefficients", {})
    if not isinstance(routes, Mapping):
        raise ValueError("plant.routes must be a mapping")
    if not isinstance(compounds, Mapping):
        raise ValueError("plant.compounds must be a mapping")
    if not isinstance(coeffs, Mapping):
        raise ValueError("plant.route_stage_coefficients must be a mapping")

    operations: dict[str, RouteOperation] = {}
    arcs: list[RouteArc] = []
    for raw_product, raw_route in routes.items():
        product = str(raw_product)
        if not isinstance(raw_route, Sequence) or isinstance(raw_route, (str, bytes)):
            raise ValueError(f"route {product!r} must be a sequence")
        route = [str(c) for c in raw_route]
        if not route:
            raise ValueError(f"route {product!r} must not be empty")
        if len(set(route)) != len(route):
            raise ValueError(
                f"route {product!r} repeats a compound; the current "
                "route_stage_coefficients schema is compound-keyed and cannot "
                "represent stage-specific repeated-compound coefficients safely"
            )

        per_product = coeffs.get(product, {})
        if not isinstance(per_product, Mapping):
            raise ValueError(
                f"route_stage_coefficients[{product!r}] must be a mapping"
            )
        unknown_coefficients = {str(key) for key in per_product} - set(route)
        if unknown_coefficients:
            raise ValueError(
                f"route_stage_coefficients[{product!r}] references compound(s) "
                f"outside the route: {sorted(unknown_coefficients)}"
            )

        product_ops: list[RouteOperation] = []
        for idx, compound in enumerate(route):
            if compound not in compounds:
                raise ValueError(
                    f"route {product!r} references unknown compound {compound!r}"
                )
            gamma = _positive_float(
                per_product.get(compound, 1.0),
                f"route_stage_coefficients[{product!r}][{compound!r}]",
            )
            comp_spec = compounds[compound]
            if not isinstance(comp_spec, Mapping):
                raise ValueError(
                    f"plant.compounds[{compound!r}] must be a mapping"
                )
            stage_name = str(comp_spec.get("type", "")).strip()
            if not stage_name:
                raise ValueError(
                    f"plant.compounds[{compound!r}].type is required to identify "
                    "the compound stage; route position is not a stage type"
                )
            op_id = f"{product}::S{idx + 1}::{compound}"
            op = RouteOperation(
                id=op_id,
                product=product,
                stage_index=idx,
                stage_count=len(route),
                stage_name=stage_name,
                compound=compound,
                batches_per_final_equivalent=gamma,
            )
            operations[op_id] = op
            product_ops.append(op)

        for upstream, downstream in zip(product_ops, product_ops[1:]):
            coefficient = (
                upstream.batches_per_final_equivalent
                / downstream.batches_per_final_equivalent
            )
            if not isfinite(coefficient) or coefficient <= 0:
                raise ValueError(
                    f"invalid adjacent conversion on {upstream.id}->{downstream.id}"
                )
            arcs.append(
                RouteArc(
                    upstream=upstream.id,
                    downstream=downstream.id,
                    upstream_batches_per_downstream_batch=coefficient,
                )
            )
    return operations, tuple(arcs)


def _compound_type(compound: str, plant: Mapping[str, Any]) -> str:
    compounds = plant.get("compounds", {})
    if not isinstance(compounds, Mapping) or compound not in compounds:
        raise ValueError(f"unknown compound {compound!r}")
    spec = compounds[compound]
    if not isinstance(spec, Mapping):
        raise ValueError(f"plant.compounds[{compound!r}] must be a mapping")
    return str(spec.get("type", ""))


def _legacy_transition_fallback(
    previous_compound: str,
    next_compound: str,
    machine: str,
    plant: Mapping[str, Any],
) -> int:
    """Match ``core.transition_setup`` when no explicit pair value exists."""
    rules = plant.get("rules", {})
    if not isinstance(rules, Mapping):
        raise ValueError("plant.rules must be a mapping")
    fallback = rules.get("between_priority_sec", {})
    if not isinstance(fallback, Mapping):
        raise ValueError("rules.between_priority_sec must be a mapping")
    base = _nonnegative_int(
        fallback.get(machine, 0), f"between_priority_sec[{machine!r}]"
    )

    previous_type = _compound_type(previous_compound, plant).strip().lower()
    next_type = _compound_type(next_compound, plant).strip().lower()
    previous_is_final = previous_type == "final"
    previous_is_rework = "rework" in previous_type
    next_is_master = "master" in next_type

    extra = 0
    if machine == "B" and next_is_master and (previous_is_final or previous_is_rework):
        compounds = plant.get("compounds", {})
        zflap = compounds.get("ZFLAP") if isinstance(compounds, Mapping) else None
        if not isinstance(zflap, Mapping):
            raise ValueError(
                "legacy B Final/Rework -> Master setup requires compound 'ZFLAP'"
            )
        mix = zflap.get("mix_sec", {})
        if not isinstance(mix, Mapping):
            raise ValueError("plant.compounds['ZFLAP'].mix_sec must be a mapping")
        zflap_sec = _nonnegative_int(
            mix.get("B", 180), "plant.compounds['ZFLAP'].mix_sec['B']"
        )
        extra += 2 * zflap_sec
    return base + extra


def setup_seconds(
    previous_compound: str,
    next_compound: str,
    machine: str,
    plant: Mapping[str, Any],
) -> int:
    """Resolve pairwise setup, falling back to the implemented legacy transition.

    Preferred schema::

        rules:
          setup_sec_by_transition:
            A:
              CHRUX: {DHRUX: 420}

    An explicit pair is the complete setup for that transition. Missing pairs use
    the current runtime fallback, including the special B Final/Rework -> Master
    ZFLAP cleaning rule; they do not silently fall back to base time only.
    """
    rules = plant.get("rules", {})
    if not isinstance(rules, Mapping):
        raise ValueError("plant.rules must be a mapping")
    matrix = rules.get("setup_sec_by_transition", {})
    if matrix is not None and not isinstance(matrix, Mapping):
        raise ValueError("rules.setup_sec_by_transition must be a mapping")
    if isinstance(matrix, Mapping):
        by_machine = matrix.get(machine, {})
        if by_machine is not None and not isinstance(by_machine, Mapping):
            raise ValueError(
                f"rules.setup_sec_by_transition[{machine!r}] must be a mapping"
            )
        if isinstance(by_machine, Mapping):
            by_prev = by_machine.get(previous_compound, {})
            if by_prev is not None and not isinstance(by_prev, Mapping):
                raise ValueError(
                    "transition setup rows must map next compound to seconds"
                )
            if isinstance(by_prev, Mapping) and next_compound in by_prev:
                return _nonnegative_int(
                    by_prev[next_compound],
                    "setup_sec_by_transition"
                    f"[{machine}][{previous_compound}][{next_compound}]",
                )
    return _legacy_transition_fallback(
        previous_compound, next_compound, machine, plant
    )


def stage_specific_release_sec(
    *,
    compound: str,
    stage_name: str,
    base_release_sec: int,
    replan_time_sec: int,
    weighing_not_done: bool,
    plant: Mapping[str, Any],
    weighing_lead_sec: int = 7200,
) -> int:
    """Apply the reviewed preparation lead only to pending heavy Master1 work."""
    base = _nonnegative_int(base_release_sec, "base_release_sec")
    now = _nonnegative_int(replan_time_sec, "replan_time_sec")
    lead = _nonnegative_int(weighing_lead_sec, "weighing_lead_sec")
    if not isinstance(weighing_not_done, bool):
        raise ValueError("weighing_not_done must be boolean")
    rules = plant.get("rules", {})
    if not isinstance(rules, Mapping):
        raise ValueError("plant.rules must be a mapping")
    raw_heavy = rules.get("weighing_heavy_masters", []) or []
    if not isinstance(raw_heavy, Sequence) or isinstance(raw_heavy, (str, bytes)):
        raise ValueError("rules.weighing_heavy_masters must be a sequence")
    heavy = {str(value) for value in raw_heavy}
    compound_stage = _compound_type(compound, plant).strip()
    if not compound_stage:
        raise ValueError(f"plant.compounds[{compound!r}].type is required")
    if stage_name.strip().lower().replace("_", " ") != compound_stage.lower().replace("_", " "):
        raise ValueError(
            f"stage_name for {compound!r} conflicts with plant.compounds type"
        )
    normalized_stage = compound_stage.lower().replace("_", " ")
    is_master1 = normalized_stage in {"master 1", "master1", "m1"}
    if weighing_not_done and is_master1 and compound in heavy:
        return max(base, now + lead)
    return base


def tight_sequence_big_m(
    *,
    predecessor_latest_end: float,
    successor_earliest_start: float,
    setup_sec: float,
) -> float:
    """Bound-derived M for S_j >= E_i + setup - M(1-y)."""
    values = (predecessor_latest_end, successor_earliest_start, setup_sec)
    if any(not isfinite(float(v)) for v in values):
        raise ValueError("Big-M bounds must be finite")
    if float(setup_sec) < 0:
        raise ValueError("setup_sec cannot be negative")
    return max(
        0.0,
        float(predecessor_latest_end)
        + float(setup_sec)
        - float(successor_earliest_start),
    )


def tight_precedence_big_m(
    *,
    upstream_latest_end: float,
    downstream_earliest_start: float,
    lag_sec: float,
) -> float:
    """Bound-derived M for S_v >= E_u + lag - M(1-g)."""
    if float(lag_sec) < 0:
        raise ValueError("lag_sec cannot be negative")
    return tight_sequence_big_m(
        predecessor_latest_end=upstream_latest_end,
        successor_earliest_start=downstream_earliest_start,
        setup_sec=lag_sec,
    )


def shift_overlap_seconds(
    start_sec: int,
    end_sec: int,
    shifts: Sequence[Mapping[str, Any]],
) -> dict[str, int]:
    """Return exact overlap with each shift/reporting interval."""
    start = _nonnegative_int(start_sec, "start_sec")
    end = _nonnegative_int(end_sec, "end_sec")
    if end < start:
        raise ValueError("end_sec must be >= start_sec")
    out: dict[str, int] = {}
    for idx, shift in enumerate(shifts):
        if not isinstance(shift, Mapping):
            raise ValueError("each shift must be a mapping")
        s0 = _nonnegative_int(shift.get("start_sec", 0), "shift.start_sec")
        s1 = _nonnegative_int(shift.get("end_sec", 0), "shift.end_sec")
        if s1 < s0:
            raise ValueError("shift end_sec must be >= start_sec")
        overlap = max(0, min(end, s1) - max(start, s0))
        if overlap:
            label = str(
                shift.get("label", shift.get("name", f"shift_{idx + 1}"))
            )
            out[label] = out.get(label, 0) + overlap
    return out


def cumulative_shortage_by_checkpoint(
    *,
    demand: float,
    initial_available: float,
    completions: Iterable[tuple[int, float]],
    checkpoints_sec: Sequence[int],
) -> dict[int, float]:
    """Compute customer-facing Final shortage at explicit checkpoints."""
    demand_value = float(demand)
    initial = float(initial_available)
    if not isfinite(demand_value) or demand_value < 0:
        raise ValueError("demand must be finite and non-negative")
    if not isfinite(initial) or initial < 0:
        raise ValueError("initial_available must be finite and non-negative")
    normalized_completions: list[tuple[int, float]] = []
    for end, qty in completions:
        end_i = _nonnegative_int(end, "completion.end_sec")
        qty_f = float(qty)
        if not isfinite(qty_f) or qty_f < 0:
            raise ValueError(
                "completion quantity must be finite and non-negative"
            )
        normalized_completions.append((end_i, qty_f))
    normalized_completions.sort()

    parsed_checkpoints = sorted(
        {_nonnegative_int(value, "checkpoint") for value in checkpoints_sec}
    )
    out: dict[int, float] = {}
    for checkpoint in parsed_checkpoints:
        completed = sum(
            qty for end, qty in normalized_completions if end <= checkpoint
        )
        out[checkpoint] = max(0.0, demand_value - initial - completed)
    return out


def recovery_area(
    *,
    service_horizon_sec: int,
    shortage_by_checkpoint: Mapping[int, float],
) -> float:
    """Right-endpoint discrete recovery area for reporting/linearization."""
    service = _nonnegative_int(service_horizon_sec, "service_horizon_sec")
    previous = service
    previous_shortage: float | None = None
    area = 0.0
    parsed = sorted(
        (
            _nonnegative_int(raw_checkpoint, "checkpoint"),
            float(raw_shortage),
        )
        for raw_checkpoint, raw_shortage in shortage_by_checkpoint.items()
    )
    for checkpoint, shortage in parsed:
        if checkpoint <= service:
            raise ValueError(
                "recovery checkpoints must be after service horizon"
            )
        if not isfinite(shortage) or shortage < 0:
            raise ValueError("shortage must be finite and non-negative")
        if previous_shortage is not None and shortage > previous_shortage + 1e-9:
            raise ValueError("shortage must be non-increasing across checkpoints")
        delta = checkpoint - previous
        area += delta * shortage
        previous = checkpoint
        previous_shortage = shortage
    return area


def required_upstream_batches(
    downstream_batches: float,
    arc: RouteArc,
) -> float:
    qty = float(downstream_batches)
    if not isfinite(qty) or qty < 0:
        raise ValueError(
            "downstream_batches must be finite and non-negative"
        )
    coefficient = float(arc.upstream_batches_per_downstream_batch)
    if not isfinite(coefficient) or coefficient <= 0:
        raise ValueError(
            "arc.upstream_batches_per_downstream_batch must be finite and > 0"
        )
    return qty * coefficient
