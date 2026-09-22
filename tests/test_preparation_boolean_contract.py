from __future__ import annotations

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.scenario_policy import prepare_operational_scenario


def _base():
    return {
        "horizon_sec": 86400,
        "allow_unmet": True,
        "continuous_capacity_windows": True,
        "demand_by_product": {"P": 10},
        "production_utility_policy": {"enabled": False},
        "shift_extension_policy": {"enabled": False},
        "shifts": {},
    }


def test_production_utility_enabled_rejects_truthy_false_string():
    scenario = _base()
    scenario["production_utility_policy"]["enabled"] = "false"

    with pytest.raises(ValueError, match="production_utility_policy.enabled must be a boolean"):
        prepare_operational_scenario(scenario)


def test_allow_unmet_rejects_truthy_false_string_before_surplus_logic():
    scenario = _base()
    scenario["allow_unmet"] = "false"
    scenario["production_utility_policy"] = {
        "enabled": True,
        "max_production_multiplier": 1.2,
    }

    with pytest.raises(ValueError, match="allow_unmet must be a boolean"):
        prepare_operational_scenario(scenario)


def test_continuous_capacity_flag_rejects_truthy_false_string_before_normalization():
    scenario = _base()
    scenario["continuous_capacity_windows"] = "false"

    with pytest.raises(ValueError, match="continuous_capacity_windows must be a boolean"):
        prepare_operational_scenario(scenario)


def test_shift_extension_enabled_rejects_truthy_false_string_at_preparation_boundary():
    scenario = _base()
    scenario["shift_extension_policy"]["enabled"] = "false"

    with pytest.raises(ValueError, match="shift_extension_policy.enabled must be a boolean"):
        prepare_operational_scenario(scenario)


def test_falsey_non_mapping_policy_is_not_silently_coerced_to_empty_mapping():
    scenario = _base()
    scenario["production_utility_policy"] = []

    with pytest.raises(ValueError, match="production_utility_policy must be a mapping"):
        prepare_operational_scenario(scenario)


def test_falsey_non_mapping_nested_surplus_cap_is_rejected():
    scenario = _base()
    scenario["production_utility_policy"] = {
        "enabled": True,
        "max_production_multiplier": 1.2,
        "max_production_by_product": [],
    }

    with pytest.raises(
        ValueError,
        match="production_utility_policy.max_production_by_product must be a mapping",
    ):
        prepare_operational_scenario(scenario)


def test_falsey_non_mapping_priority_map_is_rejected_during_preparation():
    scenario = _base()
    scenario["product_priority"] = []

    with pytest.raises(ValueError, match="product_priority must be a mapping"):
        prepare_operational_scenario(scenario)


def test_real_false_flags_remain_disabled_and_idempotent():
    scenario = _base()
    prepared = prepare_operational_scenario(scenario)

    assert prepared["allow_unmet"] is True
    assert prepared["continuous_capacity_windows"] is True
    assert prepared["production_utility_policy"]["enabled"] is False
    assert prepared["shift_extension_policy"]["enabled"] is False
    assert prepared["demand_by_product"] == {"P": 10}

    prepared_again = prepare_operational_scenario(prepared)
    assert prepared_again["demand_by_product"] == {"P": 10}
