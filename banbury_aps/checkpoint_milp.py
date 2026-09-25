from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Tuple

from .service_accounting import allocated_final_inventory_equivalents, final_stage_coefficient


@dataclass(frozen=True)
class CheckpointMilpArtifacts:
    checkpoints_sec: Tuple[int, ...]
    completion_by: Dict[Tuple[int, int], int]
    shortage: Dict[Tuple[str, int], int]
    fairness_var: int
    eod_shortage_expr: Dict[int, float]
    fairness_expr: Dict[int, float]
    recovery_right_expr: Dict[int, float]
    recovery_left_expr: Dict[int, float]


def _add_term(expr: Dict[int, float], variable: int, coefficient: float) -> None:
    if abs(float(coefficient)) <= 1e-15:
        return
    expr[variable] = expr.get(variable, 0.0) + float(coefficient)


def _service_demand(scenario: Mapping[str, Any]) -> Dict[str, int]:
    raw = scenario.get(
        "_service_demand_by_product",
        scenario.get("demand_by_product", {}),
    )
    if not isinstance(raw, Mapping):
        raise ValueError("demand_by_product must be a mapping")
    return {
        str(product): int(quantity)
        for product, quantity in raw.items()
        if int(quantity) > 0
    }


def _ordered_checkpoints(
    *,
    service_horizon_sec: int,
    planning_horizon_sec: int,
    recovery_checkpoints_sec: Sequence[int],
) -> Tuple[int, ...]:
    service = int(service_horizon_sec)
    planning = int(planning_horizon_sec)
    if service <= 0:
        raise ValueError("service_horizon_sec must be positive")
    if planning < service:
        raise ValueError("planning_horizon_sec must be >= service_horizon_sec")
    raw = [service]
    for value in recovery_checkpoints_sec:
        point = int(value)
        if point <= service or point > planning:
            raise ValueError(
                "recovery checkpoints must satisfy service_horizon_sec < checkpoint <= planning_horizon_sec"
            )
        raw.append(point)
    if planning > service:
        raw.append(planning)
    checkpoints = tuple(sorted(set(raw)))
    if checkpoints[0] != service or checkpoints[-1] != planning:
        raise AssertionError("checkpoint normalization failed")
    return checkpoints


