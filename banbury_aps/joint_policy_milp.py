"""Reusable policy-objective variables for the joint-Q formulation.

This module keeps objective-specific algebra out of the quantity/timing and sequence
blocks.  It currently provides priority tardiness plus quantity-weighted emergency and
C-contamination expressions.  The staged solver owns the final lexicographic order.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Tuple

from .joint_quantity_milp import JointQuantityArtifacts
from .model_vnext import RouteOperation


@dataclass(frozen=True)
class JointPolicyMilpArtifacts:
    tardiness_var: Dict[Tuple[str, int], int]
    tardiness_expr: Dict[int, float]
    emergency_expr: Dict[int, float]
    contamination_expr: Dict[int, float]


def _finite_nonnegative(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be finite and non-negative")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError(f"{field} must be finite and non-negative")
    return parsed


def add_joint_policy_objective_model(
    *,
    builder: Any,
    joint: JointQuantityArtifacts,
    operations: Mapping[str, RouteOperation],
    plant: Mapping[str, Any],
    due_sec_by_product: Mapping[str, float],
    age_after_sec_by_operation: Mapping[str, float] | None,
    planning_horizon_sec: float,
) -> JointPolicyMilpArtifacts:
    """Add objective-support variables for the reviewed joint-Q policy.

    Final-priority tardiness is duration after its product due date at *usable* time::

        T[r,k] >= E[r,k] + age[r] - due[p] - M(1-Y[r,k])

    Inactive priorities have ``T=0``.  Minimizing the returned expression therefore
    reproduces the current runtime convention of summing lateness once per scheduled
    Final priority rather than multiplying seconds by quantity.

    Emergency and contamination penalties are quantity weighted and use native
    ``Q[r,k,m]`` directly, so no extra product variable is necessary.
    """
    if not isinstance(joint, JointQuantityArtifacts):
        raise ValueError("joint must be JointQuantityArtifacts")
    if not isinstance(operations, Mapping):
        raise ValueError("operations must be a mapping")
    if not isinstance(due_sec_by_product, Mapping):
        raise ValueError("due_sec_by_product must be a mapping")
    if not isinstance(plant, Mapping):
        raise ValueError("plant must be a mapping")
    ages = age_after_sec_by_operation or {}
    if not isinstance(ages, Mapping):
        raise ValueError("age_after_sec_by_operation must be a mapping")

    horizon = _finite_nonnegative(planning_horizon_sec, "planning_horizon_sec")
    if horizon <= 0:
        raise ValueError("planning_horizon_sec must be positive")

    rules = plant.get("rules", {}) or {}
    if not isinstance(rules, Mapping):
        raise ValueError("plant.rules must be a mapping")
    contamination_set = {
        str(value)
        for value in rules.get("c_contamination_penalty_compounds", ["BINVX"])
    }

    tardiness_var: Dict[Tuple[str, int], int] = {}
    tardiness_expr: Dict[int, float] = {}
    emergency_expr: Dict[int, float] = {}
    contamination_expr: Dict[int, float] = {}

    for op_id, operation in operations.items():
        if not isinstance(operation, RouteOperation) or str(operation.id) != str(op_id):
            raise ValueError(f"operations[{op_id!r}] has invalid identity/type")
        slots = joint.slot_ids_by_operation.get(op_id)
        if slots is None:
            raise ValueError(f"joint model has no slots for operation {op_id!r}")

        is_final = operation.stage_index == operation.stage_count - 1
        if is_final:
            if operation.product not in due_sec_by_product:
                raise ValueError(
                    f"missing due_sec_by_product for Final product {operation.product!r}"
                )
            due = _finite_nonnegative(
                due_sec_by_product[operation.product],
                f"due_sec_by_product[{operation.product!r}]",
            )
            age = _finite_nonnegative(
                ages.get(op_id, 0.0), f"age_after_sec_by_operation[{op_id!r}]"
            )

            for slot in slots:
                key = (op_id, int(slot))
                if key not in joint.y_var or key not in joint.end_var:
                    raise ValueError(f"joint artifacts incomplete for Final slot {key}")
                present = joint.y_var[key]
                end = joint.end_var[key]
                upper = max(0.0, horizon + age - due)
                tardiness = builder.var(
                    f"JTARD[{op_id},{slot}]", 0.0, max(1.0, upper)
                )
                tardiness_var[key] = tardiness
                tardiness_expr[tardiness] = 1.0

                # Inactive => tardiness zero.
                builder.le({tardiness: 1.0, present: -max(1.0, upper)}, 0.0)

                # Active => T >= usable_time - due.  The chosen M only needs to relax
                # the inactive end=0 case and is therefore due/age bound-derived.
                big_m = max(1.0, age - due, 0.0)
                builder.ge(
                    {
                        tardiness: 1.0,
                        end: -1.0,
                        present: -big_m,
                    },
                    age - due - big_m,
                )

        for slot in slots:
            for (candidate_op, candidate_slot, machine), q_variable in joint.q_var.items():
                if candidate_op != op_id or int(candidate_slot) != int(slot):
                    continue
                if operation.compound == "BINVX" and str(machine) == "C":
                    emergency_expr[q_variable] = emergency_expr.get(q_variable, 0.0) + 1.0
                if str(operation.stage_name).strip().lower() == "line rework" and str(machine) == "B":
                    emergency_expr[q_variable] = emergency_expr.get(q_variable, 0.0) + 1.0
                if str(machine) == "C" and operation.compound in contamination_set:
                    contamination_expr[q_variable] = contamination_expr.get(q_variable, 0.0) + 1.0

    return JointPolicyMilpArtifacts(
        tardiness_var=tardiness_var,
        tardiness_expr=tardiness_expr,
        emergency_expr=emergency_expr,
        contamination_expr=contamination_expr,
    )
