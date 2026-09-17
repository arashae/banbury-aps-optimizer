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
    """Charge the smallest configured extension tier actually reached per shift."""
    policy = scenario.get("shift_extension_policy", {})
    if not bool(policy.get("enabled", False)):
        return 0.0, {"enabled": False, "used_shifts": [], "total_cost": 0.0}

    tiers = _tiers(policy)
    regular = scenario.get("_regular_shifts") or scenario.get("shifts", {})
    used = []
    total_cost = 0.0
    for machine, shifts in regular.items():
        for idx, sh in enumerate(shifts):
            rows = [
                r
                for r in schedule
                if str(r.get("machine")) == str(machine)
                and int(r.get("shift_index", -1)) == idx
            ]
            if not rows:
                continue
            last_end = max(float(r.get("end_sec", 0)) for r in rows)
            extra = max(0.0, last_end - float(sh["end_sec"]))
            chosen = tiers[-1]
            for tier in tiers:
                if extra <= float(tier.get("extra_sec", 0)) + 1e-9:
                    chosen = tier
                    break
            cost = float(chosen.get("cost", 0.0))
            total_cost += cost
            used.append(
                {
                    "machine": machine,
                    "shift_index": idx,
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
