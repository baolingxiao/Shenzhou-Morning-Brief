"""Durable, content-free Phase 4 metrics and cost counters."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from infrastructure.postgres.models import DailyBriefRecord, EventRecord, SchedulePlanRecord
from neuralpal.life_loop.domain import new_id
from neuralpal.proactive.defer import DEFER_ASSESSED_EVENT
from neuralpal.proactive.events import ProactiveEventStore
from neuralpal.proactive.notifications import (
    NOTIFICATION_CREATED_EVENT,
    NOTIFICATION_DELIVERED_EVENT,
    NOTIFICATION_REACTION_EVENT,
)
from neuralpal.proactive.orchestrator import AUTHORIZED_EVENT, EVALUATED_EVENT, SUPPRESSED_EVENT


FAKE_COMPLETION_DETECTED_EVENT = "event.quality_fake_completion_detected.v1"
WRONG_MUTATION_DETECTED_EVENT = "event.quality_wrong_mutation_detected.v1"


def record_quality_violation(
    session: Session,
    *,
    owner_id: str,
    event_type: str,
    occurred_at: datetime,
    subject_type: str,
    subject_id: str,
    details: dict[str, object] | None = None,
) -> EventRecord:
    if event_type not in {FAKE_COMPLETION_DETECTED_EVENT, WRONG_MUTATION_DETECTED_EVENT}:
        raise ValueError("unsupported quality violation type")
    trace_id = new_id()
    return ProactiveEventStore(session).append_derived(
        owner_id=owner_id,
        event_type=event_type,
        dedupe_key=f"quality:{owner_id}:{event_type}:{trace_id}",
        occurred_at=occurred_at,
        causation_id=trace_id,
        correlation_id=trace_id,
        subject_type=subject_type,
        subject_id=subject_id,
        payload=dict(details or {}),
        sensitivity="sensitive",
        source="quality_guard",
    ).record


def proactive_metrics(
    session: Session,
    *,
    owner_id: str,
    metric_date: date,
    timezone_name: str,
) -> dict[str, object]:
    zone = ZoneInfo(timezone_name)
    start = datetime.combine(metric_date, time.min, tzinfo=zone)
    end = start + timedelta(days=1)
    rows = list(session.scalars(select(EventRecord).where(
        EventRecord.owner_id == owner_id,
        EventRecord.occurred_at >= start,
        EventRecord.occurred_at < end,
    )))
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.event_type] = counts.get(row.event_type, 0) + 1
    reactions = [
        str((row.payload or {}).get("reaction") or "")
        for row in rows
        if row.event_type == NOTIFICATION_REACTION_EVENT
    ]
    evaluations = [
        float((row.payload or {}).get("latency_ms") or 0.0)
        for row in rows
        if row.event_type == EVALUATED_EVENT
    ]
    cost_rows = [
        dict(row.payload or {}) for row in rows if row.event_type == "event.proactive_cost_recorded.v1"
    ]
    delivered = counts.get(NOTIFICATION_DELIVERED_EVENT, 0)
    accepted = reactions.count("ACCEPT")
    rejected = reactions.count("REJECT")
    delivered_briefs = list(session.scalars(select(DailyBriefRecord).where(
        DailyBriefRecord.owner_id == owner_id,
        DailyBriefRecord.brief_date == metric_date,
        DailyBriefRecord.delivered_at.is_not(None),
    )))
    opened_briefs = sum(row.opened_at is not None for row in delivered_briefs)
    plans = list(session.scalars(select(SchedulePlanRecord).where(
        SchedulePlanRecord.owner_id == owner_id,
        SchedulePlanRecord.plan_date == metric_date,
    )))
    life_balance_violations = sum(
        max(0, int(dict((row.proposal_json or {}).get("metrics") or {}).get("critical_life_balance_violation") or 0))
        for row in plans
    )
    news_relevance_rows = [
        float(row.get("news_relevance") or 0.0)
        for row in cost_rows
        if int(row.get("news_items") or 0) > 0
    ]
    return {
        "date": metric_date.isoformat(),
        "proactive_trigger_count": counts.get(EVALUATED_EVENT, 0),
        "intervention_count": counts.get(AUTHORIZED_EVENT, 0),
        "suppressed_intervention_count": counts.get(SUPPRESSED_EVENT, 0),
        "duplicate_notification_count": max(0, counts.get(NOTIFICATION_CREATED_EVENT, 0) - len({
            str((row.payload or {}).get("notification_id") or "")
            for row in rows if row.event_type == NOTIFICATION_CREATED_EVENT
        })),
        "notification_budget_used": counts.get(AUTHORIZED_EVENT, 0),
        "notification_accept_rate": round(accepted / delivered, 4) if delivered else 0.0,
        "notification_reject_rate": round(rejected / delivered, 4) if delivered else 0.0,
        "defer_escalation_count": sum(
            str((row.payload or {}).get("strategy") or "") in {"SHRINK", "SPLIT", "ESCALATE", "ASK_WHY"}
            for row in rows if row.event_type == DEFER_ASSESSED_EVENT
        ),
        "life_balance_violation_count": life_balance_violations,
        "state_inference_count": counts.get("event.behavioral_state_signal.v1", 0),
        "state_override_count": counts.get("event.user_state_changed.v1", 0),
        "morning_brief_delivery": len(delivered_briefs),
        "morning_brief_open_rate": round(opened_briefs / len(delivered_briefs), 4) if delivered_briefs else 0.0,
        "news_item_count": sum(int(row.get("news_items") or 0) for row in cost_rows),
        "news_relevance": round(sum(news_relevance_rows) / len(news_relevance_rows), 4) if news_relevance_rows else 0.0,
        "fake_completion_count": counts.get(FAKE_COMPLETION_DETECTED_EVENT, 0),
        "wrong_mutation_count": counts.get(WRONG_MUTATION_DETECTED_EVENT, 0),
        "proactive_evaluation_latency_ms": {
            "count": len(evaluations),
            "max": round(max(evaluations), 3) if evaluations else 0.0,
            "average": round(sum(evaluations) / len(evaluations), 3) if evaluations else 0.0,
        },
        "cost": {
            "llm_calls": sum(int(row.get("llm_calls") or 0) for row in cost_rows),
            "tokens": sum(int(row.get("tokens") or 0) for row in cost_rows),
            "news_retrieval_calls": sum(int(row.get("news_retrieval_calls") or 0) for row in cost_rows),
            "knowledge_retrieval_calls": sum(int(row.get("knowledge_retrieval_calls") or 0) for row in cost_rows),
            "background_evaluations": len(evaluations),
        },
    }


__all__ = [
    "FAKE_COMPLETION_DETECTED_EVENT",
    "WRONG_MUTATION_DETECTED_EVENT",
    "proactive_metrics",
    "record_quality_violation",
]
