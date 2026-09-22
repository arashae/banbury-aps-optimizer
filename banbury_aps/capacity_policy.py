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


def _positive_horizon(scenario: Mapping[str, Any]) -> int:
    horizon = _integer_seconds(scenario.get("horizon_sec", 0), "horizon_sec")
    if horizon <= 0:
        raise ValueError("horizon_sec must be a positive integer when shift extension is enabled")
    return horizon


def _extension_enabled(policy: Mapping[str, Any]) -> bool:
    value = policy.get("enabled", False)
    if not isinstance(value, bool):
        raise ValueError("shift_extension_policy.enabled must be a boolean")
    return value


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


def _regular_shift_mapping(scenario: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return the authoritative regular calendar without truthiness fallbacks."""
    raw = (
        scenario.get("_regular_shifts")
        if "_regular_shifts" in scenario
        else scenario.get("shifts", {})
    )
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        field = "_regular_shifts" if "_regular_shifts" in scenario else "shifts"
        raise ValueError(f"{field} must be a mapping")
    return raw


def _validated_nominal_shifts(
    scenario: Mapping[str, Any], machine: str
) -> list[dict[str, int]]:
    """Return chronological, non-overlapping nominal shifts.

    Extension expansion is executed before the ordinary public preflight. Therefore
    the capacity layer must validate the *regular* calendar before it derives a
    ``next_start`` endpoint. Otherwise an unsorted or malformed input list could be
    transformed into apparently valid expanded windows and change capacity silently.
    """
    horizon = _positive_horizon(scenario)
    regular_by_machine = _regular_shift_mapping(scenario)
    raw_for_machine = regular_by_machine.get(machine, [])
    if raw_for_machine is None:
        raw_for_machine = []
    if not isinstance(raw_for_machine, Sequence) or isinstance(
        raw_for_machine, (str, bytes)
    ):
        raise ValueError(f"shifts[{machine!r}] must be a list of intervals")
    raw_shifts = list(raw_for_machine)
    shifts: list[dict[str, int]] = []
    previous_start = None
    previous_end = None

    for idx, raw in enumerate(raw_shifts):
        if not isinstance(raw, Mapping):
            raise ValueError(
                f"shifts[{machine!r}][{idx}] must be a mapping, got {raw!r}"
            )
        start = _integer_seconds(
            raw.get("start_sec"), f"shifts[{machine!r}][{idx}].start_sec"
        )
        end = _integer_seconds(
            raw.get("end_sec"), f"shifts[{machine!r}][{idx}].end_sec"
        )
        if start < 0 or end <= start:
            raise ValueError(
                f"shifts[{machine!r}][{idx}] must satisfy 0 <= start_sec < end_sec"
            )
        if end > horizon:
            raise ValueError(
                f"shifts[{machine!r}][{idx}] ends after horizon_sec={horizon}"
            )
        if previous_start is not None and start < previous_start:
            raise ValueError(
                f"shifts[{machine!r}] must be ordered chronologically by start_sec"
            )
        if previous_end is not None and start < previous_end:
            raise ValueError(
                f"shifts[{machine!r}] nominal windows may not overlap"
            )
        shifts.append({"start_sec": start, "end_sec": end})
        previous_start = start
        previous_end = end

    return shifts


def _nominal_capacity_windows(
    scenario: Mapping[str, Any], machine: str
):
    """Return nominal shift windows with their maximum extension endpoints."""
    policy = scenario.get("shift_extension_policy", {})
    if not isinstance(policy, Mapping):
        raise ValueError("shift_extension_policy must be a mapping")
    if not _extension_enabled(policy):
        return []
    tiers = normalized_extension_tiers(policy)
    max_extra = max(int(t.get("extra_sec", 0)) for t in tiers)
    horizon = _positive_horizon(scenario)
    shifts = _validated_nominal_shifts(scenario, machine)
    out = []
    for idx, sh in enumerate(shifts):
        start = int(sh["start_sec"])
        regular_end = int(sh["end_sec"])
        next_start = (
            int(shifts[idx + 1]["start_sec"])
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
    is capped at the next nominal shift start and at the planning horizon. Regular
    shifts are validated here because expansion happens before the normal public
    input-preflight layer.
    """
    out = deepcopy(dict(scenario))
    policy = out.get("shift_extension_policy", {}) or {}
    if not isinstance(policy, Mapping):
        raise ValueError("shift_extension_policy must be a mapping")
    if not _extension_enabled(policy):
        return out

    tiers = normalized_extension_tiers(policy)
    horizon = _positive_horizon(out)
    if "_regular_shifts" in out:
        # Idempotent preparation still re-validates the stored regular calendar so
        # a caller cannot mutate internal prepared state and bypass the contract.
        regular = _regular_shift_mapping(out)
        for machine in regular:
            _validated_nominal_shifts(out, str(machine))
        return out

    max_extra = max(int(t.get("extra_sec", 0)) for t in tiers)
    regular_raw = deepcopy(out.get("shifts", {}))
    if not isinstance(regular_raw, Mapping):
        raise ValueError("shifts must be a mapping")
    out["_regular_shifts"] = regular_raw
    expanded = {}
    for machine in regular_raw:
        shifts = _validated_nominal_shifts(out, str(machine))
        machine_out = []
        for idx, sh in enumerate(shifts):
            start = int(sh["start_sec"])
            regular_end = int(sh["end_sec"])
            next_start = (
                int(shifts[idx + 1]["start_sec"])
                if idx + 1 < len(shifts)
                else horizon
            )
            end = min(regular_end + max_extra, next_start, horizon)
            machine_out.append({"start_sec": start, "end_sec": end})
        expanded[str(machine)] = machine_out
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
    if not _extension_enabled(policy):
        return 0.0, {
            "enabled": False,
            "used_shifts": [],
            "total_cost": 0.0,
        }

    tiers = normalized_extension_tiers(policy)
    _positive_horizon(scenario)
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
