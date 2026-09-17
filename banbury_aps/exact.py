from __future__ import annotations

from typing import Any, Dict

from .core import SolveResult
from .milp_v4 import solve as _solve_milp
from .preflight import assert_valid_inputs
from .preprocess import normalized_scenario
from .scenario_policy import prepare_operational_scenario


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    """Solve HiGHS MILP v4 under the shared operational scenario policy.

    MILP v4 still optimizes the legacy weighted scalar objective. The strict
    hierarchical operational objective is currently enforced by the hybrid
    candidate-selection layer in optimizer.solve_auto().
    """
    prepared = prepare_operational_scenario(scenario)
    assert_valid_inputs(plant, prepared)
    result = _solve_milp(plant, normalized_scenario(prepared))
    result.kpis["engine"] = "highs_milp_v2"
    result.kpis["engine_revision"] = "v4"

    if str(prepared.get("objective_mode", "hierarchical_v2")).lower() in {
        "hierarchical",
        "hierarchical_v2",
        "lexicographic",
        "lexicographic_v2",
    }:
        result.kpis["objective_compatibility_warning"] = (
            "MILP v4 proves optimality for the legacy weighted scalar objective, "
            "not for hierarchical_v2. Use auto/hybrid for operational hierarchical "
            "selection until exact v5 implements staged lexicographic solves."
        )

    if bool(prepared.get("shift_extension_policy", {}).get("enabled", False)):
        result.kpis["shift_extension_exact_warning"] = (
            "MILP v4 can use expanded shift capacity but does not yet internalize "
            "tier cost in its exact objective. Operational auto mode therefore "
            "routes hierarchical_v2 through the hybrid policy engine."
        )
    return result
