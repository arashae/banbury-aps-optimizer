"""Banbury APS optimization package."""

from .core import Job, SolveResult, load_yaml, generate_jobs, eligible_machines, lot_limit
from .milp import solve as _milp_solve
from .heuristic import heuristic_solve
from .validation import validate_result
from .diagnostics import preflight_diagnostics
from .preprocess import (
    effective_shifts,
    baseline_job_map,
    frozen_job_specs,
    normalized_scenario,
    exact_model_scenario,
    feasible_machines,
)


def solve(plant, scenario):
    """Public exact solver with v2 calendar/freeze/aging preprocessing."""
    return _milp_solve(plant, exact_model_scenario(plant, scenario))


__all__ = [
    "Job",
    "SolveResult",
    "load_yaml",
    "generate_jobs",
    "eligible_machines",
    "lot_limit",
    "solve",
    "heuristic_solve",
    "validate_result",
    "preflight_diagnostics",
    "effective_shifts",
    "baseline_job_map",
    "frozen_job_specs",
    "normalized_scenario",
    "exact_model_scenario",
    "feasible_machines",
]
