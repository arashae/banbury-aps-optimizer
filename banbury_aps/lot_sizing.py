from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Dict, List, Tuple


def _positive_int(value: Any, field: str) -> int:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a positive integer, got {value!r}") from exc
    if not math.isfinite(parsed) or abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{field} must be a positive integer, got {value!r}")
    out = int(round(parsed))
    if out <= 0:
        raise ValueError(f"{field} must be a positive integer, got {value!r}")
    return out


def _mapping(value: Any, field: str) -> Dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be a mapping")
    return dict(value)


def lot_size_bounds(
    compound: str,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    hard_max: int,
) -> Tuple[int, int, bool]:
    """Resolve the active [min,max] batch bounds for one generated job.

    The plant hard maximum (including current calendar fit) always remains binding.
    Optional plant defaults can live under ``rules.lot_sizing_policy`` and a scenario
    may override them with ``scenario.lot_sizing_policy``. Per-compound dictionaries
    are merged field-by-field so a scenario can override only one side of the bound.
    """
    hard_max = _positive_int(hard_max, f"hard maximum for {compound}")
    rules = _mapping(plant.get("rules", {}), "plant.rules")
    base = _mapping(rules.get("lot_sizing_policy", {}), "rules.lot_sizing_policy")
    override = _mapping(
        scenario.get("lot_sizing_policy", {}), "scenario.lot_sizing_policy"
    )

    enabled = bool(override.get("enabled", base.get("enabled", True)))
    if not enabled:
        return 1, hard_max, False

    base_by = _mapping(base.get("by_compound", {}), "rules.lot_sizing_policy.by_compound")
    override_by = _mapping(
        override.get("by_compound", {}), "scenario.lot_sizing_policy.by_compound"
    )
    base_comp = _mapping(
        base_by.get(compound, {}),
        f"rules.lot_sizing_policy.by_compound[{compound!r}]",
    )
    override_comp = _mapping(
        override_by.get(compound, {}),
        f"scenario.lot_sizing_policy.by_compound[{compound!r}]",
    )
    compound_policy = {**base_comp, **override_comp}

    raw_min = compound_policy.get(
        "min_batches_per_job",
        override.get(
            "default_min_batches_per_job",
            base.get("default_min_batches_per_job", 1),
        ),
    )
    min_batches = _positive_int(
        raw_min, f"lot_sizing_policy min_batches_per_job for {compound}"
    )

    raw_max = compound_policy.get(
        "max_batches_per_job",
        override.get(
            "default_max_batches_per_job",
            base.get("default_max_batches_per_job"),
        ),
    )
    configured_max = (
        hard_max
        if raw_max is None
        else _positive_int(
            raw_max, f"lot_sizing_policy max_batches_per_job for {compound}"
        )
    )
    max_batches = min(hard_max, configured_max)
    if min_batches > max_batches:
        raise ValueError(
            f"lot_sizing_policy for {compound} has min_batches_per_job={min_batches} "
            f"above the effective maximum {max_batches} (configured/calendar hard max)"
        )
    return min_batches, max_batches, True


def adaptive_split_qty(
    total: int,
    compound: str,
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    hard_max: int,
) -> List[int]:
    """Solve the bounded integer lot-sizing subproblem exactly.

    Primary objective: use the minimum feasible number of jobs. Secondary tie-break:
    front-load earlier jobs while keeping enough quantity for every remaining job to
    satisfy the configured minimum. This keeps the legacy split when min=1 while
    eliminating undersized remainders such as 10,10,2 under a [5,10] policy.

    The returned quantities satisfy exactly::

        sum(q_j) = total
        min_batches <= q_j <= max_batches

    or a clear error is raised when no exact integer partition exists.
    """
    total = int(total)
    if total <= 0:
        return []

    min_batches, max_batches, enabled = lot_size_bounds(
        compound, plant, scenario, hard_max
    )
    if not enabled:
        out: List[int] = []
        remaining = total
        while remaining > 0:
            quantity = min(max_batches, remaining)
            out.append(quantity)
            remaining -= quantity
        return out

    min_jobs = int(math.ceil(total / max_batches))
    max_jobs = total // min_batches
    if min_jobs > max_jobs:
        raise ValueError(
            f"lot_sizing_policy cannot partition {total} batches of {compound} "
            f"into jobs with {min_batches} <= batches/job <= {max_batches}"
        )

    jobs = min_jobs
    remaining = total
    out: List[int] = []
    for index in range(jobs):
        slots_after = jobs - index - 1
        max_here = min(max_batches, remaining - slots_after * min_batches)
        if max_here < min_batches:
            raise ValueError(
                f"Internal lot-sizing failure for {compound}: remaining={remaining}, "
                f"slots={jobs - index}, bounds=[{min_batches},{max_batches}]"
            )
        out.append(int(max_here))
        remaining -= int(max_here)

    if remaining != 0 or sum(out) != total:
        raise ValueError(f"Internal lot-sizing accounting failure for {compound}")
    return out
