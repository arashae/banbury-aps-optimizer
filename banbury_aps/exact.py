from __future__ import annotations

from typing import Any, Dict

from .core import SolveResult
from .milp_v4 import solve as _solve_milp
from .preflight import assert_valid_inputs
from .preprocess import normalized_scenario


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    """Solve the precedence-tightened HiGHS MILP v4 after fail-fast preprocessing."""
    assert_valid_inputs(plant, scenario)
    result = _solve_milp(plant, normalized_scenario(scenario))
    # Keep the public engine label stable for downstream reports/tests while exposing
    # the formulation revision separately.
    result.kpis["engine"] = "highs_milp_v2"
    result.kpis["engine_revision"] = "v4"
    return result
