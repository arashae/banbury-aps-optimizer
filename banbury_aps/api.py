from __future__ import annotations

from typing import Any, Dict

from .core import SolveResult, generate_jobs as _generate_jobs
from .heuristic import heuristic_solve as _heuristic_solve
from .local_search import improve_schedule as _improve_schedule
from .preflight import assert_valid_inputs
from .lot_policy_validation import (
    assert_valid_lot_sizing_policy,
    augment_validation_with_lot_bounds,
)
from .preprocess import normalized_scenario
from .rule_contracts import assert_solver_rule_scope_supported
from .scenario_policy import prepare_operational_scenario
from .validation import validate_result as _validate_result


def _working(scenario: Dict[str, Any]) -> Dict[str, Any]:
    return normalized_scenario(prepare_operational_scenario(scenario))


def _assert_public_inputs(plant: Dict[str, Any], scenario: Dict[str, Any]) -> None:
    """Run legacy structural preflight plus the v2.5 lot-sizing contract."""
    assert_valid_inputs(plant, scenario)
    assert_valid_lot_sizing_policy(plant, scenario)


def _reject_hard_due_heuristic(scenario: Dict[str, Any], operation: str) -> None:
    """Keep hard due dates on the exact feasibility path until natively supported."""
    if bool(scenario.get("hard_due_dates", False)):
        raise ValueError(
            f"{operation} does not yet support hard_due_dates=true as a native "
            "feasibility constraint. Use engine='milp' or engine='auto'; auto "
            "routes hard-due scenarios to the exact MILP backend."
        )


def generate_jobs(plant: Dict[str, Any], scenario: Dict[str, Any]):
    """Generate lots under the same operational policy/calendar used by solvers."""
    prepared = prepare_operational_scenario(scenario)
    _assert_public_inputs(plant, prepared)
    return _generate_jobs(plant, normalized_scenario(prepared))


def heuristic_solve(
    plant: Dict[str, Any], scenario: Dict[str, Any], restarts: int = 80
) -> SolveResult:
    """Public heuristic entry point with policy, downtime and freeze normalization."""
    prepared = prepare_operational_scenario(scenario)
    _assert_public_inputs(plant, prepared)
    assert_solver_rule_scope_supported(plant)
    _reject_hard_due_heuristic(prepared, "heuristic_solve")
    return _heuristic_solve(
        plant, normalized_scenario(prepared), restarts=restarts
    )


def _refresh_machine_kpis(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> None:
    working = _working(scenario)
    by_machine: Dict[str, Dict[str, float]] = {}
    for machine in plant["machines"]:
        rows = [row for row in result.schedule if row.get("machine") == machine]
        processing = sum(float(row.get("duration_sec", 0) or 0) for row in rows)
        available = sum(
            max(0, int(shift["end_sec"]) - int(shift["start_sec"]))
            for shift in working.get("shifts", {}).get(machine, [])
        )
        by_machine[machine] = {
            "jobs": len(rows),
            "processing_sec": round(processing, 3),
            "available_sec": available,
            "processing_utilization": (
                round(processing / available, 4) if available else 0
            ),
        }
    result.kpis["by_machine"] = by_machine


def improve_schedule(
    plant: Dict[str, Any], scenario: Dict[str, Any], base: SolveResult
) -> SolveResult:
    """Public local-search entry point with shared operational policy semantics."""
    prepared = prepare_operational_scenario(scenario)
    _assert_public_inputs(plant, prepared)
    assert_solver_rule_scope_supported(plant)
    _reject_hard_due_heuristic(prepared, "improve_schedule")
    result = _improve_schedule(plant, prepared, base)
    _refresh_machine_kpis(result, plant, prepared)
    if result.status == "HEURISTIC_LOCAL_IMPROVED":
        result.kpis["engine"] = "hybrid_local_search_v2"
    return result


def validate_result(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Validate against the same prepared/normalized scenario seen by the solver."""
    prepared = prepare_operational_scenario(scenario)
    _assert_public_inputs(plant, prepared)
    working = normalized_scenario(prepared)
    report = _validate_result(result, plant, working)
    return augment_validation_with_lot_bounds(
        report, result, plant, working
    )