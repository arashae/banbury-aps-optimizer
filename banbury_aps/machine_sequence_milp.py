"""Machine sequencing block for joint-Q priority slots.

Active priorities assigned to one mixer form a single source-to-sink path. Directed
adjacency arcs carry the reviewed pairwise transition setup and impose non-overlap.
Positive processing duration eliminates disconnected directed cycles once every active
node has exactly one predecessor/successor or the unique source/sink boundary.

The block also propagates the reviewed heavy-weighing state along the selected path:
Master-2 resets the state, a heavy compound sets it, and scheduling another heavy while
the state is already set counts one weighing-relief violation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Set, Tuple

from .joint_quantity_milp import JointQuantityArtifacts
from .model_vnext import RouteOperation, setup_seconds, tight_sequence_big_m


Node = Tuple[str, int]
ForbiddenArc = Tuple[str, str, int, str, int]


@dataclass(frozen=True)
class MachineSequenceArtifacts:
    arc_var: Dict[Tuple[str, str, int, str, int], int]
    source_var: Dict[Tuple[str, str, int], int]
    sink_var: Dict[Tuple[str, str, int], int]
    use_machine_var: Dict[str, int]
    setup_expr: Dict[int, float]
    weighing_relief_expr: Dict[int, float]
    heavy_adjacency_expr: Dict[int, float]


def _is_master2(stage_name: str) -> bool:
    normalized = str(stage_name).strip().lower().replace("_", " ")
    return normalized in {"master 2", "master2", "m2"}


def add_machine_sequence_model(
    *,
    builder: Any,
    joint: JointQuantityArtifacts,
    operations: Mapping[str, RouteOperation],
    machines: Sequence[str],
    plant: Mapping[str, Any],
    horizon_sec: float,
    earliest_start_by_operation: Mapping[str, float] | None = None,
    forbidden_arcs: Set[ForbiddenArc] | None = None,
) -> MachineSequenceArtifacts:
    """Create one optional Hamiltonian path over assigned priority slots per machine.

    For every assigned node ``i`` on machine ``m``::

        src_i + sum_j arc[j,i,m] = X[i,m]
        sink_i + sum_j arc[i,j,m] = X[i,m]

    and each used machine has exactly one source and one sink. When ``arc[i,j,m]=1``::

        S_j >= E_i + setup(compound_i, compound_j, m)

    with a bound-derived pair-specific Big-M. Technology/material precedence remains
    a separate block; callers may pass ``forbidden_arcs`` to remove directions known
    impossible from route reachability or fixed commitments.

    The heavy state is propagated only through selected arcs. A source starts with
    state zero. Master-2 clears it; a heavy recipe sets it; ordinary recipes preserve
    it. For a heavy node, ``state_before`` is therefore the exact soft violation flag
    used by the reviewed weighing-relief objective.
    """
    horizon = float(horizon_sec)
    if horizon <= 0:
        raise ValueError("horizon_sec must be positive")
    machine_list = tuple(dict.fromkeys(str(machine) for machine in machines))
    if not machine_list:
        raise ValueError("machines must not be empty")
    earliest = dict(earliest_start_by_operation or {})
    forbidden = set(forbidden_arcs or set())

    node_operation: Dict[Node, RouteOperation] = {}
    for op_id, slots in joint.slot_ids_by_operation.items():
        operation = operations.get(op_id)
        if not isinstance(operation, RouteOperation):
            raise ValueError(f"missing/invalid operation {op_id!r}")
        for slot in slots:
            node_operation[op_id, int(slot)] = operation

    arc_var: Dict[ForbiddenArc, int] = {}
    source_var: Dict[Tuple[str, str, int], int] = {}
    sink_var: Dict[Tuple[str, str, int], int] = {}
    use_machine_var: Dict[str, int] = {}
    setup_expr: Dict[int, float] = {}
    weighing_relief_expr: Dict[int, float] = {}
    heavy_adjacency_expr: Dict[int, float] = {}

    rules = plant.get("rules", {}) if isinstance(plant, Mapping) else {}
    if not isinstance(rules, Mapping):
        raise ValueError("plant.rules must be a mapping")
    heavy = {
        str(value)
        for value in (
            rules.get("weighing_heavy_masters", rules.get("avoid_consecutive_on_A", []))
            or []
        )
    }

    for machine in machine_list:
        candidates = sorted(
            [
                (op_id, slot)
                for (op_id, slot, candidate_machine) in joint.x_var
                if str(candidate_machine) == machine
            ]
        )
        if not candidates:
            continue

        use = builder.var(f"SEQ_USE[{machine}]", 0.0, 1.0, integer=True)
        use_machine_var[machine] = use
        source_sum = {use: -1.0}
        sink_sum = {use: -1.0}
        incoming: Dict[Node, Dict[int, float]] = {}
        outgoing: Dict[Node, Dict[int, float]] = {}
        state_before: Dict[Node, int] = {}
        state_after: Dict[Node, int] = {}

        for op_id, slot in candidates:
            x = joint.x_var[op_id, slot, machine]
            src = builder.var(
                f"SEQ_SRC[{machine},{op_id},{slot}]", 0.0, 1.0, integer=True
            )
            snk = builder.var(
                f"SEQ_SNK[{machine},{op_id},{slot}]", 0.0, 1.0, integer=True
            )
            before = builder.var(
                f"SEQ_HEAVY_BEFORE[{machine},{op_id},{slot}]", 0.0, 1.0, integer=True
            )
            after = builder.var(
                f"SEQ_HEAVY_AFTER[{machine},{op_id},{slot}]", 0.0, 1.0, integer=True
            )
            source_var[machine, op_id, slot] = src
            sink_var[machine, op_id, slot] = snk
            state_before[op_id, slot] = before
            state_after[op_id, slot] = after
            source_sum[src] = 1.0
            sink_sum[snk] = 1.0
            incoming[op_id, slot] = {src: 1.0, x: -1.0}
            outgoing[op_id, slot] = {snk: 1.0, x: -1.0}

            builder.le({before: 1.0, x: -1.0}, 0.0)
            builder.le({after: 1.0, x: -1.0}, 0.0)
            # The first selected node on a machine has no unresolved heavy predecessor.
            builder.le({before: 1.0, src: 1.0}, 1.0)

            operation = node_operation[op_id, slot]
            if _is_master2(operation.stage_name):
                builder.eq({after: 1.0}, 0.0)
            elif operation.compound in heavy:
                builder.eq({after: 1.0, x: -1.0}, 0.0)
                weighing_relief_expr[before] = 1.0
            else:
                builder.eq({after: 1.0, before: -1.0}, 0.0)

        builder.eq(source_sum, 0.0)
        builder.eq(sink_sum, 0.0)
        assignment_sum = {
            joint.x_var[op_id, slot, machine]: 1.0 for op_id, slot in candidates
        }
        # use <= assigned_count <= N*use
        builder.le({use: 1.0, **{var: -coef for var, coef in assignment_sum.items()}}, 0.0)
        upper_use = dict(assignment_sum)
        upper_use[use] = -float(len(candidates))
        builder.le(upper_use, 0.0)

        for left_op, left_slot in candidates:
            left_operation = node_operation[left_op, left_slot]
            left_x = joint.x_var[left_op, left_slot, machine]
            for right_op, right_slot in candidates:
                if (left_op, left_slot) == (right_op, right_slot):
                    continue
                arc_key: ForbiddenArc = (
                    machine,
                    left_op,
                    left_slot,
                    right_op,
                    right_slot,
                )
                if arc_key in forbidden:
                    continue

                right_operation = node_operation[right_op, right_slot]
                right_x = joint.x_var[right_op, right_slot, machine]
                setup = float(
                    setup_seconds(
                        left_operation.compound,
                        right_operation.compound,
                        machine,
                        plant,
                    )
                )
                arc = builder.var(
                    f"SEQ_ARC[{machine},{left_op},{left_slot}->{right_op},{right_slot}]",
                    0.0,
                    1.0,
                    integer=True,
                )
                arc_var[arc_key] = arc
                incoming[right_op, right_slot][arc] = 1.0
                outgoing[left_op, left_slot][arc] = 1.0
                builder.le({arc: 1.0, left_x: -1.0}, 0.0)
                builder.le({arc: 1.0, right_x: -1.0}, 0.0)

                # An inactive successor has start=0 even if its active release
                # is positive. The relaxation must cover that zero state.
                big_m = tight_sequence_big_m(
                    predecessor_latest_end=horizon,
                    successor_earliest_start=0.0,
                    setup_sec=setup,
                )
                builder.ge(
                    {
                        joint.start_var[right_op, right_slot]: 1.0,
                        joint.end_var[left_op, left_slot]: -1.0,
                        arc: -big_m,
                    },
                    setup - big_m,
                )

                # Selected adjacency propagates the unresolved-heavy state exactly.
                left_after = state_after[left_op, left_slot]
                right_before = state_before[right_op, right_slot]
                builder.le(
                    {right_before: 1.0, left_after: -1.0, arc: 1.0},
                    1.0,
                )
                builder.ge(
                    {right_before: 1.0, left_after: -1.0, arc: -1.0},
                    -1.0,
                )

                if setup:
                    setup_expr[arc] = setup
                if (
                    left_operation.compound in heavy
                    and right_operation.compound in heavy
                ):
                    heavy_adjacency_expr[arc] = 1.0

        for node in candidates:
            builder.eq(incoming[node], 0.0)
            builder.eq(outgoing[node], 0.0)

    return MachineSequenceArtifacts(
        arc_var=arc_var,
        source_var=source_var,
        sink_var=sink_var,
        use_machine_var=use_machine_var,
        setup_expr=setup_expr,
        weighing_relief_expr=weighing_relief_expr,
        heavy_adjacency_expr=heavy_adjacency_expr,
    )
