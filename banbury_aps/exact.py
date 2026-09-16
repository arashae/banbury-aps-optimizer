from __future__ import annotations

from typing import Any, Dict

from .core import SolveResult
from .milp_v2 import solve as _solve_milp
from .preflight import assert_valid_inputs
from .preprocess import normalized_scenario


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    """Solve the pruned HiGHS MILP after fail-fast input checks and preprocessing."""
    assert_valid_inputs(plant, scenario)
    return _solve_milp(plant, normalized_scenario(scenario))
