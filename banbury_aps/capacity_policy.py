from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Dict, Mapping, Sequence, Tuple


def _finite_float(value: Any, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric, got {value!r}") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field} must be finite, got {value!r}")
    return parsed


def _integer_seconds(value: Any, field: str) -> int:
    parsed = _finite_float(value, field)
    rounded = round(parsed)
    if abs(parsed - rounded) > 1e-9:
        raise ValueError(f"{field} must be integer seconds, got {value!r}")
    return int(rounded)


def normalized_extension_tiers(policy: Mapping[str, Any]):
    """Return one validated shift-extension tier definition.

    Operational accounting charges the smallest tier that contains the actual
    usage. Exact MILP v5 relies on the same ordering. Requiring nondecreasing
    costs prevents the exact model from preferring a larger tier purely because
    it was configured with a cheaper cost than a smaller tier.
    """
    if not isinstance(policy, Mapping):
        raise ValueError("shift_extension_policy must be a mapping")
    raw = list(policy.get("tiers", []))
    if not raw:
        raw = [
            {"extra_sec": 0, "cost": 0.0, "label": "regular_420"},
            {"extra_sec": 1200, "cost": 1.0, "label": "overlap_440"},
            {"extra_sec": 2400, "cost": 2.0, "label": "cooperation_460"},
            {
                "extra_sec": 3600,
                "cost": 3.0,
                "label": "overlap_plus_cooperation_480",
            },
        ]

    tiers = []
    for index, raw_row in enumerate(raw):
        if not isinstance(raw_row, Mapping):
            raise ValueError(
                f"Invalid shift-extension tier at index {index}: {raw_row!r}"
            )
        row = dict(raw_row)
        extra = _integer_seconds(
            row.get("extra_sec", 0),
            f"shift_extension_policy.tiers[{index}].extra_sec",
        )
        cost = _finite_float(
            row.get("cost", 0.0),
            f"shift_extension_policy.tiers[{index}].cost",
        )
        if extra < 0:
            raise ValueError(
                "shift_extension_policy tier extra_sec cannot be negative"
            )
        if cost < 0:
            raise ValueError(
                "shift_extension_policy tier cost cannot be negative"
            )
        row["extra_sec"] = extra
        row["cost"] = cost
        row["label"] = str(row.get("label", f"tier_{extra}"))
        tiers.append(row)

    tiers.sort(key=lambda row: int(row["extra_sec"]))
    if not tiers or int(tiers[0]["extra_sec"]) != 0:
        raise ValueError(
            "shift_extension_policy must include a regular tier with extra_sec=0"
        )
    if abs(float(tiers[0]["cost"])) > 1e-12:
        raise ValueError(
            "shift_extension_policy regular tier (extra_sec=0) must have cost=0"
        )

    previous_extra = None
    previous_cost = None
    for row in tiers:
        extra = int(row["extra_sec"])
        cost = float(row["cost"])
        if previous_extra is not None and extra <= previous_extra:
            raise ValueError(
                "shift_extension_policy extra_sec values must be unique and increasing"
            )
        if previous_cost is not None and cost < previous_cost - 1e-12:
            raise ValueError(
                "shift_extension_policy costs must be nondecreasing with extra_sec"
            )
        previous_extra = extra
        previous_cost = cost
    return tiers


def _tiers(policy: Mapping[str, Any]):
    """Backward-compatible internal alias."""
    return normalized_extension_tiers(policy)


def _nominal_capacity_windows(
    scenario: Mapping[str, Any], machine: str
):
    """Return nominal shift windows with their maximum extension endpoints."""
    policy = scenario.get("shift_extension_policy", {})
    tiers = normalized_extension_tiers(policy)
    max_extra = max(int(t.get("extra_sec", 0)) for t in tiers)
    horizon = _integer_seconds(scenario.get("horizon_sec", 0), "horizon_sec")
    regular_by_machine = scenario.get("_regular_shifts") or scenario.get(
        "shifts", {}
    )
    shifts = list(regular_by_machine.get(machine, []))
    out = []
    for idx, sh in enumerate(shifts):
        start = _integer_seconds(
            sh["start_sec"], f"shifts[{machine!r}][{idx}].start_sec"
        )
        regular_end = _integer_seconds(
            sh["end_sec"], f"shifts[{machine!r}][{idx}].end_sec"
        )
        next_start = (
            _integer_seconds(
                shifts[idx + 1]["start_sec"],
                f"shifts[{machine!r}][{idx + 1}].start_sec",
            )
            if idx + 1 < len(shifts)
            else horizon
        )
        capacity_end = min(regular_end + max_extra, next_start, horizon)
        out.append(
            {
                "nominal_shift_index": idx,
                "start_sec": start,
                "regular_end_sec": regular_end,
                "capacity_end_sec": capacity_end,
            }
        )
    return out


