from __future__ import annotations

import math
from typing import Any, Dict, Mapping, Sequence


def _finite(value: Any, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field} must be finite")
    return parsed


def reporting_shift_membership(
    *,
    machine: str,
    start_sec: float,
    end_sec: float,
    scenario: Mapping[str, Any],
) -> Dict[str, Any]:
    """Map a scheduled interval to user-facing shift/reporting intervals.

    Reporting intervals are deliberately separate from effective capacity windows:
    downtime subtraction and contiguous-window merging may split/merge solver windows,
    while management still wants labels such as ``normal``, ``overlap`` or
    ``cooperation`` from the original shift definition.
    """
    start = _finite(start_sec, "start_sec")
    end = _finite(end_sec, "end_sec")
    if start < 0 or end < 0:
        raise ValueError("reporting times cannot be negative")
    if end < start:
        raise ValueError("end_sec must be >= start_sec")

    raw_map = scenario.get("reporting_shifts", scenario.get("shifts", {}))
    if not isinstance(raw_map, Mapping):
        raise ValueError("reporting_shifts must be a mapping by machine")
    raw = raw_map.get(machine, [])
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise ValueError(f"reporting_shifts[{machine!r}] must be a sequence")

    overlaps = []
    for index, interval in enumerate(raw):
        if isinstance(interval, Mapping):
            if "start_sec" not in interval or "end_sec" not in interval:
                raise ValueError("reporting shift needs start_sec and end_sec")
            shift_start = _finite(interval["start_sec"], "reporting_shift.start_sec")
            shift_end = _finite(interval["end_sec"], "reporting_shift.end_sec")
            label = str(
                interval.get(
                    "label",
                    interval.get("name", f"{machine}-shift-{index + 1}"),
                )
            )
            mode_raw = interval.get("mode")
            mode = None if mode_raw is None else str(mode_raw)
        elif isinstance(interval, (list, tuple)) and len(interval) == 2:
            shift_start = _finite(interval[0], "reporting_shift[0]")
            shift_end = _finite(interval[1], "reporting_shift[1]")
            label = f"{machine}-shift-{index + 1}"
            mode = None
        else:
            raise ValueError("invalid reporting shift interval")
        if shift_start < 0 or shift_end <= shift_start:
            raise ValueError(
                "reporting shift must satisfy 0 <= start_sec < end_sec"
            )
        overlap = max(0.0, min(end, shift_end) - max(start, shift_start))
        if overlap <= 1e-9:
            continue
        overlaps.append(
            {
                "index": index,
                "label": label,
                "mode": mode,
                "overlap_sec": overlap,
            }
        )

    overlaps.sort(key=lambda row: (-float(row["overlap_sec"]), int(row["index"])))
    primary = overlaps[0] if overlaps else None
    labels_in_time_order = [
        row["label"] for row in sorted(overlaps, key=lambda row: int(row["index"]))
    ]
    modes_in_time_order = []
    for row in sorted(overlaps, key=lambda row: int(row["index"])):
        mode = row.get("mode")
        if mode and mode not in modes_in_time_order:
            modes_in_time_order.append(mode)

    return {
        "primary_shift_label": primary["label"] if primary else None,
        "primary_shift_mode": primary.get("mode") if primary else None,
        "reporting_shift_labels": " | ".join(labels_in_time_order),
        "reporting_shift_modes": " | ".join(modes_in_time_order),
        "reporting_shift_count": len(overlaps),
        "reporting_shift_overlaps": overlaps,
    }
