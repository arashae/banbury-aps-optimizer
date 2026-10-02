from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict

from .core import SolveResult
from .milp_v4 import solve as _solve_legacy_milp
from .milp_v5 import solve as _solve_lexicographic_milp
from .milp_v6 import solve as _solve_checkpoint_joint_v6
from .preflight import assert_valid_inputs
from .preprocess import normalized_scenario
from .rule_contracts import assert_solver_rule_scope_supported
from .scenario_policy import prepare_operational_scenario
from .v4_scenario import prepare_v4_runtime_scenario


_HIERARCHICAL_MODES = {
    "hierarchical",
    "hierarchical_v2",
    "hierarchical_v3",
    "lexicographic",
    "lexicographic_v2",
    "lexicographic_v3",
}
_V4_MODES = {"hierarchical_v4", "lexicographic_v4"}
_V6_ENGINES = {"exact_v6", "milp_v6", "checkpoint_milp_v6"}
_LEGACY_MODES = {"legacy_weighted"}
# Balanced-coverage objective, plant decision 1405/07/09: cover the window,
# spread any shortfall, then hit the 24 h target. Served by the same staged v5
# MILP with a different stage order.
_BALANCED_COVERAGE_MODES = {
    "balanced_coverage",
    "hierarchical_v5",
    "lexicographic_v5",
}


def _apply_lexicographic_proof_contract(
    scenario: Dict[str, Any],
) -> Dict[str, Any]:
    """Return a copy with an explicit, internally consistent proof policy."""
    out = deepcopy(scenario)
    approximate = bool(
        out.get("allow_approximate_lexicographic_proof", False)
    )

    requested_gap = float(out.get("lexicographic_mip_rel_gap", 0.0))
    if requested_gap < 0:
        raise ValueError("lexicographic_mip_rel_gap cannot be negative")

    proof_gap_was_explicit = "lexicographic_proof_gap" in out
    proof_gap = float(out.get("lexicographic_proof_gap", 1e-9))
    if proof_gap < 0:
        raise ValueError("lexicographic_proof_gap cannot be negative")

    fix_tolerance = float(out.get("lexicographic_fix_tolerance", 1e-7))
    if fix_tolerance < 0:
        raise ValueError("lexicographic_fix_tolerance cannot be negative")

    if not approximate:
        if requested_gap > 1e-15:
            raise ValueError(
                "Nonzero lexicographic_mip_rel_gap requires "
                "allow_approximate_lexicographic_proof=true"
            )
        if proof_gap > 1e-9 + 1e-15:
            raise ValueError(
                "lexicographic_proof_gap above the strict numerical tolerance "
                "requires allow_approximate_lexicographic_proof=true"
            )
        out["lexicographic_mip_rel_gap"] = 0.0
        out["lexicographic_proof_gap"] = min(proof_gap, 1e-9)
    else:
        if not proof_gap_was_explicit:
            out["lexicographic_proof_gap"] = requested_gap

    return out