def add_checkpoint_service_model(
    *,
    builder: Any,
    jobs: Sequence[Any],
    jobs_by_id: Mapping[str, Any],
    present: Mapping[int, int],
    end: Mapping[int, int],
    end_ub: Mapping[int, float],
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
    service_horizon_sec: int,
    planning_horizon_sec: int,
    recovery_checkpoints_sec: Sequence[int],
    epsilon_sec: float = 1.0,
) -> CheckpointMilpArtifacts:
    """Add exact-by-checkpoint Final completion and shortage variables.

    This helper is intentionally solver-agnostic except for the small Builder API
    already used by MILP v4/v5: ``var``, ``le``, ``ge`` and ``eq``. It does not
    claim exact continuous recovery-area optimization; it creates exact checkpoint
    service variables plus right/left Riemann recovery expressions whose gap can be
    audited against the event-based continuous v4 policy.
    """
    checkpoints = _ordered_checkpoints(
        service_horizon_sec=int(service_horizon_sec),
        planning_horizon_sec=int(planning_horizon_sec),
        recovery_checkpoints_sec=recovery_checkpoints_sec,
    )
    if epsilon_sec <= 0:
        raise ValueError("epsilon_sec must be positive")

    demand = _service_demand(scenario)
    final_inventory = allocated_final_inventory_equivalents(
        jobs_by_id, plant, scenario
    )
    final_jobs: Dict[str, list[int]] = {product: [] for product in demand}
    for i, job in enumerate(jobs):
        if (
            str(getattr(job, "source", "")) == "route"
            and int(getattr(job, "stage_index", 0))
            == int(getattr(job, "stage_count", 1)) - 1
            and str(getattr(job, "product", "")) in final_jobs
        ):
            final_jobs[str(job.product)].append(i)

    completion_by: Dict[Tuple[int, int], int] = {}
    for product, indices in final_jobs.items():
        for i in indices:
            job = jobs[i]
            age = float(getattr(job, "age_after_sec", 0) or 0)
            max_ready = float(end_ub[i]) + age
            previous_var = None
            for h_index, checkpoint in enumerate(checkpoints):
                variable = builder.var(
                    f"complete_by[{getattr(job, 'id', i)},{checkpoint}]",
                    0,
                    1,
                    integer=True,
                )
                completion_by[i, h_index] = variable
                # Completion is impossible when the lot is absent.
                builder.le({variable: 1.0, present[i]: -1.0}, 0.0)

                # B=1 => end+age <= checkpoint.
                late_m = max(1.0, max_ready - float(checkpoint))
                builder.le(
                    {
                        end[i]: 1.0,
                        variable: late_m,
                    },
                    float(checkpoint) - age + late_m,
                )

                # Canonical reverse implication for integer-second semantics:
                # present=1 and B=0 => end+age >= checkpoint + epsilon.
                early_m = max(
                    1.0,
                    float(checkpoint) + float(epsilon_sec),
                )
                builder.ge(
                    {
                        end[i]: 1.0,
                        variable: -early_m,
                        present[i]: -early_m,
                    },
                    float(checkpoint)
                    + float(epsilon_sec)
                    - age
                    - 2.0 * early_m,
                )

                if previous_var is not None:
                    builder.le({previous_var: 1.0, variable: -1.0}, 0.0)
                previous_var = variable

    shortage: Dict[Tuple[str, int], int] = {}
    fairness = builder.var("checkpoint_max_shortage_ratio", 0.0, 1.0)
    eod_shortage_expr: Dict[int, float] = {}
    fairness_expr = {fairness: 1.0}

    for product, quantity in demand.items():
        coefficient = float(final_stage_coefficient(product, plant))
        inventory = float(final_inventory.get(product, 0.0))
        for h_index, checkpoint in enumerate(checkpoints):
            short = builder.var(
                f"checkpoint_shortage[{product},{checkpoint}]",
                0.0,
                float(quantity),
            )
            shortage[product, h_index] = short
            expr = {short: 1.0}
            for i in final_jobs.get(product, []):
                equiv = float(getattr(jobs[i], "qty", 0) or 0) / coefficient
                _add_term(expr, completion_by[i, h_index], equiv)
            # SHORT >= D - inventory - completed_final_equiv.
            builder.ge(expr, float(quantity) - inventory)

            if h_index == 0:
                _add_term(eod_shortage_expr, short, 1.0)
                builder.ge(
                    {
                        fairness: 1.0,
                        short: -1.0 / max(1, quantity),
                    },
                    0.0,
                )

            if h_index > 0:
                # Physical service accumulation is monotone, so shortage cannot rise.
                builder.le(
                    {
                        short: 1.0,
                        shortage[product, h_index - 1]: -1.0,
                    },
                    0.0,
                )

    recovery_right_expr: Dict[int, float] = {}
    recovery_left_expr: Dict[int, float] = {}
    for h_index in range(1, len(checkpoints)):
        width = float(checkpoints[h_index] - checkpoints[h_index - 1])
        for product in demand:
            _add_term(
                recovery_right_expr,
                shortage[product, h_index],
                width,
            )
            _add_term(
                recovery_left_expr,
                shortage[product, h_index - 1],
                width,
            )

    return CheckpointMilpArtifacts(
        checkpoints_sec=checkpoints,
        completion_by=completion_by,
        shortage=shortage,
        fairness_var=fairness,
        eod_shortage_expr=eod_shortage_expr,
        fairness_expr=fairness_expr,
        recovery_right_expr=recovery_right_expr,
        recovery_left_expr=recovery_left_expr,
    )