def expand_shift_tiers(scenario: Mapping[str, Any]) -> Dict[str, Any]:
    """Expand regular shifts to the largest allowed extension tier.

    The operational objective charges the smallest tier actually used. Expansion
    is capped at the next nominal shift start and at the planning horizon.
    """
    out = deepcopy(dict(scenario))
    policy = out.get("shift_extension_policy", {}) or {}
    if not isinstance(policy, Mapping):
        raise ValueError("shift_extension_policy must be a mapping")
    if not bool(policy.get("enabled", False)):
        return out

    tiers = normalized_extension_tiers(policy)
    if "_regular_shifts" in out:
        return out

    max_extra = max(int(t.get("extra_sec", 0)) for t in tiers)
    horizon = _integer_seconds(out.get("horizon_sec", 0), "horizon_sec")
    regular = deepcopy(out.get("shifts", {}))
    out["_regular_shifts"] = regular
    expanded = {}
    for machine, shifts in regular.items():
        machine_out = []
        for idx, sh in enumerate(shifts):
            start = _integer_seconds(
                sh["start_sec"], f"shifts[{machine!r}][{idx}].start_sec"
            )
            regular_end = _integer_seconds(
                sh["end_sec"], f"shifts[{machine!r}][{idx}].end_sec"
            )
            next_start = (
                _integer_seconds(
                    shifts[idx + 1]["start_sec"],
                    f"shifts[{machine!r}][{idx + 1}].start_sec",
                )
                if idx + 1 < len(shifts)
                else horizon
            )
            end = min(regular_end + max_extra, next_start, horizon)
            machine_out.append({"start_sec": start, "end_sec": end})
        expanded[machine] = machine_out
    out["shifts"] = expanded
    return out


def overtime_tier_usage(
    schedule: Sequence[Mapping[str, Any]],
    scenario: Mapping[str, Any],
) -> Tuple[float, Dict[str, Any]]:
    """Charge the smallest configured extension tier actually reached per shift.

    Downtime subtraction can split one nominal shift into several effective windows,
    changing the solver-facing ``shift_index``. We therefore map scheduled rows back
    to nominal shifts by clock time; otherwise a post-downtime segment could be
    charged against the wrong 420/440/460/480 tier.
    """
    policy = scenario.get("shift_extension_policy", {}) or {}
    if not isinstance(policy, Mapping):
        raise ValueError("shift_extension_policy must be a mapping")
    if not bool(policy.get("enabled", False)):
        return 0.0, {
            "enabled": False,
            "used_shifts": [],
            "total_cost": 0.0,
        }

    tiers = normalized_extension_tiers(policy)
    used = []
    total_cost = 0.0
    rows_by_nominal = {}

    for row in schedule:
        machine = str(row.get("machine", ""))
        start = _finite_float(
            row.get("start_sec", 0),
            f"schedule[{row.get('job_id', '<unknown>')}].start_sec",
        )
        end = _finite_float(
            row.get("end_sec", 0),
            f"schedule[{row.get('job_id', '<unknown>')}].end_sec",
        )
        candidates = [
            window
            for window in _nominal_capacity_windows(scenario, machine)
            if start >= float(window["start_sec"]) - 1e-9
            and end <= float(window["capacity_end_sec"]) + 1e-9
        ]
        if not candidates:
            raise ValueError(
                f"Cannot map scheduled row {row.get('job_id', '<unknown>')} "
                f"on {machine} to a nominal shift for extension-tier accounting"
            )
        window = max(
            candidates,
            key=lambda item: (
                item["start_sec"],
                item["nominal_shift_index"],
            ),
        )
        key = (machine, int(window["nominal_shift_index"]))
        rows_by_nominal.setdefault(
            key, {"window": window, "rows": []}
        )["rows"].append(row)

    for (machine, idx), item in sorted(rows_by_nominal.items()):
        window = item["window"]
        rows = item["rows"]
        last_end = max(
            _finite_float(
                row.get("end_sec", 0),
                f"schedule[{row.get('job_id', '<unknown>')}].end_sec",
            )
            for row in rows
        )
        extra = max(0.0, last_end - float(window["regular_end_sec"]))
        chosen = None
        for tier in tiers:
            if extra <= float(tier.get("extra_sec", 0)) + 1e-9:
                chosen = tier
                break
        if chosen is None:
            raise ValueError(
                f"Shift-extension usage on {machine} nominal shift {idx} exceeds "
                f"the configured maximum tier: extra={extra:.3f}s"
            )
        cost = float(chosen.get("cost", 0.0))
        total_cost += cost
        effective_indices = set()
        for row in rows:
            if row.get("shift_index") is None:
                continue
            try:
                effective_indices.add(int(row["shift_index"]))
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(
                    f"Invalid shift_index for scheduled row "
                    f"{row.get('job_id', '<unknown>')}: {row.get('shift_index')!r}"
                ) from exc
        used.append(
            {
                "machine": machine,
                "nominal_shift_index": idx,
                "effective_shift_indices": sorted(effective_indices),
                "extra_sec_used": round(extra, 3),
                "tier_extra_sec": int(chosen.get("extra_sec", 0)),
                "tier_label": str(chosen.get("label", "")),
                "tier_cost": cost,
            }
        )

    return total_cost, {
        "enabled": True,
        "used_shifts": used,
        "total_cost": total_cost,
    }
