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


def improve_schedule(
    plant: Dict[str, Any], scenario: Dict[str, Any], base: SolveResult
) -> SolveResult:
    """Public local-search entry point with the same fail-fast input contract."""
    assert_valid_inputs(plant, scenario)
    return _improve_schedule(plant, scenario, base)


def validate_result(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Validate against the same normalized scenario seen by the solver."""
    assert_valid_inputs(plant, scenario)
    return _validate_result(result, plant, normalized_scenario(scenario))
