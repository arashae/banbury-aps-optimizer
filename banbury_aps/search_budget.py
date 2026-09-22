from __future__ import annotations

import math
import time
from typing import Any, Mapping


_INTERNAL_DEADLINE_KEY = "_search_deadline_perf_counter"


def resolve_search_deadline(
    scenario: Mapping[str, Any],
    *,
    started_perf: float | None = None,
) -> float | None:
    """Resolve one process-local monotonic search deadline.

    A parent portfolio may inject an absolute ``perf_counter`` deadline through the
    internal key. Otherwise a solver/search entry point derives a deadline from its
    own start time plus ``solver_time_limit_sec``. Returning ``None`` means no search
    deadline was configured.
    """
    if _INTERNAL_DEADLINE_KEY in scenario:
        raw = scenario.get(_INTERNAL_DEADLINE_KEY)
        try:
            deadline = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"{_INTERNAL_DEADLINE_KEY} must be a finite monotonic timestamp"
            ) from exc
        if not math.isfinite(deadline):
            raise ValueError(
                f"{_INTERNAL_DEADLINE_KEY} must be a finite monotonic timestamp"
            )
        return deadline

    raw_limit = scenario.get("solver_time_limit_sec")
    if raw_limit is None:
        return None
    try:
        limit = float(raw_limit)
    except (TypeError, ValueError) as exc:
        raise ValueError("solver_time_limit_sec must be a positive finite number") from exc
    if not math.isfinite(limit) or limit <= 0:
        raise ValueError("solver_time_limit_sec must be a positive finite number")
    start = time.perf_counter() if started_perf is None else float(started_perf)
    return start + limit


def deadline_reached(deadline: float | None) -> bool:
    return deadline is not None and time.perf_counter() >= deadline


def remaining_search_seconds(deadline: float | None) -> float | None:
    if deadline is None:
        return None
    return max(0.0, float(deadline) - time.perf_counter())


def inject_search_deadline(target: dict[str, Any], deadline: float | None) -> None:
    """Attach a shared parent deadline without exposing it as public configuration."""
    if deadline is None:
        target.pop(_INTERNAL_DEADLINE_KEY, None)
    else:
        target[_INTERNAL_DEADLINE_KEY] = float(deadline)
