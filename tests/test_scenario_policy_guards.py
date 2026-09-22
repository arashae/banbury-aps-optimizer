from pathlib import Path
import math
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.scenario_policy import prepare_operational_scenario


def _surplus_scenario():
    return {
        "horizon_sec": 86400,
        "allow_unmet": True,
        "shifts": {},
        "demand_by_product": {"P": 10},
        "product_priority": {},
        "due_by_product_sec": {},
        "production_utility_policy": {
            "enabled": True,
            "max_production_multiplier": 1.5,
            "target_surplus_by_product": {"P": 2},
        },
        "shift_extension_policy": {"enabled": False},
    }


def test_surplus_policy_fails_fast_when_expanded_lots_would_become_mandatory():
    scenario = _surplus_scenario()
    scenario["allow_unmet"] = False
    with pytest.raises(ValueError, match="requires allow_unmet=true"):
        prepare_operational_scenario(scenario)


def test_surplus_policy_validates_marginal_utility_order():
    scenario = _surplus_scenario()
    scenario["production_utility_policy"].update(
        {
            "surplus_to_target_value": 0.05,
            "surplus_beyond_target_value": 0.25,
        }
    )
    with pytest.raises(ValueError, match="surplus_to_target_value"):
        prepare_operational_scenario(scenario)


def test_explicit_max_production_is_a_hard_cap_not_a_target_hint():
    scenario = _surplus_scenario()
    scenario["production_utility_policy"].update(
        {
            "max_production_by_product": {"P": 12},
            "target_surplus_by_product": {"P": 2},
        }
    )
    prepared = prepare_operational_scenario(scenario)
    assert prepared["_service_demand_by_product"] == {"P": 10}
    assert prepared["demand_by_product"] == {"P": 12}


def test_surplus_target_cannot_silently_expand_past_production_cap():
    scenario = _surplus_scenario()
    scenario["production_utility_policy"].update(
        {
            "max_production_by_product": {"P": 12},
            "target_surplus_by_product": {"P": 3},
        }
    )
    with pytest.raises(ValueError, match="exceeds the configured production cap"):
        prepare_operational_scenario(scenario)


def test_production_cap_cannot_be_below_promised_demand():
    scenario = _surplus_scenario()
    scenario["production_utility_policy"].update(
        {
            "max_production_by_product": {"P": 9},
            "target_surplus_by_product": {"P": 0},
        }
    )
    with pytest.raises(ValueError, match="cannot be below service demand"):
        prepare_operational_scenario(scenario)


def test_surplus_policy_rejects_unknown_product_keys():
    scenario = _surplus_scenario()
    scenario["production_utility_policy"]["target_surplus_by_product"] = {
        "TYPO": 1
    }
    with pytest.raises(ValueError, match="absent from demand_by_product"):
        prepare_operational_scenario(scenario)


def test_positive_stock_building_for_zero_demand_fails_fast():
    scenario = _surplus_scenario()
    scenario["demand_by_product"] = {"P": 0}
    scenario["production_utility_policy"].update(
        {
            "max_production_by_product": {"P": 5},
            "target_surplus_by_product": {"P": 2},
        }
    )
    with pytest.raises(ValueError, match="zero-demand stock-building"):
        prepare_operational_scenario(scenario)


def test_disabled_production_utility_has_exactly_zero_marginal_values():
    scenario = {
        "horizon_sec": 86400,
        "allow_unmet": True,
        "shifts": {},
        "demand_by_product": {"P": 10},
        "production_utility_policy": {
            "enabled": False,
            "surplus_to_target_value": 99.0,
            "surplus_beyond_target_value": 98.0,
        },
        "shift_extension_policy": {"enabled": False},
    }
    prepared = prepare_operational_scenario(scenario)
    policy = prepared["production_utility_policy"]
    assert policy["enabled"] is False
    assert policy["surplus_to_target_value"] == 0.0
    assert policy["surplus_beyond_target_value"] == 0.0
    assert prepared["demand_by_product"] == {"P": 10}


def test_already_prepared_surplus_scenario_is_revalidated_not_blindly_trusted():
    prepared = prepare_operational_scenario(_surplus_scenario())
    assert prepare_operational_scenario(prepared)["demand_by_product"] == {"P": 15}

    tampered = dict(prepared)
    tampered["demand_by_product"] = {"P": 99}
    with pytest.raises(ValueError, match="Prepared scenario production target"):
        prepare_operational_scenario(tampered)


def test_fractional_batch_demand_is_rejected_instead_of_truncated():
    scenario = _surplus_scenario()
    scenario["production_utility_policy"] = {"enabled": False}
    scenario["demand_by_product"] = {"P": 10.5}
    with pytest.raises(ValueError, match="integer batch quantity"):
        prepare_operational_scenario(scenario)


def test_nonfinite_priority_is_rejected_before_inventory_ordering():
    scenario = _surplus_scenario()
    scenario["production_utility_policy"] = {"enabled": False}
    scenario["product_priority"] = {"P": math.inf}
    with pytest.raises(ValueError, match="must be finite"):
        prepare_operational_scenario(scenario)


def test_disabled_policy_rejects_mutated_prepared_target():
    scenario = _surplus_scenario()
    scenario["production_utility_policy"] = {"enabled": False}
    prepared = prepare_operational_scenario(scenario)
    prepared["demand_by_product"] = {"P": 12}
    with pytest.raises(ValueError, match="Prepared scenario is inconsistent"):
        prepare_operational_scenario(prepared)


def test_nonfinite_production_utility_value_is_rejected():
    scenario = _surplus_scenario()
    scenario["production_utility_policy"].update(
        {
            "surplus_to_target_value": math.nan,
            "surplus_beyond_target_value": 0.05,
        }
    )
    with pytest.raises(ValueError, match="must be finite"):
        prepare_operational_scenario(scenario)
