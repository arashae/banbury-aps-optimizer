from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def assert_solver_rule_scope_supported(plant: Mapping[str, Any]) -> None:
    """Reject configured rule scopes that are not consumed consistently yet.

    ``weighing_policy_machines`` was added to input validation before every solver
    and policy-audit path actually honored it. Silently accepting such a field is
    dangerous: a user could believe the Heavy/Master-2 rule is A-only while exact
    v5 still evaluates the state on every mixer path.

    Until scoped support is implemented end-to-end, omitting the field preserves
    the current historical implementation. An explicitly configured restricted
    scope fails fast instead of being a no-op. Supplying the complete machine set
    is accepted because it is equivalent to the current implementation.
    """
    rules = plant.get("rules", {}) if isinstance(plant, Mapping) else {}
    if not isinstance(rules, Mapping) or "weighing_policy_machines" not in rules:
        return

    raw = rules.get("weighing_policy_machines")
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        # Structural validation belongs to preflight. Keep this helper safe for
        # direct callers as well.
        raise ValueError("rules.weighing_policy_machines must be a machine list")

    machines_raw = plant.get("machines", {}) if isinstance(plant, Mapping) else {}
    all_machines = set(map(str, machines_raw)) if isinstance(machines_raw, Mapping) else set()
    requested = {str(machine) for machine in raw}

    if requested == all_machines:
        return

    raise ValueError(
        "rules.weighing_policy_machines is not yet implemented consistently "
        "across exact v5, heuristic search and the independent policy audit. "
        "A restricted scope would currently be a silent semantic mismatch, so "
        "public solver entry points reject it. Omit the field to preserve the "
        "current implementation until plant scope is confirmed and native scoped "
        "support is completed."
    )
