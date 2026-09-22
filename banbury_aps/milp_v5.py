from __future__ import annotations

import time
from typing import Any, Dict, List, Mapping, Tuple

import numpy as np
from scipy.optimize import milp

from .core import SolveResult, generate_jobs, transition_setup
from .milp_v4 import Builder, _reach, _windows_v4
from .preprocess import baseline_job_map
from .time_bounds import precedence_lag


_HIERARCHICAL_MODES = {
    "hierarchical",
    "hierarchical_v2",
    "hierarchical_v3",
    "lexicographic",
    "lexicographic_v2",
    "lexicographic_v3",
}


def _expr_value(expr: Mapping[int, float], values: np.ndarray) -> float:
    return float(
        sum(float(coef) * float(values[idx]) for idx, coef in expr.items())
    )


def _vector(n: int, expr: Mapping[int, float]) -> np.ndarray:
    out = np.zeros(n, dtype=float)
    for idx, coef in expr.items():
        if abs(float(coef)) > 0:
            out[int(idx)] = float(coef)
    return out


def _service_demand(scenario: Mapping[str, Any]) -> Dict[str, int]:
    raw = scenario.get(
        "_service_demand_by_product", scenario.get("demand_by_product", {})
    )
    return {
        str(product): int(qty)
        for product, qty in raw.items()
        if int(qty) > 0
    }


def _tier_rows(scenario: Mapping[str, Any]) -> List[Dict[str, Any]]:
    policy = scenario.get("shift_extension_policy", {})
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
    return sorted(
        (dict(row) for row in raw),
        key=lambda row: int(row.get("extra_sec", 0)),
    )


def _nominal_shift_windows(
    scenario: Mapping[str, Any], machine: str
) -> List[Dict[str, Any]]:
    regular_by_machine = scenario.get("_regular_shifts") or scenario.get(
        "shifts", {}
    )
    shifts = list(regular_by_machine.get(machine, []))
    tiers = _tier_rows(scenario)
    max_extra = max(
        (int(row.get("extra_sec", 0)) for row in tiers), default=0
    )
    horizon = int(scenario.get("horizon_sec", 0))
    out = []
    for idx, shift in enumerate(shifts):
        start = int(shift["start_sec"])
        regular_end = int(shift["end_sec"])
        next_start = (
            int(shifts[idx + 1]["start_sec"])
            if idx + 1 < len(shifts)
            else horizon
        )
        capacity_end = min(regular_end + max_extra, next_start, horizon)
        out.append(
            {
                "nominal_shift_index": idx,
                "start_sec": start,
                "regular_end_sec": regular_end,
                "capacity_end_sec": capacity_end,
                "next_start_sec": next_start,
            }
        )
    return out


def _map_effective_windows_to_nominal(
    scenario: Mapping[str, Any], machine: str
) -> Dict[int, int]:
    effective = list(scenario.get("shifts", {}).get(machine, []))
    nominal = _nominal_shift_windows(scenario, machine)
    out: Dict[int, int] = {}
    for shift_index, window in enumerate(effective):
        window_start = float(window["start_sec"])
        window_end = float(window["end_sec"])
        candidates = [
            row
            for row in nominal
            if window_start >= float(row["start_sec"]) - 1e-9
            and window_end <= float(row["capacity_end_sec"]) + 1e-9
        ]
        if not candidates:
            continue
        row = max(
            candidates,
            key=lambda item: (
                item["start_sec"],
                item["nominal_shift_index"],
            ),
        )
        out[shift_index] = int(row["nominal_shift_index"])
    return out


def _status_name(status: int) -> str:
    return {
        0: "OPTIMAL",
        1: "LIMIT_REACHED",
        2: "INFEASIBLE",
        3: "UNBOUNDED",
        4: "ERROR",
    }.get(int(status), f"STATUS_{status}")


