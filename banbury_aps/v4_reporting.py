from __future__ import annotations

from typing import Any, Dict, Mapping, Sequence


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
    start = float(start_sec)
    end = float(end_sec)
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
            shift_start = float(interval["start_sec"])
            shift_end = float(interval["end_sec"])
            label = str(
                interval.get(
                    "label",
                    interval.get("name", f"{machine}-shift-{index + 1}"),
                )
            )
            mode_raw = interval.get("mode")
            mode = None if mode_raw is None else str(mode_raw)
        elif isinstance(interval, (list, tuple)) and len(interval) == 2:
            shift_start = float(interval[0])
            shift_end = float(interval[1])
            label = f"{machine}-shift-{index + 1}"
            mode = None
        else:
            raise ValueError("invalid reporting shift interval")
        if shift_end <= shift_start:
            raise ValueError("reporting shift must satisfy start_sec < end_sec")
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
