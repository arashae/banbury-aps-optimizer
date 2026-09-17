from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Mapping, Sequence, Tuple


def _tiers(policy: Mapping[str, Any]):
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
    return sorted(raw, key=lambda x: int(x.get("extra_sec", 0)))


def _nominal_capacity_windows(
    scenario: Mapping[str, Any], machine: str
):
    """Return nominal shift windows with their maximum extension endpoints.

    Schedule rows may carry an *effective* shift index after downtime subtraction.
    Therefore overtime accounting must map rows by clock time back to the nominal
    shift rather than assuming those indexes are identical.
    """
    policy = scenario.get("shift_extension_policy", {})
    tiers = _tiers(policy)
    max_extra = max(int(t.get("extra_sec", 0)) for t in tiers)
    horizon = int(scenario.get("horizon_sec", 0))
    regular_by_machine = scenario.get("_regular_shifts") or scenario.get("shifts", {})
    shifts = list(regular_by_machine.get(machine, []))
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
    is capped at the next nominal shift start and at the planning horizon.
    """
    out = deepcopy(dict(scenario))
    policy = out.get("shift_extension_policy", {})
    if not bool(policy.get("enabled", False)) or "_regular_shifts" in out:
        return out

    tiers = _tiers(policy)
    max_extra = max(int(t.get("extra_sec", 0)) for t in tiers)
    horizon = int(out.get("horizon_sec", 0))
    regular = deepcopy(out.get("shifts", {}))
    out["_regular_shifts"] = regular
    expanded = {}
    for machine, shifts in regular.items():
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
        expanded[machine] = machine_out
    out["shifts"] = expanded
    return out


def overtime_tier_usage(
    schedule: Sequence[Mapping[str, Any]],
    scenario: Mapping[str, Any],
) -> Tuple[float, Dict[str, Any]]:
    """Charge the smallest configured extension tier actually reached per nominal shift.

    Downtime subtraction can split one nominal shift into several effective windows,
    changing the solver-facing ``shift_index``. We therefore map scheduled rows back
    to nominal shifts by clock time; otherwise a post-downtime segment could be
    charged against the wrong 420/440/460/480 tier.
    """
    policy = scenario.get("shift_extension_policy", {})
    if not bool(policy.get("enabled", False)):
        return 0.0, {"enabled": False, "used_shifts": [], "total_cost": 0.0}

    tiers = _tiers(policy)
    used = []
    total_cost = 0.0
    rows_by_nominal = {}

    for row in schedule:
        machine = str(row.get("machine", ""))
        start = float(row.get("start_sec", 0) or 0)
        end = float(row.get("end_sec", 0) or 0)
        candidates = [
            win
            for win in _nominal_capacity_windows(scenario, machine)
            if start >= float(win["start_sec"]) - 1e-9
            and end <= float(win["capacity_end_sec"]) + 1e-9
        ]
        if not candidates:
            raise ValueError(
                f"Cannot map scheduled row {row.get('job_id', '<unknown>')} on {machine} "
                "to a nominal shift for extension-tier accounting"
            )
        # At a boundary, prefer the latest nominal shift whose start is <= row start.
        win = max(candidates, key=lambda x: (x["start_sec"], x["nominal_shift_index"]))
        key = (machine, int(win["nominal_shift_index"]))
        rows_by_nominal.setdefault(key, {"window": win, "rows": []})["rows"].append(row)

    for (machine, idx), item in sorted(rows_by_nominal.items()):
        win = item["window"]
        rows = item["rows"]
        last_end = max(float(r.get("end_sec", 0) or 0) for r in rows)
        extra = max(0.0, last_end - float(win["regular_end_sec"]))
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
        used.append(
            {
                "machine": machine,
                "nominal_shift_index": idx,
                "effective_shift_indices": sorted(
                    {
                        int(r.get("shift_index", -1))
                        for r in rows
                        if r.get("shift_index") is not None
                    }
                ),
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
