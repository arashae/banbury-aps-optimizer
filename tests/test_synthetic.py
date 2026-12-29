from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import optimizer as opt


def _load_generator():
    path = ROOT / "scripts" / "generate_synthetic_suite.py"
    spec = importlib.util.spec_from_file_location("synthetic_generator", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_synthetic_generator_is_deterministic():
    generator = _load_generator()
    assert generator.make_scenario(11, 1405) == generator.make_scenario(11, 1405)
    assert generator.make_scenario(11, 1405) != generator.make_scenario(12, 1405)


def test_synthetic_cycle_covers_all_regimes():
    generator = _load_generator()
    regimes = [generator.make_scenario(i, 1405)["synthetic_meta"]["regime"] for i in range(42)]
    assert set(regimes) == set(generator.REGIMES)
    assert all(regimes.count(regime) == 7 for regime in generator.REGIMES)


def test_synthetic_scenarios_have_valid_basic_ranges():
    generator = _load_generator()
    for index in range(42):
        scenario = generator.make_scenario(index, 1405)
        horizon = scenario["horizon_sec"]
        assert horizon > 0
        assert all(int(quantity) >= 0 for quantity in scenario["demand_by_product"].values())
        assert all(0 <= int(due) <= horizon for due in scenario["due_by_product_sec"].values())
        for machine, windows in scenario["shifts"].items():
            assert machine in {"A", "B", "C"}
            assert all(0 <= int(window["start_sec"]) < int(window["end_sec"]) <= horizon for window in windows)
        for machine, blocks in scenario["machine_downtime"].items():
            assert machine in {"A", "B", "C"}
            assert all(0 <= int(block["start_sec"]) < int(block["end_sec"]) <= horizon for block in blocks)


def test_shared_inventory_regime_forces_competing_routes():
    generator = _load_generator()
    scenario = generator.make_scenario(4, 1405)
    assert scenario["synthetic_meta"]["regime"] == "shared_inventory"
    assert scenario["usable_inventory"].get("MS01", 0) > 0
    assert scenario["demand_by_product"]["RT04"] > 0
    assert scenario["demand_by_product"]["RT06"] > 0
    assert scenario["demand_by_product"]["RT11"] > 0


def test_three_generated_scenarios_solve_and_validate():
    generator = _load_generator()
    plant = opt.load_yaml(ROOT / "plant.yaml")
    for day_index in (0, 1, 3):
        scenario = generator.make_scenario(day_index, 1405)
        scenario["heuristic_restarts"] = 5
        scenario["engine"] = "heuristic"
        result = opt.solve_auto(plant, scenario)
        validation = opt.validate_result(result, plant, scenario)
        assert result.success
        assert validation["valid"], validation["errors"]
