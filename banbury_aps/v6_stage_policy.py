"""Lexicographic stage contract for the opt-in exact-v6 solver.

Keeping ordering in one helper prevents the orchestration from silently drifting away
from the reviewed policy as new MILP objective blocks are added.
"""

from __future__ import annotations

from typing import Dict, Mapping, Sequence, Tuple

from .joint_checkpoint_milp import JointCheckpointMilpArtifacts
from .joint_policy_milp import JointPolicyMilpArtifacts
from .machine_sequence_milp import MachineSequenceArtifacts


Stage = Tuple[str, Dict[int, float]]


def exact_v6_stages(
    *,
    checkpoint: JointCheckpointMilpArtifacts,
    policy: JointPolicyMilpArtifacts,
    sequence: MachineSequenceArtifacts,
    makespan_var: int,
    negative_production_utility_expr: Mapping[int, float] | None = None,
    extension_cost_expr: Mapping[int, float] | None = None,
    machine_change_expr: Mapping[int, float] | None = None,
    start_deviation_expr: Mapping[int, float] | None = None,
) -> Sequence[Stage]:
    """Return the reviewed v6 stage order, retaining zero/unimplemented hooks.

    The semantic order is intentionally explicit:

    service shortage -> fairness -> checkpoint recovery -> production utility ->
    tardiness -> extension -> emergency -> contamination -> weighing relief ->
    heavy adjacency -> machine changes -> start deviation -> setup -> makespan.

    Optional expressions default to empty mappings.  The staged solver can therefore
    log them as trivial-zero today and activate them later without reordering the
    already implemented objectives.
    """
    if not isinstance(checkpoint, JointCheckpointMilpArtifacts):
        raise ValueError("checkpoint must be JointCheckpointMilpArtifacts")
    if not isinstance(policy, JointPolicyMilpArtifacts):
        raise ValueError("policy must be JointPolicyMilpArtifacts")
    if not isinstance(sequence, MachineSequenceArtifacts):
        raise ValueError("sequence must be MachineSequenceArtifacts")

    return [
        ("total_service_shortage_batches", dict(checkpoint.eod_shortage_expr)),
        ("max_shortage_ratio", {checkpoint.fairness_var: 1.0}),
        (
            "checkpoint_recovery_right_endpoint_batch_seconds",
            dict(checkpoint.recovery_right_expr),
        ),
        (
            "negative_production_utility",
            dict(negative_production_utility_expr or {}),
        ),
        ("total_tardiness_sec", dict(policy.tardiness_expr)),
        ("extension_cost", dict(extension_cost_expr or {})),
        ("emergency_batches", dict(policy.emergency_expr)),
        ("c_contamination_batches", dict(policy.contamination_expr)),
        ("weighing_relief_violations", dict(sequence.weighing_relief_expr)),
        ("heavy_adjacencies", dict(sequence.heavy_adjacency_expr)),
        ("baseline_machine_changes", dict(machine_change_expr or {})),
        ("baseline_start_deviation_sec", dict(start_deviation_expr or {})),
        ("sequence_setup_sec", dict(sequence.setup_expr)),
        ("makespan_sec", {int(makespan_var): 1.0}),
    ]
