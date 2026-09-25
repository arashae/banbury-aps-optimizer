from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Mapping

from .model_vnext import resolve_horizon_policy, stage_specific_release_sec
from .v4_policy_runtime import validate_transition_setup_matrix


_V4_MODES = {"hierarchical_v4", "lexicographic_v4"}


def _nonnegative_int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a non-negative integer")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if parsed < 0 or abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{field} must be a non-negative integer")
    return int(round(parsed))


def prepare_v4_runtime_scenario(
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> Dict[str, Any]:
    """Normalize v4-only semantics before ordinary operational preparation."""
    setup_errors = validate_transition_setup_matrix(plant)
    if setup_errors:
        preview = "; ".join(error["detail"] for error in setup_errors[:3])
        raise ValueError(
            f"Invalid setup_sec_by_transition ({len(setup_errors)} error(s)): {preview}"
        )

    out = deepcopy(dict(scenario))
    mode = str(out.get("objective_mode", "hierarchical_v4")).lower()
    if mode not in _V4_MODES:
        raise ValueError(
            f"v4 runtime requires objective_mode in {sorted(_V4_MODES)}, got {mode!r}"
        )
    out["objective_mode"] = mode

    # Keep management/reporting intervals separate from solver-effective capacity.
    # normalized_scenario may subtract downtime or merge touching windows and thereby
    # lose user labels/modes. Preserve the original shift definitions unless a
    # dedicated reporting_shifts mapping was supplied explicitly.
    if "reporting_shifts" not in out:
        raw_shifts = out.get("shifts", {})
        if raw_shifts is not None and not isinstance(raw_shifts, Mapping):
            raise ValueError("shifts must be a mapping by machine")
        out["reporting_shifts"] = deepcopy(dict(raw_shifts or {}))
    elif not isinstance(out.get("reporting_shifts"), Mapping):
        raise ValueError("reporting_shifts must be a mapping by machine")

    horizons = resolve_horizon_policy(out)
    if horizons.service_horizon_sec <= 0:
        raise ValueError("service_horizon_sec must be positive for v4 runtime")
    if horizons.planning_horizon_sec <= 0:
        raise ValueError("planning_horizon_sec must be positive for v4 runtime")

    out["service_horizon_sec"] = horizons.service_horizon_sec
    out["planning_horizon_sec"] = horizons.planning_horizon_sec
    out["horizon_sec"] = horizons.planning_horizon_sec
    out.setdefault("default_due_sec", horizons.service_horizon_sec)
    out.setdefault("direct_due_sec", horizons.service_horizon_sec)

    pending_raw = out.get("weighing_pending_compounds", ()) or ()
    if isinstance(pending_raw, (str, bytes)) or not isinstance(
        pending_raw, (list, tuple, set)
    ):
        raise ValueError("weighing_pending_compounds must be a sequence")
    pending = {str(value) for value in pending_raw}

    remaining_raw = out.get("weighing_remaining_sec_by_compound", {}) or {}
    if not isinstance(remaining_raw, Mapping):
        raise ValueError("weighing_remaining_sec_by_compound must be a mapping")
    remaining = {
        str(compound): _nonnegative_int(
            value, f"weighing_remaining_sec_by_compound[{compound!r}]"
        )
        for compound, value in remaining_raw.items()
    }

    release_raw = out.get("release_by_compound_sec", {}) or {}
    if not isinstance(release_raw, Mapping):
        raise ValueError("release_by_compound_sec must be a mapping")
    release = {
        str(key): _nonnegative_int(value, f"release_by_compound_sec[{key!r}]")
        for key, value in release_raw.items()
    }

    replan_time = _nonnegative_int(
        out.get("replan_time_sec", 0) or 0, "replan_time_sec"
    )
    default_lead = _nonnegative_int(
        out.get("weighing_lead_sec", 7200) or 0, "weighing_lead_sec"
    )
    compounds = plant.get("compounds", {})
    if not isinstance(compounds, Mapping):
        raise ValueError("plant.compounds must be a mapping")

    known_compounds = {str(compound) for compound in compounds}
    unknown_weighing = (pending | set(remaining)) - known_compounds
    if unknown_weighing:
        raise ValueError(
            "weighing state references unknown compound(s): "
            + ", ".join(sorted(unknown_weighing))
        )
    unknown_release = set(release) - known_compounds
    if unknown_release:
        raise ValueError(
            "release_by_compound_sec references unknown compound(s): "
            + ", ".join(sorted(unknown_release))
        )

    for compound, spec in compounds.items():
        if not isinstance(spec, Mapping):
            continue
        stage_name = str(spec.get("type", ""))
        compound_name = str(compound)
        explicit_remaining = remaining.get(compound_name)
        is_pending = compound_name in pending or explicit_remaining is not None
        if not is_pending:
            continue
        lead = explicit_remaining if explicit_remaining is not None else default_lead
        release[compound_name] = stage_specific_release_sec(
            compound=compound_name,
            stage_name=stage_name,
            base_release_sec=int(release.get(compound_name, 0)),
            replan_time_sec=replan_time,
            weighing_not_done=True,
            plant=plant,
            weighing_lead_sec=lead,
        )

    out["release_by_compound_sec"] = release
    return out
