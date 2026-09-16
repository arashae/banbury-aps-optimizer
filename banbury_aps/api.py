from __future__ import annotations

from typing import Any, Dict

from .core import SolveResult, generate_jobs as _generate_jobs
from .heuristic import heuristic_solve as _heuristic_solve
from .local_search import improve_schedule as _improve_schedule
from .preflight import assert_valid_inputs
from .preprocess import normalized_scenario
from .validation import validate_result as _validate_result


def generate_jobs(plant: Dict[str, Any], scenario: Dict[str, Any]):
    """Generate lots from the same effective calendar used by all solver engines."""
    assert_valid_inputs(plant, scenario)
    return _generate_jobs(plant, normalized_scenario(scenario))


def heuristic_solve(
    plant: Dict[str, Any], scenario: Dict[str, Any], restarts: int = 80
) -> SolveResult:
    """Public heuristic entry point with preflight and downtime/freeze normalization."""
    assert_valid_inputs(plant, scenario)
    return _heuristic_solve(plant, normalized_scenario(scenario), restarts=restarts)


def _refresh_machine_kpis(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> None:
    working = normalized_scenario(scenario)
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
            "processing_utilization": round(processing / available, 4)
            if available
            else 0,
        }
    result.kpis["by_machine"] = by_machine


def improve_schedule(
    plant: Dict[str, Any], scenario: Dict[str, Any], base: SolveResult
) -> SolveResult:
    """Public local-search entry point with fail-fast checks and refreshed KPIs."""
    assert_valid_inputs(plant, scenario)
    result = _improve_schedule(plant, scenario, base)
    _refresh_machine_kpis(result, plant, scenario)
    if result.status == "HEURISTIC_LOCAL_IMPROVED":
        result.kpis["engine"] = "hybrid_local_search_v2"
    return result


def validate_result(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Validate against the same normalized scenario seen by the solver."""
    assert_valid_inputs(plant, scenario)
    return _validate_result(result, plant, normalized_scenario(scenario))
