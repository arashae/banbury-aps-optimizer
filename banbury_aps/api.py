from __future__ import annotations

from typing import Any, Dict, Tuple, List

from .core import Job, SolveResult, generate_jobs as _generate_jobs
from .heuristic import heuristic_solve as _heuristic_solve
from .preprocess import normalized_scenario
from .validation import validate_result as _validate_result


def generate_jobs(
    plant: Dict[str, Any], scenario: Dict[str, Any]
):
    """Generate lots from the same effective calendar used by all solver engines.

    Normalizing here is important because lot splitting depends on the longest usable
    shift window. A downtime block can fragment a nominal shift and therefore change
    the maximum lot that can physically fit in one priority.
    """
    return _generate_jobs(plant, normalized_scenario(scenario))


def heuristic_solve(
    plant: Dict[str, Any], scenario: Dict[str, Any], restarts: int = 80
) -> SolveResult:
    """Public heuristic entry point with downtime/freeze normalization."""
    return _heuristic_solve(plant, normalized_scenario(scenario), restarts=restarts)


def validate_result(
    result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Validate against the same normalized scenario seen by the solver."""
    return _validate_result(result, plant, normalized_scenario(scenario))
