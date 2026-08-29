"""Deterministic interruption policy for proactive proposals."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from neuralpal.proactive.domain import (
    InterventionContext,
    InterventionDecision,
    InterventionPriority,
    WorkingMode,
)


@dataclass(frozen=True)
class PolicyEvaluation:
    priority: InterventionPriority
    decision: InterventionDecision
    score: float
    reason_codes: tuple[str, ...]


class DeterministicInterventionPolicy:
    """Decide interruption value without an LLM or external provider."""

    version = "phase4-policy-v1"

    def evaluate(self, context: InterventionContext, *, now: datetime) -> PolicyEvaluation:
        reasons: list[str] = []
        if context.expires_at is not None and context.expires_at <= now:
            return PolicyEvaluation(
                InterventionPriority.P3,
                InterventionDecision.SUPPRESSED,
                0.0,
                ("proposal_expired",),
            )

        deadline_boost = 0.0
        if context.deadline_distance_minutes is not None:
            if context.deadline_distance_minutes <= 120:
                deadline_boost = 0.18
                reasons.append("deadline_within_2h")
            elif context.deadline_distance_minutes <= 24 * 60:
                deadline_boost = 0.10
                reasons.append("deadline_today")
            elif context.deadline_distance_minutes <= 48 * 60:
                deadline_boost = 0.04
                reasons.append("deadline_within_48h")

        score = (
            context.urgency * 0.28
            + context.consequence * 0.24
            + context.expected_value * 0.20
            + context.confidence * 0.18
            - context.interruption_cost * 0.15
            + deadline_boost
        )
        score = round(max(0.0, min(score, 1.0)), 4)

        emergency = (
            context.deadline_distance_minutes is not None
            and context.deadline_distance_minutes <= 120
            and context.consequence >= 0.85
            and context.confidence >= 0.70
        )
        if emergency:
            priority = InterventionPriority.P0
            reasons.append("serious_deadline_risk")
        elif score >= 0.72:
            priority = InterventionPriority.P1
            reasons.append("important_today")
        elif score >= 0.43:
            priority = InterventionPriority.P2
            reasons.append("useful_nonurgent")
        else:
            priority = InterventionPriority.P3
            reasons.append("informational_low_value")

        if context.user_already_knows:
            return PolicyEvaluation(priority, InterventionDecision.SUPPRESSED, score, tuple([*reasons, "user_already_knows"]))
        if context.confidence < 0.45:
            return PolicyEvaluation(priority, InterventionDecision.SUPPRESSED, score, tuple([*reasons, "confidence_below_threshold"]))
        if not context.requires_user_attention:
            return PolicyEvaluation(priority, InterventionDecision.NO_ACTION, score, tuple([*reasons, "no_user_attention_required"]))
        if context.quiet_hours and priority != InterventionPriority.P0:
            return PolicyEvaluation(priority, InterventionDecision.SUPPRESSED, score, tuple([*reasons, "quiet_hours"]))
        if context.current_state == WorkingMode.RECOVERY and priority in {
            InterventionPriority.P2,
            InterventionPriority.P3,
        }:
            return PolicyEvaluation(priority, InterventionDecision.SUPPRESSED, score, tuple([*reasons, "recovery_protected"]))
        if priority == InterventionPriority.P3:
            return PolicyEvaluation(priority, InterventionDecision.SUPPRESSED, score, tuple(reasons))

        action = context.recommended_action.upper()
        decision = (
            InterventionDecision.EVALUATE_PLAN
            if action in {"EVALUATE_PLAN", "REPLAN", "PLAN"}
            else InterventionDecision.NOTIFY
        )
        return PolicyEvaluation(priority, decision, score, tuple(reasons))


__all__ = ["DeterministicInterventionPolicy", "PolicyEvaluation"]
