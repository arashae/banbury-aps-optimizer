from pathlib import Path
import math
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.capacity_policy import (
    expand_shift_tiers,
    normalized_extension_tiers,
)


def test_extension_tiers_require_regular_zero_cost_base():
    with pytest.raises(ValueError, match="regular tier"):
        normalized_extension_tiers(
            {
                "tiers": [
                    {"extra_sec": 1200, "cost": 1.0, "label": "440"},
                    {"extra_sec": 2400, "cost": 2.0, "label": "460"},
                ]
            }
        )

    with pytest.raises(ValueError, match="cost=0"):
        normalized_extension_tiers(
            {
                "tiers": [
                    {"extra_sec": 0, "cost": 1.0, "label": "420"},
                    {"extra_sec": 1200, "cost": 2.0, "label": "440"},
                ]
            }
        )


def test_extension_tier_costs_must_be_nondecreasing():
    with pytest.raises(ValueError, match="nondecreasing"):
        normalized_extension_tiers(
            {
                "tiers": [
                    {"extra_sec": 0, "cost": 0.0, "label": "420"},
                    {"extra_sec": 1200, "cost": 5.0, "label": "440"},
                    {"extra_sec": 2400, "cost": 3.0, "label": "460"},
                ]
            }
        )


def test_shift_expansion_uses_the_same_validated_tier_contract():
    scenario = {
        "horizon_sec": 28800,
        "shifts": {"A": [{"start_sec": 0, "end_sec": 25200}]},
        "shift_extension_policy": {
            "enabled": True,
            "tiers": [
                {"extra_sec": 0, "cost": 0.0, "label": "420"},
                {"extra_sec": 1200, "cost": 1.0, "label": "440"},
                {"extra_sec": 2400, "cost": 2.0, "label": "460"},
                {"extra_sec": 3600, "cost": 3.0, "label": "480"},
            ],
        },
    }
    expanded = expand_shift_tiers(scenario)
    assert expanded["_regular_shifts"]["A"][0]["end_sec"] == 25200
    assert expanded["shifts"]["A"][0]["end_sec"] == 28800


def test_extension_tiers_reject_nonfinite_costs():
    for bad in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="must be finite"):
            normalized_extension_tiers(
                {
                    "tiers": [
                        {"extra_sec": 0, "cost": 0.0, "label": "420"},
                        {"extra_sec": 1200, "cost": bad, "label": "440"},
                    ]
                }
            )


def test_extension_tiers_reject_fractional_seconds_instead_of_truncating():
    with pytest.raises(ValueError, match="integer seconds"):
        normalized_extension_tiers(
            {
                "tiers": [
                    {"extra_sec": 0, "cost": 0.0, "label": "420"},
                    {"extra_sec": 1200.5, "cost": 1.0, "label": "440"},
                ]
            }
        )