def _normalize_lexicographic_result_semantics(
    result: SolveResult,
    scenario: Dict[str, Any],
) -> SolveResult:
    """Report exact proof whenever it was achieved, even if approximation was allowed."""
    approximate_allowed = bool(
        scenario.get("allow_approximate_lexicographic_proof", False)
    )
    stages = result.kpis.get("lexicographic_stages", [])

    if not approximate_allowed:
        result.kpis["lexicographic_exact_optimal"] = bool(
            result.kpis.get("lexicographic_optimal", False)
        )
        result.kpis["lexicographic_approximate_closed"] = False
        for stage in stages:
            if isinstance(stage, dict):
                stage["closed_under_configured_gap"] = bool(
                    stage.get("proven_optimal", False)
                )
                stage["exact_proven_optimal"] = bool(
                    stage.get("proven_optimal", False)
                )
        return result

    all_closed = bool(result.kpis.get("lexicographic_optimal", False))
    exact_flags = []
    for stage in stages:
        if not isinstance(stage, dict):
            continue
        closed = bool(stage.get("proven_optimal", False))
        stage["closed_under_configured_gap"] = closed
        gap = stage.get("mip_gap")
        exact = closed and (gap is None or float(gap) <= 1e-9 + 1e-15)
        stage["exact_proven_optimal"] = exact
        exact_flags.append(exact)

    all_exact = all_closed and all(exact_flags)
    if all_exact:
        result.kpis["lexicographic_exact_optimal"] = True
        result.kpis["lexicographic_approximate_closed"] = False
        result.kpis["lexicographic_optimal"] = True
        for stage in stages:
            if isinstance(stage, dict):
                stage["proven_optimal"] = bool(
                    stage.get("exact_proven_optimal", False)
                )
        return result

    for stage in stages:
        if isinstance(stage, dict):
            stage["proven_optimal"] = bool(
                stage.get("exact_proven_optimal", False)
            )

    result.kpis["lexicographic_exact_optimal"] = False
    result.kpis["lexicographic_approximate_closed"] = all_closed
    result.kpis["lexicographic_optimal"] = False

    if all_closed and result.status == "OPTIMAL_LEXICOGRAPHIC":
        result.status = "APPROXIMATE_LEXICOGRAPHIC_CLOSED"
        result.message = (
            result.message
            + " | all stages closed under the configured approximate MIP-gap "
            "criterion; exact lexicographic optimality is not claimed"
        )
    return result


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    """Solve an exact runtime mode whose matching formulation is implemented."""
    raw_objective_mode = str(
        scenario.get("objective_mode", "hierarchical_v3")
    ).lower()
    raw_engine = str(scenario.get("engine", "")).lower()

    # v4 exact-v6 is deliberately opt-in. The old boundary remains intact when an
    # engine is omitted or legacy `milp` is requested, so callers cannot silently
    # switch from the reviewed heuristic semantics to checkpoint exactness.
    if raw_objective_mode in _V4_MODES and raw_engine in _V6_ENGINES:
        source = prepare_v4_runtime_scenario(plant, scenario)
        prepared = prepare_operational_scenario(source)
        assert_valid_inputs(plant, prepared)
        assert_solver_rule_scope_supported(plant)
        prepared = _apply_lexicographic_proof_contract(prepared)

        # Use the same shared capacity preparation as the older exact engines:
        # machine downtime is subtracted from solver-facing windows and a freeze
        # boundary materializes baseline rows into fixed_jobs. v6 consumes the former
        # natively and deliberately rejects the latter until fixed/replanning support
        # is implemented, rather than silently ignoring either operational state.
        working = normalized_scenario(prepared)
        result = _solve_checkpoint_joint_v6(plant, working)
        result.kpis["lexicographic_proof_contract"] = {
            "allow_approximate": bool(
                prepared.get("allow_approximate_lexicographic_proof", False)
            ),
            "requested_mip_rel_gap": float(
                prepared.get("lexicographic_mip_rel_gap", 0.0)
            ),
            "proof_gap": float(
                prepared.get("lexicographic_proof_gap", 1e-9)
            ),
            "fix_tolerance": float(
                prepared.get("lexicographic_fix_tolerance", 1e-7)
            ),
        }
        return _normalize_lexicographic_result_semantics(result, prepared)

    prepared = prepare_operational_scenario(scenario)
    assert_valid_inputs(plant, prepared)
    assert_solver_rule_scope_supported(plant)
    objective_mode = str(
        prepared.get("objective_mode", "hierarchical_v3")
    ).lower()

    if objective_mode in _V4_MODES:
        raise ValueError(
            "hierarchical_v4 / lexicographic_v4 is intentionally not routed to "
            "exact MILP v5. Use solve_v4_heuristic / optimizer_v4.py for the "
            "continuous event-time v4 runtime, or explicitly set engine=exact_v6 "
            "for the newer checkpoint-exact joint-Q formulation and its documented "
            "implementation boundary."
        )

    if objective_mode in _HIERARCHICAL_MODES or objective_mode in _BALANCED_COVERAGE_MODES:
        prepared = _apply_lexicographic_proof_contract(prepared)
        working = normalized_scenario(prepared)
        result = _solve_lexicographic_milp(plant, working)
        result.kpis["engine"] = "highs_lexicographic_v5"
        result.kpis["engine_revision"] = "v5"
        result.kpis["lexicographic_proof_contract"] = {
            "allow_approximate": bool(
                prepared.get(
                    "allow_approximate_lexicographic_proof", False
                )
            ),
            "requested_mip_rel_gap": float(
                prepared.get("lexicographic_mip_rel_gap", 0.0)
            ),
            "proof_gap": float(
                prepared.get("lexicographic_proof_gap", 1e-9)
            ),
            "fix_tolerance": float(
                prepared.get("lexicographic_fix_tolerance", 1e-7)
            ),
        }
        return _normalize_lexicographic_result_semantics(result, prepared)

    if objective_mode not in _LEGACY_MODES:
        allowed = sorted(_HIERARCHICAL_MODES | _V4_MODES | _LEGACY_MODES)
        raise ValueError(
            f"Unknown objective_mode {objective_mode!r}. Expected one of: "
            + ", ".join(allowed)
        )

    working = normalized_scenario(prepared)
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