def _gap_of(result) -> float | None:
    gap = getattr(result, "mip_gap", None)
    if gap is None:
        return None
    gap = float(gap)
    return gap if np.isfinite(gap) else None


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    """Solve the operational hierarchical-v3 policy by staged exact MILPs.

    The hard-feasibility structure follows MILP v4.  Each objective component is
    optimized in policy order.  A lower-priority stage is entered only after the
    previous stage is proved optimal within the configured proof-gap tolerance.
    If the shared wall-clock budget expires, the last valid incumbent is returned
    with a partial-proof status rather than a false global-optimality claim.
    """
    started = time.time()
    jobs, precedence, _, warnings = generate_jobs(plant, scenario)
    if not jobs:
        return SolveResult(
            "NO_JOBS",
            True,
            0.0,
            0.0,
            0.0,
            "No production jobs requested",
            [],
            [],
            {
                "engine": "highs_lexicographic_v5",
                "engine_revision": "v5",
                "warnings": warnings,
                "lexicographic_stages": [],
            },
        )

    objective_mode = str(
        scenario.get("objective_mode", "hierarchical_v3")
    ).lower()
    if objective_mode not in _HIERARCHICAL_MODES:
        raise ValueError(
            "MILP v5 requires a hierarchical objective_mode, got "
            f"{objective_mode!r}"
        )

    horizon = int(scenario["horizon_sec"])
    rules = plant["rules"]
    shifts = scenario["shifts"]
    job_index = {job.id: i for i, job in enumerate(jobs)}
    machines = list(plant["machines"])
    fixed = {
        str(key): dict(value)
        for key, value in scenario.get("fixed_jobs", {}).items()
    }
    reach = _reach(len(jobs), precedence, job_index)

    (
        eligible,
        duration,
        shift_options,
        option_bounds,
        earliest_start,
        earliest_end,
        latest_start,
        latest_end,
        start_ub,
        end_ub,
        global_lb,
        global_ub,
        must_present,
        preprocess_stats,
    ) = _windows_v4(jobs, precedence, plant, scenario, fixed)

    for i, job in enumerate(jobs):
        if not eligible[i] and (job.mandatory or must_present[i]):
            raise ValueError(
                f"Required job {job.id}/{job.compound} has no feasible "
                "machine-window after precedence propagation"
            )
        if job.id in fixed and not eligible[i]:
            raise ValueError(
                f"Fixed job {job.id} has no feasible requested window"
            )

    builder = Builder()
    present: Dict[int, int] = {}
    missing: Dict[int, int] = {}
    start: Dict[int, int] = {}
    end: Dict[int, int] = {}
    tardiness: Dict[int, int] = {}
    assign: Dict[Tuple[int, str], int] = {}
    choose_window: Dict[Tuple[int, str, int], int] = {}

    for i, job in enumerate(jobs):
        forced = bool(job.mandatory or must_present[i])
        present[i] = builder.var(
            f"present[{job.id}]", 1 if forced else 0, 1
        )
        missing[i] = builder.var(
            f"miss[{job.id}]", 0, 0 if forced else 1
        )
        builder.eq({present[i]: 1, missing[i]: 1}, 1)
        start[i] = builder.var(f"start[{job.id}]", 0, start_ub[i])
        end[i] = builder.var(f"end[{job.id}]", 0, end_ub[i])
        tardiness[i] = builder.var(
            f"tard[{job.id}]", 0, horizon
        )

        if not eligible[i]:
            builder.eq({present[i]: 1}, 0)
            builder.eq({start[i]: 1}, 0)
            builder.eq({end[i]: 1}, 0)
            builder.eq({tardiness[i]: 1}, 0)
            continue

        if global_lb[i] > 0:
            builder.ge(
                {start[i]: 1, present[i]: -float(global_lb[i])}, 0
            )
        builder.le({start[i]: 1, present[i]: -start_ub[i]}, 0)
        builder.le({end[i]: 1, present[i]: -end_ub[i]}, 0)

        assignment_sum = {present[i]: -1}
        duration_eq = {end[i]: 1, start[i]: -1}
        for machine in eligible[i]:
            assign[i, machine] = builder.var(
                f"assign[{job.id},{machine}]", 0, 1
            )
            assignment_sum[assign[i, machine]] = 1
            duration_eq[assign[i, machine]] = -duration[i, machine]
            shift_sum = {assign[i, machine]: -1}

            for shift_index in shift_options[i, machine]:
                lo, hi = option_bounds[i, machine, shift_index]
                selected = builder.var(
                    f"shift[{job.id},{machine},{shift_index}]",
                    0,
                    1,
                    integer=True,
                )
                choose_window[i, machine, shift_index] = selected
                shift_sum[selected] = 1
                builder.ge(
                    {start[i]: 1, selected: -float(lo)}, 0
                )
                relax = max(0.0, start_ub[i] - float(hi))
                builder.le(
                    {start[i]: 1, selected: relax},
                    float(hi) + relax,
                )

            builder.eq(shift_sum, 0)

        builder.eq(assignment_sum, 0)
        builder.eq(duration_eq, 0)

        if job.due_sec is not None:
            big_m = max(1.0, end_ub[i] + job.age_after_sec)
            builder.ge(
                {
                    tardiness[i]: 1,
                    end[i]: -1,
                    present[i]: -big_m,
                },
                job.age_after_sec - float(job.due_sec) - big_m,
            )
        else:
            builder.eq({tardiness[i]: 1}, 0)

        if (
            bool(scenario.get("hard_due_dates", False))
            and job.due_sec is not None
        ):
            due_finish = float(job.due_sec) - float(job.age_after_sec)
            big_m = max(
                1.0, float(horizon) + max(0.0, -due_finish)
            )
            builder.le(
                {end[i]: 1, present[i]: big_m},
                due_finish + big_m,
            )

    makespan = builder.var("makespan", 0, horizon)
    for i in range(len(jobs)):
        builder.ge({makespan: 1, end[i]: -1}, 0)

    source: Dict[Tuple[str, int], int] = {}
    sink: Dict[Tuple[str, int], int] = {}
    use_machine: Dict[str, int] = {}
    arc_setup: Dict[int, float] = {}
    heavy_arc_vars: List[int] = []
    naive_arcs = 0
    kept_arcs = 0
    pruned_precedence = 0
    pruned_time = 0
    pruned_fixed = 0

    heavy = set(
        rules.get(
            "weighing_heavy_masters",
            rules.get("avoid_consecutive_on_A", []),
        )
    )
    state_after: Dict[Tuple[str, int], int] = {}
    state_before: Dict[Tuple[str, int], int] = {}
    relief_vars: List[int] = []

    for machine in machines:
        candidates = [
            i for i in range(len(jobs)) if (i, machine) in assign
        ]
        naive_arcs += len(candidates) * max(0, len(candidates) - 1)
        if not candidates:
            continue

        use_machine[machine] = builder.var(
            f"use[{machine}]", 0, 1
        )
        source_sum = {use_machine[machine]: -1}
        sink_sum = {use_machine[machine]: -1}

        for i in candidates:
            source[machine, i] = builder.var(
                f"src[{machine},{jobs[i].id}]", 0, 1
            )
            sink[machine, i] = builder.var(
                f"snk[{machine},{jobs[i].id}]", 0, 1
            )
            state_before[machine, i] = builder.var(
                f"heavy_seen_before[{machine},{jobs[i].id}]",
                0,
                1,
                integer=True,
            )
            state_after[machine, i] = builder.var(
                f"heavy_seen_after[{machine},{jobs[i].id}]",
                0,
                1,
                integer=True,
            )
            source_sum[source[machine, i]] = 1
            sink_sum[sink[machine, i]] = 1

            builder.le(
                {
                    state_before[machine, i]: 1,
                    assign[i, machine]: -1,
                },
                0,
            )
            builder.le(
                {
                    state_after[machine, i]: 1,
                    assign[i, machine]: -1,
                },
                0,
            )
            builder.le(
                {
                    state_before[machine, i]: 1,
                    source[machine, i]: 1,
                },
                1,
            )

            compound = str(jobs[i].compound)
            compound_type = str(jobs[i].compound_type)
            if compound_type == "Master 2":
                builder.eq({state_after[machine, i]: 1}, 0)
            elif compound in heavy:
                builder.eq(
                    {
                        state_after[machine, i]: 1,
                        assign[i, machine]: -1,
                    },
                    0,
                )
                relief_vars.append(state_before[machine, i])
            else:
                builder.eq(
                    {
                        state_after[machine, i]: 1,
                        state_before[machine, i]: -1,
                    },
                    0,
                )

        builder.eq(source_sum, 0)
        builder.eq(sink_sum, 0)
        builder.le(
            {
                use_machine[machine]: 1,
                **{assign[i, machine]: -1 for i in candidates},
            },
            0,
        )
        builder.le(
            {
                **{assign[i, machine]: 1 for i in candidates},
                use_machine[machine]: -len(candidates),
            },
            0,
        )

        incoming = {
            i: {
                source[machine, i]: 1,
                assign[i, machine]: -1,
            }
            for i in candidates
        }
        outgoing = {
            i: {
                sink[machine, i]: 1,
                assign[i, machine]: -1,
            }
            for i in candidates
        }

        for i in candidates:
            for j in candidates:
                if i == j:
                    continue
                if i in reach.get(j, set()):
                    pruned_precedence += 1
                    continue

                fixed_i = fixed.get(jobs[i].id, {})
                fixed_j = fixed.get(jobs[j].id, {})
                if (
                    fixed_i.get("machine") == machine
                    and fixed_j.get("machine") == machine
                    and "start_sec" in fixed_i
                    and "start_sec" in fixed_j
                    and float(fixed_i["start_sec"])
                    >= float(fixed_j["start_sec"])
                ):
                    pruned_fixed += 1
                    continue

                setup = float(
                    transition_setup(jobs[i], jobs[j], machine, plant)
                )
                if (
                    earliest_end[i, machine] + setup
                    > latest_start[j, machine] + 1e-9
                ):
                    pruned_time += 1
                    continue

                arc = builder.var(
                    f"arc[{machine},{jobs[i].id}->{jobs[j].id}]",
                    0,
                    1,
                    integer=True,
                )
                arc_setup[arc] = setup
                kept_arcs += 1
                incoming[j][arc] = 1
                outgoing[i][arc] = 1
                builder.le(
                    {arc: 1, assign[i, machine]: -1}, 0
                )
                builder.le(
                    {arc: 1, assign[j, machine]: -1}, 0
                )
                big_m = max(1.0, end_ub[i] + setup)
                builder.ge(
                    {
                        start[j]: 1,
                        end[i]: -1,
                        arc: -big_m,
                    },
                    setup - big_m,
                )

                # If this immediate-predecessor arc is selected, transfer the
                # "heavy seen since last Master-2" state exactly.
                builder.le(
                    {
                        state_before[machine, j]: 1,
                        state_after[machine, i]: -1,
                        arc: 1,
                    },
                    1,
                )
                builder.ge(
                    {
                        state_before[machine, j]: 1,
                        state_after[machine, i]: -1,
                        arc: -1,
                    },
                    -1,
                )

                if (
                    jobs[i].compound in heavy
                    and jobs[j].compound in heavy
                ):
                    heavy_arc_vars.append(arc)

        for i in candidates:
            builder.eq(incoming[i], 0)
            builder.eq(outgoing[i], 0)

    seen = set()
    for upstream_id, downstream_id in precedence:
        if upstream_id not in job_index or downstream_id not in job_index:
            continue
        upstream = job_index[upstream_id]
        downstream = job_index[downstream_id]
        if (upstream, downstream) in seen:
            continue
        seen.add((upstream, downstream))
        builder.le(
            {present[downstream]: 1, present[upstream]: -1}, 0
        )
        lag = precedence_lag(
            jobs[upstream], jobs[downstream], plant
        )
        big_m = max(1.0, end_ub[upstream] + lag)
        builder.ge(
            {
                start[downstream]: 1,
                end[upstream]: -1,
                present[downstream]: -big_m,
            },
            lag - big_m,
        )

    for job_id, spec in fixed.items():
        if job_id not in job_index:
            warnings.append(
                f"fixed_jobs refers to unknown generated job id {job_id}"
            )
            continue
        i = job_index[job_id]
        builder.eq({present[i]: 1}, 1)
        if "start_sec" in spec:
            builder.eq({start[i]: 1}, float(spec["start_sec"]))
        if "machine" in spec:
            machine = str(spec["machine"])
            if (i, machine) not in assign:
                raise ValueError(
                    f"Fixed job {job_id} requests infeasible machine "
                    f"{machine}"
                )
            builder.eq({assign[i, machine]: 1}, 1)

    # ------------------------------------------------------------------
    # Demand-facing service, fairness and route-safe surplus utility.
    # ------------------------------------------------------------------
    demand = _service_demand(scenario)
    short_var: Dict[str, int] = {}
    surplus_var: Dict[str, int] = {}
    first_band_var: Dict[str, int] = {}
    beyond_band_var: Dict[str, int] = {}
    fairness = builder.var("max_shortage_ratio", 0, 1)

    production_policy = scenario.get("production_utility_policy", {})
    target_surplus = {
        str(product): max(0, int(qty))
        for product, qty in production_policy.get(
            "target_surplus_by_product", {}
        ).items()
    }
    alpha = float(
        production_policy.get("surplus_to_target_value", 0.25)
    )
    beta = float(
        production_policy.get("surplus_beyond_target_value", 0.05)
    )
    if alpha < beta - 1e-12 or beta < -1e-12:
        raise ValueError(
            "production_utility_policy requires "
            "surplus_to_target_value >= surplus_beyond_target_value >= 0"
        )

    final_inventory: Dict[str, int] = {}
    final_jobs: Dict[str, List[int]] = {
        product: [] for product in demand
    }
    routes = plant.get("routes", {})
    usable_inventory = scenario.get("usable_inventory", {})
    for product in demand:
        route = routes.get(product, [])
        final_inventory[product] = (
            max(0, int(usable_inventory.get(route[-1], 0) or 0))
            if route
            else 0
        )

    for i, job in enumerate(jobs):
        if (
            job.source == "route"
            and int(job.stage_index) == int(job.stage_count) - 1
            and str(job.product) in final_jobs
        ):
            final_jobs[str(job.product)].append(i)

    total_shortage_expr: Dict[int, float] = {}
    negative_utility_expr: Dict[int, float] = {}
    for product, quantity in demand.items():
        max_available = final_inventory.get(product, 0) + sum(
            int(jobs[i].qty) for i in final_jobs.get(product, [])
        )
        band_bound = max(
            float(quantity), float(max_available), 1.0
        )
        short_var[product] = builder.var(
            f"shortage[{product}]", 0, float(quantity)
        )
        surplus_var[product] = builder.var(
            f"surplus[{product}]",
            0,
            max(0.0, float(max_available - quantity)),
        )

        balance = {
            short_var[product]: 1.0,
            surplus_var[product]: -1.0,
        }
        for i in final_jobs.get(product, []):
            balance[present[i]] = (
                balance.get(present[i], 0.0) + float(jobs[i].qty)
            )
        builder.eq(
            balance,
            float(quantity - final_inventory.get(product, 0)),
        )
        total_shortage_expr[short_var[product]] = 1.0
        builder.ge(
            {
                fairness: 1.0,
                short_var[product]: -1.0 / max(1, quantity),
            },
            0.0,
        )

        first_cap = float(target_surplus.get(product, 0))
        first_band_var[product] = builder.var(
            f"surplus_to_target[{product}]",
            0,
            min(first_cap, band_bound),
        )
        beyond_band_var[product] = builder.var(
            f"surplus_beyond_target[{product}]", 0, band_bound
        )
        builder.eq(
            {
                first_band_var[product]: 1.0,
                beyond_band_var[product]: 1.0,
                surplus_var[product]: -1.0,
            },
            0.0,
        )
        if first_cap > 0:
            builder.le(
                {first_band_var[product]: 1.0}, first_cap
            )
        else:
            builder.eq({first_band_var[product]: 1.0}, 0.0)
        negative_utility_expr[first_band_var[product]] = -alpha
        negative_utility_expr[beyond_band_var[product]] = -beta

    for i, job in enumerate(jobs):
        if job.source in {"direct", "line_rework"}:
            total_shortage_expr[missing[i]] = (
                total_shortage_expr.get(missing[i], 0.0)
                + float(job.qty)
            )

    # ------------------------------------------------------------------
    # Exact shift-extension tier choice.
    # ------------------------------------------------------------------
    extension_cost_expr: Dict[int, float] = {}
    if bool(
        scenario.get("shift_extension_policy", {}).get("enabled", False)
    ):
        tiers = _tier_rows(scenario)
        for machine in machines:
            nominal = _nominal_shift_windows(scenario, machine)
            effective_to_nominal = _map_effective_windows_to_nominal(
                scenario, machine
            )
            for nominal_row in nominal:
                nominal_index = int(
                    nominal_row["nominal_shift_index"]
                )
                choices = []
                endpoints = []
                for tier_index, tier in enumerate(tiers):
                    tier_var = builder.var(
                        f"extension_tier[{machine},{nominal_index},"
                        f"{tier_index}]",
                        0,
                        1,
                        integer=True,
                    )
                    choices.append(tier_var)
                    endpoint = min(
                        int(nominal_row["regular_end_sec"])
                        + int(tier.get("extra_sec", 0)),
                        int(nominal_row["next_start_sec"]),
                        horizon,
                    )
                    endpoints.append((tier_var, float(endpoint)))
                    extension_cost_expr[tier_var] = float(
                        tier.get("cost", 0.0)
                    )
                builder.eq({var: 1.0 for var in choices}, 1.0)

                max_endpoint = max(
                    (endpoint for _, endpoint in endpoints),
                    default=float(horizon),
                )
                for (i, selected_machine, shift_index), selected in (
                    choose_window.items()
                ):
                    if (
                        selected_machine != machine
                        or effective_to_nominal.get(shift_index)
                        != nominal_index
                    ):
                        continue
                    big_m = max(
                        1.0,
                        float(end_ub[i]),
                        float(max_endpoint),
                    )
                    coefficients = {end[i]: 1.0, selected: big_m}
                    for tier_var, endpoint in endpoints:
                        coefficients[tier_var] = (
                            coefficients.get(tier_var, 0.0) - endpoint
                        )
                    builder.le(coefficients, big_m)

    tardiness_expr = {
        variable: 1.0 for variable in tardiness.values()
    }

    emergency_expr: Dict[int, float] = {}
    contamination_expr: Dict[int, float] = {}
    contamination_set = set(
        rules.get("c_contamination_penalty_compounds", ["BINVX"])
    )
    for i, job in enumerate(jobs):
        for machine in eligible[i]:
            variable = assign.get((i, machine))
            if variable is None:
                continue
            if job.compound == "BINVX" and machine == "C":
                emergency_expr[variable] = (
                    emergency_expr.get(variable, 0.0) + float(job.qty)
                )
            if job.compound_type == "Line Rework" and machine == "B":
                emergency_expr[variable] = (
                    emergency_expr.get(variable, 0.0) + float(job.qty)
                )
            if machine == "C" and job.compound in contamination_set:
                contamination_expr[variable] = (
                    contamination_expr.get(variable, 0.0)
                    + float(job.qty)
                )

    relief_expr: Dict[int, float] = {}
    for variable in relief_vars:
        relief_expr[variable] = relief_expr.get(variable, 0.0) + 1.0

    heavy_expr: Dict[int, float] = {}
    for variable in heavy_arc_vars:
        heavy_expr[variable] = heavy_expr.get(variable, 0.0) + 1.0

    baseline = baseline_job_map(scenario)
    machine_change_expr: Dict[int, float] = {}
    start_deviation_expr: Dict[int, float] = {}
    for i, job in enumerate(jobs):
        spec = baseline.get(job.id, {})
        baseline_machine = spec.get("machine")
        if baseline_machine:
            for machine in eligible[i]:
                if str(machine) != str(baseline_machine):
                    variable = assign.get((i, machine))
                    if variable is not None:
                        machine_change_expr[variable] = (
                            machine_change_expr.get(variable, 0.0) + 1.0
                        )
        if "start_sec" in spec:
            reference = float(spec["start_sec"])
            deviation = builder.var(
                f"start_deviation[{job.id}]", 0, horizon
            )
            builder.ge(
                {
                    deviation: 1.0,
                    start[i]: -1.0,
                    present[i]: reference,
                },
                0.0,
            )
            builder.ge(
                {
                    deviation: 1.0,
                    start[i]: 1.0,
                    present[i]: -reference,
                },
                0.0,
            )
            start_deviation_expr[deviation] = 1.0

    setup_expr = {
        variable: setup for variable, setup in arc_setup.items()
    }
    makespan_expr = {makespan: 1.0}
    fairness_expr = {fairness: 1.0}

    stages: List[Tuple[str, Dict[int, float]]] = [
        ("total_service_shortage_batches", total_shortage_expr),
        ("max_shortage_ratio", fairness_expr),
        ("negative_production_utility", negative_utility_expr),
        ("total_tardiness_sec", tardiness_expr),
        ("extension_cost", extension_cost_expr),
        ("emergency_batches", emergency_expr),
        ("c_contamination_batches", contamination_expr),
        ("weighing_relief_violations", relief_expr),
        ("heavy_adjacencies", heavy_expr),
        ("baseline_machine_changes", machine_change_expr),
        ("baseline_start_deviation_sec", start_deviation_expr),
        ("sequence_setup_sec", setup_expr),
        ("makespan_sec", makespan_expr),
    ]

    total_limit = max(
        0.01, float(scenario.get("solver_time_limit_sec", 120.0))
    )
    if bool(scenario.get("allow_approximate_lexicographic_proof", False)):
        default_stage_gap = float(scenario.get("mip_rel_gap", 0.0))
    else:
        default_stage_gap = 0.0
    requested_gap = float(
        scenario.get("lexicographic_mip_rel_gap", default_stage_gap)
    )
    proof_gap = float(scenario.get("lexicographic_proof_gap", 1e-9))
    fix_tolerance = max(
        1e-9,
        float(scenario.get("lexicographic_fix_tolerance", 1e-7)),
    )
    stage_log: List[Dict[str, Any]] = []
    last_result = None
    all_proven = True

    for stage_index, (name, expression) in enumerate(stages, start=1):
        remaining = total_limit - (time.time() - started)
        if remaining <= 1e-6:
            all_proven = False
            stage_log.append(
                {
                    "stage": stage_index,
                    "name": name,
                    "status": "NOT_STARTED_TIME_BUDGET",
                    "proven_optimal": False,
                }
            )
            break

        if not expression or all(
            abs(float(value)) <= 1e-15
            for value in expression.values()
        ):
            stage_log.append(
                {
                    "stage": stage_index,
                    "name": name,
                    "status": "TRIVIAL_ZERO",
                    "objective_value": 0.0,
                    "mip_gap": 0.0,
                    "proven_optimal": True,
                    "solve_seconds": 0.0,
                }
            )
            continue

        _, integrality, bounds, constraints = builder.build()
        objective = _vector(len(builder.names), expression)
        stage_started = time.time()
        result = milp(
            c=objective,
            integrality=integrality,
            bounds=bounds,
            constraints=constraints,
            options={
                "time_limit": max(0.01, remaining),
                "mip_rel_gap": max(0.0, requested_gap),
                "presolve": True,
                "disp": bool(scenario.get("solver_log", False)),
            },
        )
        stage_seconds = time.time() - stage_started
        gap = _gap_of(result)
        status = _status_name(int(result.status))

        if result.x is None:
            return SolveResult(
                f"LEXICOGRAPHIC_{status}",
                False,
                None,
                gap,
                time.time() - started,
                str(result.message),
                [],
                [],
                {
                    "engine": "highs_lexicographic_v5",
                    "engine_revision": "v5",
                    "objective_mode": objective_mode,
                    "warnings": warnings,
                    "lexicographic_stages": stage_log
                    + [
                        {
                            "stage": stage_index,
                            "name": name,
                            "status": status,
                            "mip_gap": gap,
                            "proven_optimal": False,
                            "solve_seconds": round(
                                stage_seconds, 6
                            ),
                        }
                    ],
                },
            )

        value = _expr_value(expression, result.x)
        proven = int(result.status) == 0 and (
            gap is None or gap <= proof_gap + 1e-15
        )
        stage_log.append(
            {
                "stage": stage_index,
                "name": name,
                "status": status,
                "objective_value": value,
                "reported_fun": (
                    float(result.fun)
                    if result.fun is not None
                    else None
                ),
                "mip_gap": gap,
                "proven_optimal": proven,
                "solve_seconds": round(stage_seconds, 6),
            }
        )
        last_result = result

        if not proven:
            all_proven = False
            break

        # Freeze the proven optimum before exposing a lower-priority objective.
        tolerance = fix_tolerance * max(1.0, abs(value))
        builder.add(
            dict(expression),
            value - tolerance,
            value + tolerance,
        )

    if last_result is None:
        # This can happen only if all reached stages were structurally zero.
        remaining = max(
            0.01, total_limit - (time.time() - started)
        )
        _, integrality, bounds, constraints = builder.build()
        last_result = milp(
            c=np.zeros(len(builder.names), dtype=float),
            integrality=integrality,
            bounds=bounds,
            constraints=constraints,
            options={
                "time_limit": remaining,
                "mip_rel_gap": 0.0,
                "presolve": True,
                "disp": bool(scenario.get("solver_log", False)),
            },
        )
        if last_result.x is None:
            return SolveResult(
                "LEXICOGRAPHIC_INFEASIBLE",
                False,
                None,
                _gap_of(last_result),
                time.time() - started,
                str(last_result.message),
                [],
                [],
                {
                    "engine": "highs_lexicographic_v5",
                    "engine_revision": "v5",
                    "objective_mode": objective_mode,
                    "warnings": warnings,
                    "lexicographic_stages": stage_log,
                },
            )

    solution = last_result.x
    schedule: List[Dict[str, Any]] = []
    unscheduled: List[Dict[str, Any]] = []
    for i, job in enumerate(jobs):
        if solution[present[i]] <= 0.5:
            unscheduled.append(
                {
                    "job_id": job.id,
                    "compound": job.compound,
                    "qty": job.qty,
                    "product": job.product,
                    "reason": "capacity/lexicographic_objective",
                }
            )
            continue

        machine = next(
            (
                candidate
                for candidate in eligible[i]
                if solution[assign[i, candidate]] > 0.5
            ),
            None,
        )
        start_value = float(solution[start[i]])
        end_value = float(solution[end[i]])
        shift_index = None
        if machine is not None:
            shift_index = next(
                (
                    candidate
                    for candidate in shift_options[i, machine]
                    if solution[
                        choose_window[i, machine, candidate]
                    ]
                    > 0.5
                ),
                None,
            )

        schedule.append(
            {
                "job_id": job.id,
                "product": job.product,
                "stage": job.stage_index + 1,
                "compound": job.compound,
                "type": job.compound_type,
                "qty_batches": job.qty,
                "machine": machine,
                "shift_index": shift_index,
                "start_sec": round(start_value, 3),
                "end_sec": round(end_value, 3),
                "duration_sec": round(end_value - start_value, 3),
                "ready_after_age_sec": round(
                    end_value + job.age_after_sec, 3
                ),
                "due_sec": job.due_sec,
                "tardiness_sec": round(
                    float(solution[tardiness[i]]), 3
                ),
                "source": job.source,
                "fixed": job.id in fixed,
            }
        )

    schedule.sort(
        key=lambda row: (
            row["machine"] or "Z",
            row["start_sec"],
            row["compound"],
        )
    )

    by_machine: Dict[str, Dict[str, Any]] = {}
    for machine in machines:
        rows = [row for row in schedule if row["machine"] == machine]
        processing = sum(float(row["duration_sec"]) for row in rows)
        available = sum(
            max(
                0,
                int(shift["end_sec"]) - int(shift["start_sec"]),
            )
            for shift in shifts.get(machine, [])
        )
        by_machine[machine] = {
            "jobs": len(rows),
            "processing_sec": round(processing, 3),
            "available_sec": available,
            "processing_utilization": (
                round(processing / available, 4) if available else 0
            ),
        }

    requested = sum(job.qty for job in jobs)
    missing_batches = sum(int(row["qty"]) for row in unscheduled)
    total_tardiness = sum(
        float(row["tardiness_sec"]) for row in schedule
    )
    max_end = max(
        (float(row["end_sec"]) for row in schedule), default=0.0
    )
    final_gap = _gap_of(last_result)

    model = {
        "variables": len(builder.names),
        "binary_variables": int(
            np.count_nonzero(
                np.asarray(builder.integer, dtype=np.int8)
            )
        ),
        "constraints": len(builder.clb),
        "nonzeros": len(builder.vals),
        "naive_directed_arcs": naive_arcs,
        "kept_directed_arcs": kept_arcs,
        "pruned_arcs_precedence": pruned_precedence,
        "pruned_arcs_time_windows": pruned_time,
        "pruned_arcs_fixed_order": pruned_fixed,
        **preprocess_stats,
    }

    fully_proven = all_proven and len(stage_log) == len(stages)
    status = (
        "OPTIMAL_LEXICOGRAPHIC"
        if fully_proven
        else "LEXICOGRAPHIC_LIMIT_REACHED"
    )
    message = (
        "HiGHS staged lexicographic MILP v5; "
        f"{sum(1 for row in stage_log if row.get('proven_optimal'))}/"
        f"{len(stages)} stages proved optimal"
    )

    return SolveResult(
        status,
        True,
        (
            float(last_result.fun)
            if last_result.fun is not None
            else None
        ),
        final_gap,
        time.time() - started,
        message,
        schedule,
        unscheduled,
        {
            "engine": "highs_lexicographic_v5",
            "engine_revision": "v5",
            "objective_mode": objective_mode,
            "lexicographic_optimal": fully_proven,
            "lexicographic_stages": stage_log,
            "n_jobs": len(jobs),
            "scheduled_jobs": len(schedule),
            "unscheduled_jobs": len(unscheduled),
            "requested_batches": requested,
            "unscheduled_batches": missing_batches,
            "service_level_batches": (
                round(
                    (requested - missing_batches) / requested, 5
                )
                if requested
                else 1.0
            ),
            "total_tardiness_sec": round(total_tardiness, 3),
            "makespan_sec": round(max_end, 3),
            "by_machine": by_machine,
            "warnings": warnings,
            "model_size": model,
        },
    )
