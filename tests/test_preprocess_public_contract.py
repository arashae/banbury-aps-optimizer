from __future__ import annotations

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.preprocess import effective_shifts, normalized_scenario


def _scenario():
    return {
        "horizon_sec": 10000,
        "continuous_capacity_windows": True,
        "shifts": {
            "A": [
                {"start_sec": 0, "end_sec": 1000},
                {"start_sec": 1000, "end_sec": 2000},
            ]
        },
        "machine_downtime": {"A": []},
        "shift_extension_policy": {"enabled": False},
        "demand_by_product": {},
        "product_priority": {},
        "due_by_product_sec": {},
        "fixed_jobs": {},
    }


def test_effective_shifts_rejects_truthy_false_continuous_flag():
    scenario = _scenario()
    scenario["continuous_capacity_windows"] = "false"

    with pytest.raises(ValueError, match="continuous_capacity_windows must be a boolean"):
        effective_shifts(scenario, "A")


def test_effective_shifts_rejects_truthy_false_extension_flag():
    scenario = _scenario()
    scenario["shift_extension_policy"]["enabled"] = "false"

    with pytest.raises(ValueError, match="shift_extension_policy.enabled must be a boolean"):
        effective_shifts(scenario, "A")


def test_effective_shifts_rejects_falsey_non_mapping_calendar():
    scenario = _scenario()
    scenario["machine_downtime"] = []

    with pytest.raises(ValueError, match="machine_downtime must be a mapping"):
        effective_shifts(scenario, "A")


def test_effective_shifts_rejects_non_list_machine_windows():
    scenario = _scenario()
    scenario["shifts"]["A"] = ({"start_sec": 0, "end_sec": 1000},)

    with pytest.raises(ValueError, match=r"shifts\['A'\] must be a list"):
        effective_shifts(scenario, "A")


def test_direct_normalization_uses_same_strict_contract():
    scenario = _scenario()
    scenario["continuous_capacity_windows"] = "false"

    with pytest.raises(ValueError, match="continuous_capacity_windows must be a boolean"):
        normalized_scenario(scenario)


def test_valid_direct_preprocessing_still_merges_touching_capacity():
    scenario = _scenario()
    assert effective_shifts(scenario, "A") == [
        {"start_sec": 0, "end_sec": 2000}
    ]

    normalized = normalized_scenario(scenario)
    assert normalized["shifts"]["A"] == [
        {"start_sec": 0, "end_sec": 2000}
    ]
