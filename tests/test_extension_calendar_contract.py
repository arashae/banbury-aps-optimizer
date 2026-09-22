from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.capacity_policy import expand_shift_tiers
from banbury_aps.scenario_policy import prepare_operational_scenario


def _scenario(shifts):
    return {
        "horizon_sec": 100000,
        "allow_unmet": True,
        "demand_by_product": {},
        "shifts": {"A": shifts},
        "shift_extension_policy": {
            "enabled": True,
            "tiers": [
                {"extra_sec": 0, "cost": 0, "label": "regular"},
                {"extra_sec": 1200, "cost": 1, "label": "440"},
                {"extra_sec": 2400, "cost": 2, "label": "460"},
                {"extra_sec": 3600, "cost": 3, "label": "480"},
            ],
        },
    }


def test_extension_rejects_non_boolean_enabled_before_truthiness_can_expand():
    scenario = _scenario([{"start_sec": 0, "end_sec": 25200}])
    scenario["shift_extension_policy"]["enabled"] = "false"

    with pytest.raises(ValueError, match="enabled must be a boolean"):
        prepare_operational_scenario(scenario)


def test_extension_requires_positive_horizon_before_expansion():
    scenario = _scenario([{"start_sec": 0, "end_sec": 25200}])
    scenario["horizon_sec"] = 0

    with pytest.raises(ValueError, match="horizon_sec must be a positive integer"):
        prepare_operational_scenario(scenario)


def test_extension_requires_machine_shift_collection_to_be_a_list():
    scenario = _scenario(({"start_sec": 0, "end_sec": 25200},))

    with pytest.raises(ValueError, match="must be a list of intervals"):
        prepare_operational_scenario(scenario)


def test_extension_rejects_unsorted_nominal_shifts_before_expansion():
    scenario = _scenario(
        [
            {"start_sec": 28800, "end_sec": 54000},
            {"start_sec": 0, "end_sec": 25200},
        ]
    )
    with pytest.raises(ValueError, match="ordered chronologically"):
        prepare_operational_scenario(scenario)


def test_extension_rejects_overlapping_nominal_shifts():
    scenario = _scenario(
        [
            {"start_sec": 0, "end_sec": 25200},
            {"start_sec": 24000, "end_sec": 50000},
        ]
    )
    with pytest.raises(ValueError, match="may not overlap"):
        prepare_operational_scenario(scenario)


def test_extension_rejects_invalid_nominal_interval_before_it_can_be_masked():
    scenario = _scenario(
        [
            {"start_sec": 1000, "end_sec": 1000},
            {"start_sec": 5000, "end_sec": 10000},
        ]
    )
    with pytest.raises(ValueError, match="start_sec < end_sec"):
        prepare_operational_scenario(scenario)


def test_valid_extension_is_capped_at_next_nominal_shift_start():
    scenario = _scenario(
        [
            {"start_sec": 0, "end_sec": 25200},
            {"start_sec": 28800, "end_sec": 54000},
        ]
    )
    prepared = prepare_operational_scenario(scenario)

    assert prepared["_regular_shifts"]["A"] == scenario["shifts"]["A"]
    assert prepared["shifts"]["A"] == [
        {"start_sec": 0, "end_sec": 28800},
        {"start_sec": 28800, "end_sec": 57600},
    ]


def test_already_prepared_regular_calendar_is_revalidated_after_mutation():
    scenario = _scenario(
        [
            {"start_sec": 0, "end_sec": 25200},
            {"start_sec": 28800, "end_sec": 54000},
        ]
    )
    prepared = expand_shift_tiers(scenario)
    tampered = deepcopy(prepared)
    tampered["_regular_shifts"]["A"] = list(
        reversed(tampered["_regular_shifts"]["A"])
    )

    with pytest.raises(ValueError, match="ordered chronologically"):
        expand_shift_tiers(tampered)


def test_already_prepared_regular_calendar_must_remain_a_mapping():
    scenario = _scenario(
        [
            {"start_sec": 0, "end_sec": 25200},
            {"start_sec": 28800, "end_sec": 54000},
        ]
    )
    prepared = expand_shift_tiers(scenario)
    tampered = deepcopy(prepared)
    tampered["_regular_shifts"] = "corrupt"

    with pytest.raises(ValueError, match="_regular_shifts must be a mapping"):
        expand_shift_tiers(tampered)
