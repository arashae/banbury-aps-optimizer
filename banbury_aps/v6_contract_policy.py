"""Versioned configuration boundary for exact-v6 plant-policy decisions.

The values document the semantics that the current MILP implements. A future plant
decision may select another value only after its matching constraints, audit and
tests are added; unsupported values fail before model construction.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Dict


_DEFAULTS = {
    "material_availability_mode": "after_priority_completion",
    "aging_reference": "priority_end",
    "direct_rework_service_mode": "reject",
    "running_wip_mode": "reject",
    "auxiliary_resource_mode": "not_modeled",
    "shift_mode_selection": "fixed_calendar",
    "recovery_objective": "checkpoint_right_endpoint",
    "objective_policy_version": "reviewed_2026_09_25",
}

_ALLOWED = {
    "material_availability_mode": {"after_priority_completion"},
    "aging_reference": {"priority_end"},
    "direct_rework_service_mode": {"reject"},
    "running_wip_mode": {"reject"},
    "auxiliary_resource_mode": {"not_modeled"},
    "shift_mode_selection": {"fixed_calendar"},
    "recovery_objective": {"checkpoint_right_endpoint"},
    "objective_policy_version": {"reviewed_2026_09_25"},
}


def resolve_v6_contract_policy(scenario: Mapping[str, Any]) -> Dict[str, str]:
    """Return the explicit v6 semantic contract or reject unsupported semantics."""
    raw = scenario.get("v6_contract_policy", {})
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise ValueError("v6_contract_policy must be a mapping")

    unknown = sorted(str(key) for key in raw if str(key) not in _DEFAULTS)
    if unknown:
        raise ValueError(
            "v6_contract_policy contains unknown field(s): " + ", ".join(unknown)
        )

    resolved: Dict[str, str] = {}
    for field, default in _DEFAULTS.items():
        value = str(raw.get(field, default)).strip()
        if value not in _ALLOWED[field]:
            allowed = ", ".join(sorted(_ALLOWED[field]))
            raise ValueError(
                f"v6_contract_policy.{field}={value!r} is not implemented; "
                f"supported value(s): {allowed}"
            )
        resolved[field] = value
    return resolved
