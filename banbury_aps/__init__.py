"""Banbury APS optimization package."""

from .core import Job, SolveResult, load_yaml, eligible_machines, lot_limit
from .exact import solve as _exact_solve
from .api import (
    generate_jobs,
    heuristic_solve,
    improve_schedule,
    improve_pair_swaps,
    validate_result,
)
from .preflight import validate_inputs as _validate_inputs
from .lot_policy_validation import validate_lot_sizing_policy
from .preprocess import effective_shifts, frozen_job_specs, normalized_scenario
from .v4_runtime import prepare_v4_runtime_scenario, solve_v4_heuristic


def validate_inputs(plant, scenario):
    """Public preflight including the v2.5 lot-sizing policy contract."""
    report = _validate_inputs(plant, scenario)
    extra = validate_lot_sizing_policy(plant, scenario)
    if not extra:
        return report
    out = dict(report)
    errors = list(out.get("errors", [])) + list(extra)
    out["errors"] = errors
    out["error_count"] = len(errors)
    out["valid"] = not errors
    return out


def assert_valid_inputs(plant, scenario):
    report = validate_inputs(plant, scenario)
    if report["valid"]:
        return
    preview = "; ".join(
        f"{item['rule']}: {item['detail']}" for item in report["errors"][:5]
    )
    if report["error_count"] > 5:
        preview += f"; +{report['error_count'] - 5} more"
    raise ValueError(
        f"Invalid Banbury APS input ({report['error_count']} error(s)): {preview}"
    )


def solve(plant, scenario):
    """Public exact solve entry point with the same combined preflight contract."""
    assert_valid_inputs(plant, scenario)
    return _exact_solve(plant, scenario)


__all__ = [
    "Job",
    "SolveResult",
    "load_yaml",
    "generate_jobs",
    "eligible_machines",
    "lot_limit",
    "solve",
    "solve_v4_heuristic",
    "prepare_v4_runtime_scenario",
    "heuristic_solve",
    "improve_schedule",
    "improve_pair_swaps",
    "validate_result",
    "validate_inputs",
    "assert_valid_inputs",
    "effective_shifts",
    "frozen_job_specs",
    "normalized_scenario",
]
