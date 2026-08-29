"""Persistent proactive notification delivery and reaction projections."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from infrastructure.postgres.models import EventRecord
from neuralpal.execution_receipts import FAILED, SUCCESS, make_execution_receipt
from neuralpal.life_loop.domain import new_id
from neuralpal.proactive.domain import InterventionDecision, InterventionResult, NotificationReaction
from neuralpal.proactive.events import ProactiveEventStore


NOTIFICATION_CREATED_EVENT = "event.proactive_notification_created.v1"
NOTIFICATION_DELIVERED_EVENT = "event.proactive_notification_delivered.v1"
NOTIFICATION_FAILED_EVENT = "event.proactive_notification_failed.v1"
NOTIFICATION_REACTION_EVENT = "event.proactive_notification_reaction.v1"


InAppSender = Callable[[str, str, str, dict[str, object]], bool]
_SENDER_LOCK = threading.Lock()
_IN_APP_SENDER: InAppSender | None = None


def register_in_app_sender(sender: InAppSender | None) -> None:
    global _IN_APP_SENDER
    with _SENDER_LOCK:
        _IN_APP_SENDER = sender


@dataclass(frozen=True)
class NotificationDelivery:
    notification_id: str
    status: str
    receipt: dict[str, object]
    replayed: bool = False


class ProactiveNotificationService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.events = ProactiveEventStore(session)

    def deliver_in_app(
        self,
        *,
        owner_id: str,
        intervention: InterventionResult,
        title: str,
        body: str,
        now: datetime,
        actions: tuple[NotificationReaction, ...] = (
            NotificationReaction.ACCEPT,
            NotificationReaction.DEFER,
            NotificationReaction.REJECT,
            NotificationReaction.ASK_WHY,
        ),
        payload: dict[str, object] | None = None,
    ) -> NotificationDelivery:
        if str(intervention.decision) != InterventionDecision.NOTIFY.value:
            receipt = make_execution_receipt(
                "REMINDER_CREATE",
                result=FAILED,
                entity_id=intervention.proposal_id,
                local_result=FAILED,
                external_result="NOT_ATTEMPTED",
                error="intervention was not authorized for notification",
            )
            return NotificationDelivery(intervention.proposal_id, "not_authorized", receipt)
        notification_id = intervention.proposal_id
        create_key = f"notification:{owner_id}:{notification_id}:in_app"
        created = self.events.append_derived(
            owner_id=owner_id,
            event_type=NOTIFICATION_CREATED_EVENT,
            dedupe_key=create_key,
            occurred_at=now,
            causation_id=intervention.decision_event_id or intervention.trigger_event_id,
            correlation_id=intervention.trigger_event_id,
            subject_type="proactive_notification",
            subject_id=notification_id,
            payload={
                "notification_id": notification_id,
                "trigger_event_id": intervention.trigger_event_id,
                "title": str(title)[:160],
                "body": str(body)[:1200],
                "priority": str(intervention.priority),
                "reason_codes": list(intervention.reason_codes),
                "channel": "in_app",
                "actions": [str(value) for value in actions],
                "data": dict(payload or {}),
            },
        )
        delivered_key = f"delivery:{owner_id}:{notification_id}:in_app"
        prior_delivery = self.events.repo.get_event_by_idempotency(owner_id, delivered_key)
        if prior_delivery is not None:
            prior_payload = dict(prior_delivery.payload or {})
            receipt = dict(prior_payload.get("receipt") or {})
            status = str(prior_payload.get("status") or "").casefold()
            if status not in {"delivered", "failed"}:
                status = (
                    "delivered"
                    if prior_delivery.event_type == NOTIFICATION_DELIVERED_EVENT
                    else "failed"
                )
            return NotificationDelivery(notification_id, status, receipt, True)

        with _SENDER_LOCK:
            sender = _IN_APP_SENDER
        error = ""
        try:
            delivered = bool(sender and sender(owner_id, title, body, dict(payload or {})))
            if sender is None:
                error = "in-app sender is not registered"
            elif not delivered:
                error = "in-app sender rejected delivery"
        except Exception as exc:
            delivered = False
            error = str(exc)[:500]
        receipt = make_execution_receipt(
            "REMINDER_CREATE",
            result=SUCCESS if delivered else FAILED,
            entity_id=notification_id,
            local_result=SUCCESS,
            external_result=SUCCESS if delivered else FAILED,
            error=error or None,
            details={"resource": "ProactiveNotification", "channel": "in_app"},
        )
        self.events.append_derived(
            owner_id=owner_id,
            event_type=NOTIFICATION_DELIVERED_EVENT if delivered else NOTIFICATION_FAILED_EVENT,
            dedupe_key=delivered_key,
            occurred_at=now,
            causation_id=created.record.id,
            correlation_id=intervention.trigger_event_id,
            subject_type="proactive_notification",
            subject_id=notification_id,
            payload={
                "notification_id": notification_id,
                "channel": "in_app",
                "status": "delivered" if delivered else "failed",
                "receipt": receipt,
            },
        )
        return NotificationDelivery(notification_id, "delivered" if delivered else "failed", receipt)

    def react(
        self,
        *,
        owner_id: str,
        notification_id: str,
        reaction: NotificationReaction,
        request_id: str,
        now: datetime,
    ) -> tuple[EventRecord, bool]:
        created = self.session.scalar(select(EventRecord).where(
            EventRecord.owner_id == owner_id,
            EventRecord.event_type == NOTIFICATION_CREATED_EVENT,
            EventRecord.subject_id == notification_id,
        ).limit(1))
        if created is None:
            raise LookupError("notification not found")
        result = self.events.append_derived(
            owner_id=owner_id,
            event_type=NOTIFICATION_REACTION_EVENT,
            dedupe_key=f"notification-reaction:{owner_id}:{notification_id}:{request_id}",
            occurred_at=now,
            causation_id=created.id,
            correlation_id=created.correlation_id,
            subject_type="proactive_notification",
            subject_id=notification_id,
            payload={
                "notification_id": notification_id,
                "reaction": reaction.value,
            },
        )
        return result.record, result.replayed

    def list_notifications(self, *, owner_id: str, limit: int = 50) -> list[dict[str, object]]:
        created = self.events.list_events(
            owner_id=owner_id,
            event_types=(NOTIFICATION_CREATED_EVENT,),
            limit=limit,
        )
        ids = {str((row.payload or {}).get("notification_id") or row.subject_id or "") for row in created}
        related = list(self.session.scalars(select(EventRecord).where(
            EventRecord.owner_id == owner_id,
            EventRecord.subject_type == "proactive_notification",
            EventRecord.subject_id.in_(ids) if ids else EventRecord.id == "",
            EventRecord.event_type.in_((
                NOTIFICATION_DELIVERED_EVENT,
                NOTIFICATION_FAILED_EVENT,
                NOTIFICATION_REACTION_EVENT,
            )),
        ).order_by(EventRecord.occurred_at.asc(), EventRecord.id.asc())))
        delivery_by_id: dict[str, EventRecord] = {}
        reaction_by_id: dict[str, EventRecord] = {}
        for row in related:
            key = str(row.subject_id or "")
            if row.event_type in {NOTIFICATION_DELIVERED_EVENT, NOTIFICATION_FAILED_EVENT}:
                delivery_by_id[key] = row
            elif row.event_type == NOTIFICATION_REACTION_EVENT:
                reaction_by_id[key] = row
        result = []
        for row in created:
            payload = dict(row.payload or {})
            notification_id = str(payload.get("notification_id") or row.subject_id or "")
            delivery = delivery_by_id.get(notification_id)
            reaction = reaction_by_id.get(notification_id)
            result.append({
                "id": notification_id,
                "title": str(payload.get("title") or "沈昼提醒"),
                "body": str(payload.get("body") or ""),
                "priority": str(payload.get("priority") or "P2"),
                "reason_codes": list(payload.get("reason_codes") or []),
                "actions": list(payload.get("actions") or []),
                "data": dict(payload.get("data") or {}),
                "created_at": row.occurred_at.isoformat(),
                "delivery_status": str((delivery.payload or {}).get("status") or "pending") if delivery else "pending",
                "reaction": str((reaction.payload or {}).get("reaction") or "") if reaction else "",
                "reacted_at": reaction.occurred_at.isoformat() if reaction else None,
            })
        return result


__all__ = [
    "NOTIFICATION_CREATED_EVENT",
    "NOTIFICATION_DELIVERED_EVENT",
    "NOTIFICATION_FAILED_EVENT",
    "NOTIFICATION_REACTION_EVENT",
    "NotificationDelivery",
    "ProactiveNotificationService",
    "register_in_app_sender",
]
