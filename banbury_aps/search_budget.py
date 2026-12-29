from __future__ import annotations

import math
import time
from typing import Any, Mapping, MutableMapping


_INTERNAL_DEADLINE_KEY = "_search_deadline_perf_counter"


def resolve_search_deadline(
    scenario: Mapping[str, Any],
    *,
    started_perf: float | None = None,
) -> float | None:
    """Resolve one process-local monotonic search deadline.

    A parent portfolio may inject an absolute ``perf_counter`` deadline through the
    internal key. Otherwise a standalone search derives its own deadline from
    ``solver_time_limit_sec``. ``None`` means no search deadline was configured.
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


def budget_snapshot(
    deadline: float | None,
    *,
    started_perf: float,
) -> dict[str, Any]:
    now = time.perf_counter()
    return {
        "deadline_configured": deadline is not None,
        "elapsed_seconds": max(0.0, now - float(started_perf)),
        "deadline_reached": bool(deadline is not None and now >= deadline),
        "remaining_seconds": (
            None if deadline is None else max(0.0, float(deadline) - now)
        ),
        "atomic_overrun_seconds": (
            0.0 if deadline is None else max(0.0, now - float(deadline))
        ),
        "semantics": (
            "no new atomic candidate/evaluation is admitted after the monotonic "
            "deadline; an evaluation already in progress is allowed to finish"
        ),
    }


def inject_search_deadline(
    target: MutableMapping[str, Any], deadline: float | None
) -> None:
    """Attach/remove the internal parent deadline on a copied scenario."""
    if deadline is None:
        target.pop(_INTERNAL_DEADLINE_KEY, None)
    else:
        target[_INTERNAL_DEADLINE_KEY] = float(deadline)
