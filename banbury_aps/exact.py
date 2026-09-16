from __future__ import annotations

from typing import Any, Dict

from .core import SolveResult
from .milp_v2 import solve as _solve_milp
from .preprocess import normalized_scenario


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    """Solve the pruned HiGHS MILP after common operational preprocessing.

    The normalized scenario subtracts machine downtime from shift calendars and turns
    baseline rows inside ``freeze_until_sec`` into ordinary fixed-job constraints.
    The v2 MILP also removes infeasible assignments/shifts and sequencing arcs that
    contradict technology precedence or fully fixed chronological order.
    """
    return _solve_milp(plant, normalized_scenario(scenario))
