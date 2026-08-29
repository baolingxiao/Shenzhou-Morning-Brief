"""Idempotent proactive trigger evaluation.

The orchestrator decides whether further work is warranted.  It never imports
or calls Google Calendar and never treats natural-language output as state.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
import time as time_module
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from infrastructure.postgres.models import EventRecord
from neuralpal.life_loop.domain import new_id
from neuralpal.life_loop.locking import acquire_owner_lock
from neuralpal.proactive.domain import (
    DomainEventInput,
    InterventionContext,
    InterventionDecision,
    InterventionPriority,
    InterventionProposal,
    InterventionResult,
)
from neuralpal.proactive.events import ProactiveEventStore
from neuralpal.proactive.policy import DeterministicInterventionPolicy


EVALUATED_EVENT = "event.proactive_evaluated.v1"
AUTHORIZED_EVENT = "event.proactive_notification_authorized.v1"
SUPPRESSED_EVENT = "event.proactive_suppressed.v1"
PLAN_EVALUATION_EVENT = "event.proactive_plan_evaluation_requested.v1"
NO_ACTION_EVENT = "event.proactive_no_action.v1"


class ProactiveOrchestrator:
    def __init__(
        self,
        session: Session,
        *,
        daily_notification_limit: int = 3,
        emergency_cooldown_minutes: int = 15,
        policy: DeterministicInterventionPolicy | None = None,
    ) -> None:
        self.session = session
        self.store = ProactiveEventStore(session)
        self.daily_notification_limit = max(0, int(daily_notification_limit))
        self.emergency_cooldown = timedelta(minutes=max(1, int(emergency_cooldown_minutes)))
        self.policy = policy or DeterministicInterventionPolicy()

    def ingest_and_evaluate(
        self,
        trigger: DomainEventInput,
        context: InterventionContext,
        *,
        timezone_name: str = "UTC",
        now: datetime | None = None,
        persisted_event: EventRecord | None = None,
    ) -> InterventionResult:
        started = time_module.perf_counter()
        current = now or trigger.timestamp
        if persisted_event is None:
            normalized = self.store.normalize(trigger)
            event = normalized.record
            trigger_replayed = normalized.replayed
        else:
            if persisted_event.owner_id != trigger.owner_id:
                raise ValueError("persisted event owner does not match trigger owner")
            event = persisted_event
            trigger_replayed = False
        acquire_owner_lock(self.session, trigger.owner_id)
        decision_key = f"intervention:{trigger.owner_id}:{event.id}:{self.policy.version}"
        existing = self.store.repo.get_event_by_idempotency(trigger.owner_id, decision_key)
        if existing is not None:
            return self._result_from_event(existing, replayed=True)

        proposal = InterventionProposal(
            proposal_id=new_id(),
            trigger_event_id=event.id,
            reason=self._proposal_reason(trigger, context),
            urgency=context.urgency,
            consequence=context.consequence,
            confidence=context.confidence,
            expected_value=context.expected_value,
            interruption_cost=context.interruption_cost,
            requires_user_attention=context.requires_user_attention,
            recommended_action=context.recommended_action,
            expires_at=context.expires_at,
            dedupe_key=decision_key,
        )
        evaluation = self.policy.evaluate(context, now=current)
        day_start, day_end = self._day_bounds(current, timezone_name)
        budget_used = self.store.count_events(
            owner_id=trigger.owner_id,
            event_type=AUTHORIZED_EVENT,
            start_at=day_start,
            end_at=day_end,
        )
        decision = evaluation.decision
        reasons = list(evaluation.reason_codes)

        if decision == InterventionDecision.NOTIFY:
            if evaluation.priority == InterventionPriority.P0:
                if self._emergency_in_cooldown(trigger.owner_id, current):
                    decision = InterventionDecision.SUPPRESSED
                    reasons.append("emergency_cooldown")
            elif budget_used >= self.daily_notification_limit:
                decision = InterventionDecision.SUPPRESSED
                reasons.append("daily_notification_budget_exhausted")

        evaluation_key = f"evaluation:{trigger.owner_id}:{event.id}:{self.policy.version}"
        self.store.append_derived(
            owner_id=trigger.owner_id,
            event_type=EVALUATED_EVENT,
            dedupe_key=evaluation_key,
            occurred_at=current,
            causation_id=event.id,
            correlation_id=event.correlation_id,
            subject_type="intervention_proposal",
            subject_id=proposal.proposal_id,
            sensitivity=event.sensitivity,
            payload={
                "trigger_event_id": event.id,
                "proposal_id": proposal.proposal_id,
                "priority": evaluation.priority.value,
                "score": evaluation.score,
                "reason_codes": reasons,
                "policy_version": self.policy.version,
                "latency_ms": round((time_module.perf_counter() - started) * 1000.0, 3),
            },
        )
        decision_type = {
            InterventionDecision.NOTIFY: AUTHORIZED_EVENT,
            InterventionDecision.SUPPRESSED: SUPPRESSED_EVENT,
            InterventionDecision.EVALUATE_PLAN: PLAN_EVALUATION_EVENT,
            InterventionDecision.NO_ACTION: NO_ACTION_EVENT,
        }[decision]
        if decision == InterventionDecision.NOTIFY:
            budget_used += 1
        decision_event = self.store.append_derived(
            owner_id=trigger.owner_id,
            event_type=decision_type,
            dedupe_key=decision_key,
            occurred_at=current,
            causation_id=event.id,
            correlation_id=event.correlation_id,
            subject_type="intervention_proposal",
            subject_id=proposal.proposal_id,
            sensitivity=event.sensitivity,
            payload={
                "trigger_event_id": event.id,
                "proposal_id": proposal.proposal_id,
                "priority": evaluation.priority.value,
                "decision": decision.value,
                "reason_codes": reasons,
                "notification_budget_used": budget_used,
                "notification_budget_limit": self.daily_notification_limit,
                "policy_version": self.policy.version,
            },
        ).record
        return InterventionResult(
            trigger_event_id=event.id,
            proposal_id=proposal.proposal_id,
            priority=evaluation.priority,
            decision=decision,
            reason_codes=reasons,
            replayed=trigger_replayed,
            notification_budget_used=budget_used,
            notification_budget_limit=self.daily_notification_limit,
            decision_event_id=decision_event.id,
        )

    def _emergency_in_cooldown(self, owner_id: str, current: datetime) -> bool:
        rows = list(self.session.scalars(
            select(EventRecord).where(
                EventRecord.owner_id == owner_id,
                EventRecord.event_type == AUTHORIZED_EVENT,
                EventRecord.occurred_at >= current - self.emergency_cooldown,
                EventRecord.occurred_at < current,
            ).order_by(EventRecord.occurred_at.desc()).limit(20)
        ))
        return any(str((row.payload or {}).get("priority") or "") == InterventionPriority.P0.value for row in rows)

    @staticmethod
    def _day_bounds(current: datetime, timezone_name: str) -> tuple[datetime, datetime]:
        try:
            zone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("invalid timezone") from exc
        local = current.astimezone(zone)
        start = datetime.combine(local.date(), time.min, tzinfo=zone)
        return start, start + timedelta(days=1)

    @staticmethod
    def _proposal_reason(trigger: DomainEventInput, context: InterventionContext) -> str:
        return (
            f"{trigger.event_type}: urgency={context.urgency:.2f}, "
            f"consequence={context.consequence:.2f}, confidence={context.confidence:.2f}"
        )

    @staticmethod
    def _result_from_event(event: EventRecord, *, replayed: bool) -> InterventionResult:
        payload: dict[str, Any] = dict(event.payload or {})
        return InterventionResult(
            trigger_event_id=str(payload.get("trigger_event_id") or event.causation_id or ""),
            proposal_id=str(payload.get("proposal_id") or event.subject_id or ""),
            priority=InterventionPriority(str(payload.get("priority") or "P3")),
            decision=InterventionDecision(str(payload.get("decision") or "NO_ACTION")),
            reason_codes=[str(value) for value in list(payload.get("reason_codes") or [])],
            replayed=replayed,
            notification_budget_used=int(payload.get("notification_budget_used") or 0),
            notification_budget_limit=int(payload.get("notification_budget_limit") or 3),
            decision_event_id=event.id,
        )


__all__ = [
    "AUTHORIZED_EVENT",
    "EVALUATED_EVENT",
    "NO_ACTION_EVENT",
    "PLAN_EVALUATION_EVENT",
    "SUPPRESSED_EVENT",
    "ProactiveOrchestrator",
]
