from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Dict, List

from .core import lot_limit
from .lot_sizing import lot_size_bounds


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed) or abs(parsed - round(parsed)) > 1e-9:
        return None
    out = int(round(parsed))
    return out if out > 0 else None


def _policy_errors(
    raw: Any,
    *,
    field: str,
    compounds: set[str],
) -> List[Dict[str, Any]]:
    errors: List[Dict[str, Any]] = []
    if raw is None:
        return errors
    if not isinstance(raw, Mapping):
        return [
            {
                "rule": "lot_sizing_policy_structure",
                "detail": f"{field} must be a mapping",
                "field": field,
                "value": raw,
            }
        ]

    policy = dict(raw)
    if "enabled" in policy and not isinstance(policy["enabled"], bool):
        errors.append(
            {
                "rule": "lot_sizing_policy_enabled",
                "detail": f"{field}.enabled must be a boolean",
                "field": f"{field}.enabled",
                "value": policy["enabled"],
            }
        )

    for key in ("default_min_batches_per_job", "default_max_batches_per_job"):
        if key not in policy or policy[key] is None:
            continue
        if _positive_int(policy[key]) is None:
            errors.append(
                {
                    "rule": "lot_sizing_policy_bound",
                    "detail": f"{field}.{key} must be a positive integer or null",
                    "field": f"{field}.{key}",
                    "value": policy[key],
                }
            )

    by_compound = policy.get("by_compound", {})
    if by_compound is None:
        by_compound = {}
    if not isinstance(by_compound, Mapping):
        errors.append(
            {
                "rule": "lot_sizing_policy_structure",
                "detail": f"{field}.by_compound must be a mapping",
                "field": f"{field}.by_compound",
                "value": by_compound,
            }
        )
        return errors

    for compound, spec in by_compound.items():
        compound = str(compound)
        if compound not in compounds:
            errors.append(
                {
                    "rule": "lot_sizing_policy_compound",
                    "detail": f"{field}.by_compound references an unknown compound",
                    "field": f"{field}.by_compound",
                    "compound": compound,
                }
            )
        if not isinstance(spec, Mapping):
            errors.append(
                {
                    "rule": "lot_sizing_policy_structure",
                    "detail": (
                        f"{field}.by_compound[{compound!r}] must be a mapping"
                    ),
                    "field": f"{field}.by_compound[{compound!r}]",
                    "value": spec,
                }
            )
            continue
        for key in ("min_batches_per_job", "max_batches_per_job"):
            if key not in spec or spec[key] is None:
                continue
            if _positive_int(spec[key]) is None:
                errors.append(
                    {
                        "rule": "lot_sizing_policy_bound",
                        "detail": (
                            f"{field}.by_compound[{compound!r}].{key} must be "
                            "a positive integer or null"
                        ),
                        "field": f"{field}.by_compound[{compound!r}].{key}",
                        "compound": compound,
                        "value": spec[key],
                    }
                )

    return errors


