from __future__ import annotations

from typing import Any, Dict

from .core import SolveResult, generate_jobs as _generate_jobs
from .heuristic import heuristic_solve as _heuristic_solve
from .heuristic_v4 import heuristic_solve_v4 as _heuristic_solve_v4
from .local_search import improve_schedule as _improve_schedule
from .local_search_v4 import improve_schedule_v4 as _improve_schedule_v4
from .swap_search import improve_pair_swaps as _improve_pair_swaps_v3
from .swap_search_v4 import improve_pair_swaps_v4 as _improve_pair_swaps_v4
from .preflight import assert_valid_inputs
from .lot_policy_validation import (
    assert_valid_lot_sizing_policy,
    augment_validation_with_lot_bounds,
)
from .preprocess import normalized_scenario
from .rule_contracts import assert_solver_rule_scope_supported
from .scenario_policy import prepare_operational_scenario
from .v4_scenario import prepare_v4_runtime_scenario
from .validation import validate_result as _validate_result


_V4_MODES = {"hierarchical_v4", "lexicographic_v4"}


def _objective_mode(scenario: Dict[str, Any]) -> str:
    return str(scenario.get("objective_mode", "hierarchical_v3")).lower()


def _v4_aware_input(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    if _objective_mode(scenario) in _V4_MODES:
        return prepare_v4_runtime_scenario(plant, scenario)
    return scenario


def _working(plant: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, Any]:
    return normalized_scenario(
        prepare_operational_scenario(_v4_aware_input(plant, scenario))
    )


def _assert_public_inputs(plant: Dict[str, Any], scenario: Dict[str, Any]) -> None:
    assert_valid_inputs(plant, scenario)
    assert_valid_lot_sizing_policy(plant, scenario)


def _reject_hard_due_heuristic(scenario: Dict[str, Any], operation: str) -> None:
    if bool(scenario.get("hard_due_dates", False)):
        raise ValueError(
            f"{operation} does not yet support hard_due_dates=true as a native "
            "feasibility constraint. Use an exact backend that implements the "
            "requested objective semantics."
        )


def generate_jobs(plant: Dict[str, Any], scenario: Dict[str, Any]):
    source = _v4_aware_input(plant, scenario)
    prepared = prepare_operational_scenario(source)
    _assert_public_inputs(plant, prepared)
    return _generate_jobs(plant, normalized_scenario(prepared))


def heuristic_solve(
    plant: Dict[str, Any], scenario: Dict[str, Any], restarts: int = 80
) -> SolveResult:
    source = _v4_aware_input(plant, scenario)
    prepared = prepare_operational_scenario(source)
    _assert_public_inputs(plant, prepared)
    assert_solver_rule_scope_supported(plant)
    _reject_hard_due_heuristic(prepared, "heuristic_solve")
    working = normalized_scenario(prepared)
    if _objective_mode(working) in _V4_MODES:
        return _heuristic_solve_v4(
            plant,
            source,
            seed=int(working.get("heuristic_seed", 1405)),
        )
    return _heuristic_solve(plant, working, restarts=restarts)


def _refresh_machine_kpis(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> None:
    working = _working(plant, scenario)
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


def _prepare_v4_search_call(
    plant: Dict[str, Any], scenario: Dict[str, Any], operation: str
) -> Dict[str, Any]:
    source = prepare_v4_runtime_scenario(plant, scenario)
    prepared = prepare_operational_scenario(source)
    _assert_public_inputs(plant, prepared)
    assert_solver_rule_scope_supported(plant)
    if bool(prepared.get("hard_due_dates", False)):
        raise ValueError(
            f"hierarchical_v4 {operation} does not support hard_due_dates=true; "
            "the matching exact v4/checkpoint backend is not implemented yet"
        )
    return source


def improve_schedule(
    plant: Dict[str, Any], scenario: Dict[str, Any], base: SolveResult
) -> SolveResult:
    if _objective_mode(scenario) in _V4_MODES:
        source = _prepare_v4_search_call(plant, scenario, "local search")
        result = _improve_schedule_v4(plant, source, base)
        _refresh_machine_kpis(result, plant, source)
        if result.status == "HEURISTIC_V4_LOCAL_IMPROVED":
            result.kpis["engine"] = "hierarchical_v4_local_search"
        return result

    prepared = prepare_operational_scenario(scenario)
    _assert_public_inputs(plant, prepared)
    assert_solver_rule_scope_supported(plant)
    _reject_hard_due_heuristic(prepared, "improve_schedule")
    result = _improve_schedule(plant, prepared, base)
    _refresh_machine_kpis(result, plant, prepared)
    if result.status == "HEURISTIC_LOCAL_IMPROVED":
        result.kpis["engine"] = "hybrid_local_search_v2"
    return result


def improve_pair_swaps(
    plant: Dict[str, Any], scenario: Dict[str, Any], base: SolveResult
) -> SolveResult:
    """Objective-aware public pair-swap entry point."""
    if _objective_mode(scenario) in _V4_MODES:
        source = _prepare_v4_search_call(plant, scenario, "pair swap")
        result = _improve_pair_swaps_v4(plant, source, base)
        _refresh_machine_kpis(result, plant, source)
        if result.status == "HEURISTIC_V4_PAIR_SWAP_IMPROVED":
            result.kpis["engine"] = "hierarchical_v4_pair_swap"
        return result
    return _improve_pair_swaps_v3(plant, scenario, base)


def validate_result(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    source = _v4_aware_input(plant, scenario)
    prepared = prepare_operational_scenario(source)
    _assert_public_inputs(plant, prepared)
    working = normalized_scenario(prepared)
    report = _validate_result(result, plant, working)
    return augment_validation_with_lot_bounds(report, result, plant, working)
