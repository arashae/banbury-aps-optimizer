from __future__ import annotations

import math
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.preprocess import effective_shifts, normalized_scenario


def _scenario():
    return {
        "horizon_sec": 10000,
        "default_due_sec": 10000,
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
        "baseline_schedule": {},
        "freeze_until_sec": None,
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


def test_fractional_shift_time_is_rejected_instead_of_truncated():
    scenario = _scenario()
    scenario["shifts"]["A"][0]["end_sec"] = 1000.75
    with pytest.raises(ValueError, match="must be integer seconds"):
        normalized_scenario(scenario)


def test_fractional_downtime_time_is_rejected_instead_of_truncated():
    scenario = _scenario()
    scenario["machine_downtime"]["A"] = [
        {"start_sec": 100.5, "end_sec": 200}
    ]
    with pytest.raises(ValueError, match="must be integer seconds"):
        normalized_scenario(scenario)


def test_nonfinite_calendar_time_is_rejected_before_normalized_calendar_replaces_raw_input():
    scenario = _scenario()
    scenario["shifts"]["A"][0]["end_sec"] = math.inf
    with pytest.raises(ValueError, match="must be a finite number"):
        normalized_scenario(scenario)


def test_direct_normalization_uses_same_strict_contract():
    scenario = _scenario()
    scenario["continuous_capacity_windows"] = "false"
    with pytest.raises(ValueError, match="continuous_capacity_windows must be a boolean"):
        normalized_scenario(scenario)


def test_direct_normalization_rejects_non_mapping_demand():
    scenario = _scenario()
    scenario["demand_by_product"] = []
    with pytest.raises(ValueError, match="demand_by_product must be a mapping"):
        normalized_scenario(scenario)


def test_priority_and_due_maps_are_validated_even_for_single_product():
    scenario = _scenario()
    scenario["demand_by_product"] = {"P": 1}
    scenario["product_priority"] = {"P": math.nan}
    with pytest.raises(ValueError, match="product_priority\['P'\] must be a finite number"):
        normalized_scenario(scenario)

    scenario = _scenario()
    scenario["demand_by_product"] = {"P": 1}
    scenario["due_by_product_sec"] = {"P": 10.5}
    with pytest.raises(ValueError, match="must be integer seconds"):
        normalized_scenario(scenario)


def test_direct_normalization_rejects_nonfinite_freeze_before_materializing_fixed_jobs():
    scenario = _scenario()
    scenario["freeze_until_sec"] = math.nan
    scenario["baseline_schedule"] = {
        "J1": {"job_id": "J1", "machine": "A", "start_sec": 100}
    }
    with pytest.raises(ValueError, match="freeze_until_sec must be a finite number"):
        normalized_scenario(scenario)


def test_direct_normalization_rejects_nonpositive_horizon_when_freeze_is_active():
    scenario = _scenario()
    scenario["horizon_sec"] = 0
    scenario["freeze_until_sec"] = 100
    with pytest.raises(ValueError, match="horizon_sec must be positive"):
        normalized_scenario(scenario)


def test_direct_normalization_rejects_freeze_beyond_horizon():
    scenario = _scenario()
    scenario["freeze_until_sec"] = 11000
    with pytest.raises(ValueError, match="freeze_until_sec cannot exceed horizon_sec"):
        normalized_scenario(scenario)


def test_direct_normalization_rejects_falsey_malformed_baseline():
    scenario = _scenario()
    scenario["baseline_schedule"] = ""
    scenario["freeze_until_sec"] = 100
    with pytest.raises(ValueError, match="baseline_schedule must be a mapping or list"):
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
