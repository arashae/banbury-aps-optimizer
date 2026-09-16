from __future__ import annotations

from typing import Any, Dict

from .core import SolveResult
from .milp import solve as _solve_milp
from .preprocess import normalized_scenario


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    """Solve the exact HiGHS MILP after common operational preprocessing.

    The normalized scenario subtracts machine downtime from shift calendars and turns
    baseline rows inside ``freeze_until_sec`` into ordinary fixed-job constraints.
    This keeps exact and heuristic engines aligned on replanning semantics.
    """
    return _solve_milp(plant, normalized_scenario(scenario))
