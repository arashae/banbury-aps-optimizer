from __future__ import annotations

from typing import Any, Dict

from .core import SolveResult
from .milp_v4 import solve as _solve_legacy_milp
from .milp_v5 import solve as _solve_lexicographic_milp
from .preflight import assert_valid_inputs
from .preprocess import normalized_scenario
from .scenario_policy import prepare_operational_scenario


_HIERARCHICAL_MODES = {
    "hierarchical",
    "hierarchical_v2",
    "hierarchical_v3",
    "lexicographic",
    "lexicographic_v2",
    "lexicographic_v3",
}


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    """Solve the requested exact MILP under one operational scenario policy.

    ``legacy_weighted`` routes to the frozen HiGHS MILP v4 benchmark.
    Hierarchical/lexicographic modes route to staged exact MILP v5.  v5 enters a
    lower-priority stage only after the preceding stage is proved optimal, so an
    interrupted solve returns a partial-proof status rather than a false global
    optimality claim.
    """
    prepared = prepare_operational_scenario(scenario)
    assert_valid_inputs(plant, prepared)
    working = normalized_scenario(prepared)
    objective_mode = str(
        prepared.get("objective_mode", "hierarchical_v3")
    ).lower()

    if objective_mode in _HIERARCHICAL_MODES:
        result = _solve_lexicographic_milp(plant, working)
        result.kpis["engine"] = "highs_lexicographic_v5"
        result.kpis["engine_revision"] = "v5"
        return result

    result = _solve_legacy_milp(plant, working)
    result.kpis["engine"] = "highs_milp_v2"
    result.kpis["engine_revision"] = "v4"

    if bool(prepared.get("shift_extension_policy", {}).get("enabled", False)):
        result.kpis["shift_extension_exact_warning"] = (
            "Legacy MILP v4 can use expanded shift capacity but does not "
            "internalize tier cost. Use a hierarchical objective_mode to route "
            "the same instance through staged exact MILP v5."
        )
    return result