def validate_lot_sizing_policy(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Validate lot-sizing policy structure before job generation.

    ``lot_sizing.py`` remains the authoritative resolver of effective bounds. This
    function moves malformed-policy detection to public preflight and adds strict
    checks that Python truthiness must not turn values such as ``"false"`` into an
    enabled policy accidentally.
    """
    compound_map = plant.get("compounds", {}) if isinstance(plant, Mapping) else {}
    compounds = set(map(str, compound_map)) if isinstance(compound_map, Mapping) else set()
    rules = plant.get("rules", {}) if isinstance(plant, Mapping) else {}
    rules = rules if isinstance(rules, Mapping) else {}

    errors = _policy_errors(
        rules.get("lot_sizing_policy"),
        field="rules.lot_sizing_policy",
        compounds=compounds,
    )
    errors.extend(
        _policy_errors(
            scenario.get("lot_sizing_policy") if isinstance(scenario, Mapping) else None,
            field="scenario.lot_sizing_policy",
            compounds=compounds,
        )
    )
    if errors:
        return errors

    # After structural checks, resolve the merged plant+scenario policy for every
    # referenced compound. This catches cross-layer combinations such as a scenario
    # minimum above the plant/scenario configured maximum before model construction.
    referenced: set[str] = set()
    for source in (
        rules.get("lot_sizing_policy", {}) or {},
        scenario.get("lot_sizing_policy", {}) or {},
    ):
        by_compound = source.get("by_compound", {}) if isinstance(source, Mapping) else {}
        if isinstance(by_compound, Mapping):
            referenced.update(map(str, by_compound))

    # Defaults apply to all compounds, so check all known compounds when either
    # layer configures a default bound or enables/disables the policy explicitly.
    has_defaults = any(
        isinstance(source, Mapping)
        and any(
            key in source
            for key in (
                "enabled",
                "default_min_batches_per_job",
                "default_max_batches_per_job",
            )
        )
        for source in (
            rules.get("lot_sizing_policy", {}) or {},
            scenario.get("lot_sizing_policy", {}) or {},
        )
    )
    if has_defaults:
        referenced.update(compounds)

    for compound in sorted(referenced & compounds):
        # Use a very large technical ceiling here so preflight validates the merged
        # policy interval itself without pretending to solve calendar feasibility.
        try:
            lot_size_bounds(
                compound,
                dict(plant),
                dict(scenario),
                hard_max=10**9,
            )
        except (TypeError, ValueError) as exc:
            errors.append(
                {
                    "rule": "lot_sizing_policy_bounds",
                    "detail": str(exc),
                    "compound": compound,
                }
            )

    return errors


def assert_valid_lot_sizing_policy(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> None:
    errors = validate_lot_sizing_policy(plant, scenario)
    if not errors:
        return
    preview = "; ".join(
        f"{row['rule']}: {row['detail']}" for row in errors[:5]
    )
    if len(errors) > 5:
        preview += f"; +{len(errors) - 5} more"
    raise ValueError(
        f"Invalid lot_sizing_policy ({len(errors)} error(s)): {preview}"
    )


def validate_result_lot_bounds(
    result: Any,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Independently audit emitted scheduled/unscheduled lot quantities.

    The canonical validator already checks output identity against regenerated jobs.
    This explicit rule makes the min/max lot contract visible in validation output
    and protects future variable-lot implementations where output quantities will no
    longer be predetermined by generation.
    """
    errors: List[Dict[str, Any]] = []
    rows: List[tuple[str, Mapping[str, Any]]] = []
    for kind, raw_rows in (
        ("scheduled", getattr(result, "schedule", []) or []),
        ("unscheduled", getattr(result, "unscheduled", []) or []),
    ):
        if not isinstance(raw_rows, Sequence) or isinstance(raw_rows, (str, bytes)):
            continue
        for row in raw_rows:
            if isinstance(row, Mapping):
                rows.append((kind, row))

    for kind, row in rows:
        compound = str(row.get("compound", ""))
        if compound not in plant.get("compounds", {}):
            continue
        raw_qty = row.get("qty_batches", row.get("qty"))
        qty = _positive_int(raw_qty)
        if qty is None:
            # The canonical validator owns malformed/non-integer quantity errors.
            continue
        try:
            hard_max = lot_limit(compound, plant, scenario)
            minimum, maximum, enabled = lot_size_bounds(
                compound,
                plant,
                scenario,
                hard_max=hard_max,
            )
        except (TypeError, ValueError):
            # Input preflight owns malformed policy errors.
            continue
        if not enabled:
            minimum = 1
        if qty < minimum or qty > maximum:
            errors.append(
                {
                    "rule": "lot_sizing_bounds",
                    "detail": "output lot quantity violates active min/max policy",
                    "row_kind": kind,
                    "job_id": str(row.get("job_id", "")),
                    "compound": compound,
                    "qty": qty,
                    "minimum": minimum,
                    "maximum": maximum,
                }
            )
    return errors


def augment_validation_with_lot_bounds(
    report: Dict[str, Any],
    result: Any,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> Dict[str, Any]:
    """Append explicit lot-bound violations to a canonical validation report."""
    out = dict(report)
    current_errors = list(out.get("errors", []))
    current_errors.extend(validate_result_lot_bounds(result, plant, scenario))
    out["errors"] = current_errors
    out["error_count"] = len(current_errors)
    out["valid"] = not current_errors
    return out
