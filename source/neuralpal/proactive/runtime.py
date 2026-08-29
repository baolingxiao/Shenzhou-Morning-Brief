"""Time-trigger adapter for Wake/Morning Brief and evening completion."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from infrastructure.postgres.models import DailyBriefRecord, EventRecord, SchedulePlanRecord, TaskRecord, UserPreferenceRecord
from infrastructure.postgres.session import session_scope
from neuralpal.config import get_settings
from neuralpal.proactive.domain import (
    DomainEventInput,
    DomainEventType,
    InterventionContext,
    InterventionDecision,
    NotificationReaction,
    WakeConfiguration,
)
from neuralpal.proactive.events import ProactiveEventStore
from neuralpal.proactive.human_state import BehavioralStateService, HumanStateEngine
from neuralpal.proactive.morning_brief import MorningBriefService, WAKE_CONFIG_KEY, WakeConfigurationService
from neuralpal.proactive.notifications import ProactiveNotificationService
from neuralpal.proactive.orchestrator import ProactiveOrchestrator
from neuralpal.proactive.orchestrator import EVALUATED_EVENT
from neuralpal.schedule.platform import evaluate_day_completion_state
from neuralpal.schedule.platform import generate_daily_plan


def _configured_owners(db) -> list[tuple[str, WakeConfiguration]]:
    rows = list(db.scalars(select(UserPreferenceRecord).where(
        UserPreferenceRecord.key == WAKE_CONFIG_KEY,
        UserPreferenceRecord.status == "active",
    ).order_by(UserPreferenceRecord.owner_id.asc(), UserPreferenceRecord.updated_at.desc())))
    result: list[tuple[str, WakeConfiguration]] = []
    seen: set[str] = set()
    for row in rows:
        if row.owner_id in seen:
            continue
        seen.add(row.owner_id)
        try:
            config = WakeConfiguration.model_validate(dict(row.value or {}))
        except Exception:
            continue
        result.append((row.owner_id, config))
    return result


def _active_owner_ids(db) -> list[str]:
    owners = set(db.scalars(select(UserPreferenceRecord.owner_id).where(
        UserPreferenceRecord.status == "active",
    )))
    owners.update(db.scalars(select(TaskRecord.owner_id).where(
        TaskRecord.status.notin_(("completed", "cancelled")),
    )))
    return sorted(str(owner) for owner in owners if str(owner).strip())


def _aware(value: datetime, fallback_zone: ZoneInfo) -> datetime:
    return value.replace(tzinfo=fallback_zone) if value.tzinfo is None else value.astimezone(fallback_zone)


def _event_context(row: EventRecord, *, now: datetime) -> InterventionContext:
    event_type = row.event_type
    if event_type == DomainEventType.TASK_COMPLETED.value:
        return InterventionContext(
            urgency=0.15,
            consequence=0.20,
            confidence=1.0,
            expected_value=0.15,
            interruption_cost=0.30,
            requires_user_attention=False,
            recommended_action="NO_ACTION",
        )
    if event_type == DomainEventType.TASK_CREATED.value:
        return InterventionContext(
            urgency=0.42,
            consequence=0.45,
            confidence=1.0,
            expected_value=0.62,
            interruption_cost=0.18,
            recommended_action="EVALUATE_PLAN",
        )
    if event_type in {DomainEventType.TASK_DEFERRED.value, DomainEventType.TASK_OVERRUN.value}:
        return InterventionContext(
            urgency=0.70,
            consequence=0.62,
            confidence=0.95,
            expected_value=0.82,
            interruption_cost=0.22,
            recommended_action="EVALUATE_PLAN",
            expires_at=now + timedelta(hours=6),
        )
    if event_type == DomainEventType.TASK_DEADLINE_CHANGED.value:
        return InterventionContext(
            urgency=0.82,
            consequence=0.78,
            confidence=1.0,
            expected_value=0.88,
            interruption_cost=0.18,
            recommended_action="EVALUATE_PLAN",
            expires_at=now + timedelta(hours=6),
        )
    if event_type in {DomainEventType.CALENDAR_CHANGED.value, DomainEventType.EVENT_CANCELLED.value}:
        return InterventionContext(
            urgency=0.62,
            consequence=0.58,
            confidence=1.0,
            expected_value=0.78,
            interruption_cost=0.20,
            recommended_action="EVALUATE_PLAN",
            expires_at=now + timedelta(hours=6),
        )
    if event_type in {DomainEventType.USER_STATE_CHANGED.value, DomainEventType.BEHAVIORAL_STATE_SIGNAL.value}:
        return InterventionContext(
            urgency=0.66,
            consequence=0.62,
            confidence=float((row.metadata_json or {}).get("confidence") or 0.8),
            expected_value=0.80,
            interruption_cost=0.20,
            recommended_action="EVALUATE_PLAN",
            expires_at=now + timedelta(hours=4),
        )
    return InterventionContext(
        urgency=0.90,
        consequence=0.92,
        confidence=1.0,
        expected_value=0.94,
        interruption_cost=0.12,
        recommended_action="NOTIFY",
        expires_at=now + timedelta(hours=2),
    )


def run_pending_event_evaluations(*, now: datetime | None = None) -> dict[str, int]:
    """Evaluate new authoritative events and produce proposals, never mutations."""

    current = now or datetime.now(timezone.utc)
    evaluated = planned = notified = failed = 0
    supported = tuple(item.value for item in (
        DomainEventType.TASK_CREATED,
        DomainEventType.TASK_COMPLETED,
        DomainEventType.TASK_DEFERRED,
        DomainEventType.TASK_OVERRUN,
        DomainEventType.TASK_DEADLINE_CHANGED,
        DomainEventType.CALENDAR_CHANGED,
        DomainEventType.EVENT_CANCELLED,
        DomainEventType.PLAN_BECAME_INFEASIBLE,
        DomainEventType.USER_STATE_CHANGED,
        DomainEventType.BEHAVIORAL_STATE_SIGNAL,
    ))
    with session_scope() as db:
        processed = set(db.scalars(select(EventRecord.causation_id).where(
            EventRecord.event_type == EVALUATED_EVENT,
            EventRecord.causation_id.is_not(None),
        )))
        handled: set[str] = set()
        plans = list(db.scalars(select(SchedulePlanRecord).order_by(
            SchedulePlanRecord.created_at.desc(),
        ).limit(300)))
        for plan in plans:
            handled.update(str(value) for value in list(
                (plan.proposal_json or {}).get("proactive_handled_event_ids") or []
            ))
        rows = list(db.scalars(select(EventRecord).where(
            EventRecord.event_type.in_(supported),
            EventRecord.occurred_at >= current - timedelta(days=2),
        ).order_by(EventRecord.occurred_at.asc(), EventRecord.id.asc()).limit(100)))
        for row in rows:
            if row.id in processed or row.id in handled:
                continue
            config = WakeConfigurationService(db).get(
                owner_id=row.owner_id,
                default_timezone=get_settings().shenzhou_timezone,
            )
            try:
                zone = ZoneInfo(config.timezone)
                local = current.astimezone(zone)
                timestamp = _aware(row.occurred_at, zone)
                trigger = DomainEventInput(
                    owner_id=row.owner_id,
                    event_type=row.event_type,
                    source=row.source,
                    timestamp=timestamp,
                    entity_type=row.subject_type,
                    entity_id=row.subject_id,
                    payload=dict(row.payload or {}),
                    confidence=float((row.metadata_json or {}).get("confidence") or 1.0),
                    dedupe_key=row.idempotency_key,
                )
                result = ProactiveOrchestrator(
                    db,
                    daily_notification_limit=get_settings().shenzhou_proactive_daily_max,
                ).ingest_and_evaluate(
                    trigger,
                    _event_context(row, now=local),
                    timezone_name=config.timezone,
                    now=local,
                    persisted_event=row,
                )
                evaluated += 1
                if str(result.decision) != InterventionDecision.EVALUATE_PLAN.value:
                    continue
                human = HumanStateEngine(db).resolve(owner_id=row.owner_id, at=local)
                plan = generate_daily_plan(
                    db,
                    owner_id=row.owner_id,
                    plan_day=local.date(),
                    timezone_name=config.timezone,
                    now=local,
                    user_state={
                        "energy": human.energy,
                        "focus": human.focus.casefold(),
                        "stress": human.stress.casefold(),
                        "decision_fatigue": human.decision_fatigue.casefold(),
                        "recovering": "explicit_energy_recovery" in human.reason_codes,
                    },
                    replan_reason=f"proactive:{row.event_type}",
                )
                proposal = dict(plan.proposal_json or {})
                proposal["proactive_trigger_event_id"] = row.id
                proposal["proactive_handled_event_ids"] = sorted(set([
                    *[str(value) for value in list(proposal.get("proactive_handled_event_ids") or [])],
                    row.id,
                ]))
                plan.proposal_json = proposal
                db.flush()
                planned += 1

                if row.event_type == DomainEventType.TASK_CREATED.value:
                    continue
                followup = DomainEventInput(
                    owner_id=row.owner_id,
                    event_type=DomainEventType.PLAN_BECAME_INFEASIBLE,
                    source="proactive_plan_evaluation",
                    timestamp=local,
                    entity_type="schedule_plan",
                    entity_id=plan.id,
                    payload={"plan_id": plan.id, "status": plan.status, "trigger_event_id": row.id},
                    confidence=1.0,
                    dedupe_key=f"proactive-plan-notice:{row.owner_id}:{row.id}:{plan.id}",
                )
                authorization = ProactiveOrchestrator(
                    db,
                    daily_notification_limit=get_settings().shenzhou_proactive_daily_max,
                ).ingest_and_evaluate(
                    followup,
                    InterventionContext(
                        urgency=0.82 if plan.status == "infeasible" else 0.64,
                        consequence=0.90 if plan.status == "infeasible" else 0.60,
                        confidence=1.0,
                        expected_value=0.88,
                        interruption_cost=0.18,
                        recommended_action="NOTIFY",
                        expires_at=local + timedelta(hours=4),
                    ),
                    timezone_name=config.timezone,
                    now=local,
                )
                if str(authorization.decision) == InterventionDecision.NOTIFY.value:
                    delivery = ProactiveNotificationService(db).deliver_in_app(
                        owner_id=row.owner_id,
                        intervention=authorization,
                        title="今天的计划需要你看一下",
                        body=(
                            "我重新评估后仍找不到安全可行的安排；没有修改 Calendar。"
                            if plan.status == "infeasible"
                            else "我已经保存了一份新的待确认草案；确认前不会写入 Calendar。"
                        ),
                        now=local,
                        payload={
                            "kind": "proactive_replan",
                            "plan_id": plan.id,
                            "task_id": row.subject_id if row.subject_type == "task" else "",
                        },
                    )
                    notified += int(delivery.status == "delivered")
            except Exception as exc:
                failed += 1
                ProactiveEventStore(db).append_derived(
                    owner_id=row.owner_id,
                    event_type="event.proactive_evaluation_failed.v1",
                    dedupe_key=f"proactive-evaluation-failed:{row.owner_id}:{row.id}",
                    occurred_at=current,
                    causation_id=row.id,
                    correlation_id=row.correlation_id,
                    subject_type=row.subject_type,
                    subject_id=row.subject_id,
                    payload={"exception_type": type(exc).__name__},
                )
    return {"evaluated": evaluated, "planned": planned, "notified": notified, "failed": failed}


def run_behavioral_state_evaluations(*, now: datetime | None = None) -> dict[str, int]:
    current = now or datetime.now(timezone.utc)
    evaluated = inferred = failed = 0
    with session_scope() as db:
        for owner_id in _active_owner_ids(db):
            evaluated += 1
            try:
                state = BehavioralStateService(db).evaluate(owner_id=owner_id, at=current)
                inferred += int(state is not None and str(state.source) == "BEHAVIORAL")
            except Exception:
                failed += 1
    return {"evaluated": evaluated, "inferred": inferred, "failed": failed}


def run_retention_cleanup(*, now: datetime | None = None) -> dict[str, int]:
    """Remove expired provider/state detail while retaining content-free audit facts."""

    current = now or datetime.now(timezone.utc)
    cleaned = 0
    with session_scope() as db:
        rows = list(db.scalars(select(DailyBriefRecord).where(
            DailyBriefRecord.content_expires_at.is_not(None),
            DailyBriefRecord.content_expires_at < current,
        ).limit(100)))
        for row in rows:
            if (row.source_snapshot or {}).get("expired") is True:
                continue
            row.source_snapshot = {
                "expired": True,
                "retained_plan_id": str((row.source_snapshot or {}).get("plan_id") or ""),
            }
            row.morning_items = []
            row.news_items = []
            row.knowledge_item = {}
            row.state_response = {}
            cleaned += 1
    return {"cleaned": cleaned}


def run_due_wake_triggers(*, now: datetime | None = None) -> dict[str, int]:
    current = now or datetime.now(timezone.utc)
    evaluated = generated = delivered = suppressed = failed = 0
    with session_scope() as db:
        for owner_id, config in _configured_owners(db):
            if not config.wake_enabled or not config.brief_enabled:
                continue
            zone = ZoneInfo(config.timezone)
            local = current.astimezone(zone)
            if local.weekday() not in config.weekdays:
                continue
            scheduled = local.replace(
                hour=config.wake_time.hour,
                minute=config.wake_time.minute,
                second=0,
                microsecond=0,
            )
            if not scheduled <= local < scheduled + timedelta(minutes=5):
                continue
            trigger_input = DomainEventInput(
                owner_id=owner_id,
                event_type=DomainEventType.WAKE_TRIGGER,
                source="wake_scheduler",
                timestamp=scheduled,
                entity_type="daily_brief",
                entity_id=scheduled.date().isoformat(),
                payload={"local_date": scheduled.date().isoformat(), "wake_time": config.wake_time.isoformat()},
                confidence=1.0,
                dedupe_key=f"wake:{owner_id}:{scheduled.date().isoformat()}:{config.wake_time.isoformat()}",
            )
            result = ProactiveOrchestrator(db).ingest_and_evaluate(
                trigger_input,
                InterventionContext(
                    urgency=0.72,
                    consequence=0.55,
                    confidence=1.0,
                    expected_value=0.90,
                    interruption_cost=0.20,
                    requires_user_attention=True,
                    recommended_action="NOTIFY",
                    expires_at=scheduled + timedelta(minutes=45),
                ),
                timezone_name=config.timezone,
                now=local,
            )
            evaluated += 1
            if str(result.decision) != InterventionDecision.NOTIFY.value:
                suppressed += 1
                continue
            brief = MorningBriefService(db).compose(
                owner_id=owner_id,
                brief_date=scheduled.date(),
                timezone_name=config.timezone,
                now=local,
                news_enabled=config.news_enabled,
                knowledge_enabled=config.knowledge_enabled,
                trigger_event_id=result.trigger_event_id,
            )
            generated += 1
            row = db.get(DailyBriefRecord, brief.brief_id)
            body = str(row.summary if row is not None else brief.first_action)
            delivery = ProactiveNotificationService(db).deliver_in_app(
                owner_id=owner_id,
                intervention=result,
                title="早上好，该起床了",
                body=body,
                now=local,
                actions=(NotificationReaction.ACCEPT, NotificationReaction.ASK_WHY),
                payload={"kind": "morning_brief", "brief_id": brief.brief_id},
            )
            if delivery.status == "delivered":
                delivered += 1
                if row is not None:
                    row.delivery_status = "delivered"
                    row.delivered_at = row.delivered_at or local
            else:
                failed += 1
            ProactiveEventStore(db).append_derived(
                owner_id=owner_id,
                event_type="event.proactive_cost_recorded.v1",
                dedupe_key=f"cost:morning-brief:{owner_id}:{scheduled.date().isoformat()}",
                occurred_at=local,
                causation_id=result.trigger_event_id,
                correlation_id=result.trigger_event_id,
                subject_type="daily_brief",
                subject_id=brief.brief_id,
                payload={
                    "llm_calls": 0,
                    "tokens": 0,
                    "news_retrieval_calls": int(config.news_enabled),
                    "knowledge_retrieval_calls": int(config.knowledge_enabled),
                    "news_items": len(brief.news_items),
                    "news_relevance": round(
                        sum(float(item.relevance) for item in brief.news_items) / len(brief.news_items),
                        4,
                    ) if brief.news_items else 0.0,
                },
            )
    return {
        "evaluated": evaluated,
        "generated": generated,
        "delivered": delivered,
        "suppressed": suppressed,
        "failed": failed,
    }


def run_due_evening_wraps(*, now: datetime | None = None) -> dict[str, int]:
    current = now or datetime.now(timezone.utc)
    evaluated = delivered = 0
    with session_scope() as db:
        for owner_id, config in _configured_owners(db):
            zone = ZoneInfo(config.timezone)
            local = current.astimezone(zone)
            if not (local.hour == 21 and local.minute < 5):
                continue
            plan = db.scalar(select(SchedulePlanRecord).where(
                SchedulePlanRecord.owner_id == owner_id,
                SchedulePlanRecord.plan_date == local.date(),
                SchedulePlanRecord.status.in_(("accepted", "draft", "day_complete")),
            ).order_by(SchedulePlanRecord.created_at.desc()).limit(1))
            if plan is None:
                continue
            stop = evaluate_day_completion_state(
                db,
                owner_id=owner_id,
                plan_day=local.date(),
                timezone_name=config.timezone,
                now=local,
                persist=True,
            )
            evaluated += 1
            if stop.get("state") != "DAY_COMPLETE":
                continue
            trigger = DomainEventInput(
                owner_id=owner_id,
                event_type=DomainEventType.EVENING_WRAP_TRIGGER,
                source="evening_scheduler",
                timestamp=local.replace(second=0, microsecond=0),
                entity_type="schedule_plan",
                entity_id=plan.id,
                payload={"day_state": "DAY_COMPLETE", "reason": stop.get("reason")},
                confidence=1.0,
                dedupe_key=f"evening-wrap:{owner_id}:{local.date().isoformat()}",
            )
            result = ProactiveOrchestrator(db).ingest_and_evaluate(
                trigger,
                InterventionContext(
                    urgency=0.58,
                    consequence=0.45,
                    confidence=1.0,
                    expected_value=0.82,
                    interruption_cost=0.12,
                    recommended_action="NOTIFY",
                    expires_at=local + timedelta(hours=1),
                ),
                timezone_name=config.timezone,
                now=local,
            )
            if str(result.decision) != InterventionDecision.NOTIFY.value:
                continue
            proposal = dict(plan.proposal_json or {})
            deferred = [row for row in list(proposal.get("deferred_tasks") or []) if isinstance(row, dict)]
            carry = f"“{deferred[0].get('title')}”我留到明天处理。" if deferred else "其余事情留到明天。"
            delivery = ProactiveNotificationService(db).deliver_in_app(
                owner_id=owner_id,
                intervention=result,
                title="今天可以结束了",
                body=f"今天的核心任务已经完成。{carry}DAY_COMPLETE",
                now=local,
                actions=(NotificationReaction.ACCEPT,),
                payload={"kind": "day_complete", "plan_id": plan.id},
            )
            delivered += int(delivery.status == "delivered")
    return {"evaluated": evaluated, "delivered": delivered}


def run_proactive_cycle(*, now: datetime | None = None) -> dict[str, object]:
    return {
        "behavioral_state": run_behavioral_state_evaluations(now=now),
        "events": run_pending_event_evaluations(now=now),
        "wake": run_due_wake_triggers(now=now),
        "evening": run_due_evening_wraps(now=now),
        "retention": run_retention_cleanup(now=now),
    }


__all__ = [
    "run_behavioral_state_evaluations",
    "run_due_evening_wraps",
    "run_due_wake_triggers",
    "run_pending_event_evaluations",
    "run_proactive_cycle",
    "run_retention_cleanup",
]
