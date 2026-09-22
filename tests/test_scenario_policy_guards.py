from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.scenario_policy import prepare_operational_scenario


def test_surplus_policy_fails_fast_when_expanded_lots_would_become_mandatory():
    scenario = {
        "horizon_sec": 86400,
        "allow_unmet": False,
        "shifts": {},
        "demand_by_product": {"P": 10},
        "production_utility_policy": {
            "enabled": True,
            "max_production_multiplier": 1.5,
            "target_surplus_by_product": {"P": 2},
        },
    }
    with pytest.raises(ValueError, match="requires allow_unmet=true"):
        prepare_operational_scenario(scenario)


def test_surplus_policy_validates_marginal_utility_order():
    scenario = {
        "horizon_sec": 86400,
        "allow_unmet": True,
        "shifts": {},
        "demand_by_product": {"P": 10},
        "production_utility_policy": {
            "enabled": True,
            "max_production_multiplier": 1.5,
            "surplus_to_target_value": 0.05,
            "surplus_beyond_target_value": 0.25,
        },
    }
    with pytest.raises(ValueError, match="surplus_to_target_value"):
        prepare_operational_scenario(scenario)
