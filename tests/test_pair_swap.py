from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


def test_pair_swap_stage_improves_frozen_stress_benchmark():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_stress.yaml")
    scenario["pair_swap_enabled"] = True

    result = o.solve_auto(plant, scenario)
    validation = o.validate_result(result, plant, scenario)

    assert validation["valid"], validation["errors"]
    assert result.kpis["unscheduled_batches"] == 0
    assert result.kpis["total_tardiness_sec"] == 0

    swap = result.kpis.get("pair_swap_search")
    assert swap and swap["attempted"]
    assert swap["final_score"] <= swap["initial_score"] + 1e-6
    assert swap.get("improvement", 0) >= 0
    assert result.objective <= 215981.0 + 1e-6
