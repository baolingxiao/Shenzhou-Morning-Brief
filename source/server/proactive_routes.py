"""Authenticated Phase 4 proactive daily-life API."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from infrastructure.postgres.models import DailyBriefRecord, EventRecord, SchedulePlanRecord, TaskRecord
from infrastructure.postgres.session import get_db_session
from neuralpal.execution_receipts import SUCCESS, make_execution_receipt
from neuralpal.proactive.defer import TaskAgingService
from neuralpal.proactive.domain import (
    DeferReason,
    DomainEventInput,
    DomainEventType,
    InterestProfile,
    NewsPreferenceFeedback,
    NotificationReaction,
    WakeConfiguration,
)
from neuralpal.proactive.events import ProactiveEventStore
from neuralpal.proactive.metrics import proactive_metrics
from neuralpal.proactive.morning_brief import (
    InterestProfileService,
    MorningBriefService,
    WakeConfigurationService,
)
from neuralpal.proactive.notifications import NOTIFICATION_CREATED_EVENT, ProactiveNotificationService
from neuralpal.proactive.providers import news_source_catalog
from neuralpal.proactive.weather import WeatherUnavailable, fetch_current_weather
from neuralpal.schedule.platform import accept_plan, generate_daily_plan
from server.auth_session import AuthSession, require_auth_session


router = APIRouter(prefix="/api/v1/proactive", tags=["proactive-daily-life"])
WAKE_RECEIPT_PATH = Path("data/run/automatic-wake-latest.json")


class WakeConfigRequest(BaseModel):
    wake_enabled: bool = False
    wake_time: str = Field(default="06:50", pattern=r"^([01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$")
    timezone: str = Field(default="America/New_York", min_length=1, max_length=80)
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    brief_enabled: bool = True
    news_enabled: bool = True
    knowledge_enabled: bool = True
    weather_enabled: bool = True
    weather_city: Literal["Charlotte", "New York"] = "Charlotte"


class WakePlaybackReceiptRequest(BaseModel):
    brief_id: str = Field(min_length=1, max_length=64)
    target_at: datetime
    weather_available: bool
    playback_mode: Literal["openai_realtime"] = "openai_realtime"


class InterestProfileRequest(BaseModel):
    interest_topics: list[str] = Field(default_factory=list, max_length=30)
    avoid_topics: list[str] = Field(default_factory=list, max_length=30)
    priority_topics: list[str] = Field(default_factory=list, max_length=30)


class BriefGenerateRequest(BaseModel):
    brief_date: date | None = Field(default=None, alias="date")
    timezone: str | None = Field(default=None, max_length=80)
    news_enabled: bool | None = None
    knowledge_enabled: bool | None = None


class StateCheckinRequest(BaseModel):
    value: Literal["LOW", "NORMAL", "HIGH"]


class ReactionRequest(BaseModel):
    reaction: NotificationReaction


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.get("/capabilities")
def capabilities(_: AuthSession = Depends(require_auth_session)) -> dict[str, bool]:
    return {
        "app_notification": True,
        "push_notification": False,
        "voice_playback": True,
        "system_alarm": False,
    }


@router.get("/wake-config")
def get_wake_config(
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    config = WakeConfigurationService(db).get(owner_id=session.username)
    return {"config": config.model_dump(mode="json")}


@router.get("/weather/current")
def current_weather(
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, object]:
    """Return a truthful weather preface without blocking the news fallback."""
    config = WakeConfigurationService(db).get(owner_id=session.username)
    if not config.weather_enabled:
        return {
            "available": False,
            "city": config.weather_city,
            "spoken_summary": "天气播报已关闭，现在开始今天的新闻晨报。",
            "error": "WEATHER_DISABLED",
        }
    try:
        return fetch_current_weather(city=config.weather_city, timezone_name=config.timezone)
    except WeatherUnavailable:
        return {
            "available": False,
            "city": config.weather_city,
            "spoken_summary": f"{config.weather_city} 天气暂时没有取到，我不猜测；现在先播今天的新闻晨报。",
            "error": "WEATHER_UNAVAILABLE",
        }


@router.post("/wake-playback-receipt")
def record_wake_playback_receipt(
    payload: WakePlaybackReceiptRequest,
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, object]:
    """Persist a post-connection receipt joined to authoritative brief content."""
    started_at = _now()
    brief = db.scalar(select(DailyBriefRecord).where(
        DailyBriefRecord.id == payload.brief_id,
        DailyBriefRecord.owner_id == session.username,
    ))
    if brief is None:
        raise HTTPException(status_code=404, detail="brief not found")

    episode = MorningBriefService._podcast_from_row(brief)
    news_source_count = len(list(brief.news_items or []))
    script = episode.script if episode is not None else ""
    script_length = len(re.sub(r"\s+", "", script))
    paragraph_count = len([row for row in re.split(r"\n\s*\n", script) if row.strip()])
    script_has_latin = bool(re.search(r"[A-Za-z]", script))
    verified_news = bool(
        news_source_count > 0
        and episode is not None
        and episode.provider == "doubao_pro"
        and episode.playback_mode == "openai_realtime"
        and 450 <= script_length <= 600
        and 3 <= paragraph_count <= 5
        and not script_has_latin
        and len(episode.source_urls) == news_source_count
    )
    if news_source_count == 0:
        content_status = "NO_VERIFIED_NEWS"
    elif verified_news:
        content_status = "VERIFIED_CHINESE_NEWS"
    else:
        content_status = "UNVERIFIED_NEWS"

    config = WakeConfigurationService(db).get(owner_id=session.username)
    receipt = {
        "result": "STARTED",
        "owner_id": session.username,
        "brief_id": brief.id,
        "target_at": payload.target_at.isoformat(),
        "started_at": started_at.isoformat(),
        "weather_available": payload.weather_available,
        "weather_city": config.weather_city,
        "playback_mode": payload.playback_mode,
        "content_status": content_status,
        "podcast_provider": episode.provider if episode is not None else None,
        "podcast_rules_version": episode.rules_version if episode is not None else None,
        "news_source_count": news_source_count,
        "script_length": script_length,
        "paragraph_count": paragraph_count,
        "script_has_latin": script_has_latin,
    }
    destination = WAKE_RECEIPT_PATH
    run_dir = destination.parent
    run_dir.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(f"{destination.suffix}.tmp")
    temporary.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(destination)
    return {"receipt": receipt}


@router.put("/wake-config")
def put_wake_config(
    payload: WakeConfigRequest,
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        config = WakeConfiguration.model_validate(payload.model_dump())
        saved, receipt = WakeConfigurationService(db).save(
            owner_id=session.username,
            config=config,
            now=_now(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"config": saved.model_dump(mode="json"), "execution_receipts": [receipt]}


@router.get("/interest-profile")
def get_interest_profile(
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    profile = InterestProfileService(db).get(owner_id=session.username)
    return {"profile": profile.model_dump(mode="json")}


@router.get("/news-sources")
def get_news_sources(_: AuthSession = Depends(require_auth_session)) -> dict[str, object]:
    return news_source_catalog()


@router.put("/interest-profile")
def put_interest_profile(
    payload: InterestProfileRequest,
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    profile = InterestProfile.model_validate(payload.model_dump())
    receipt = InterestProfileService(db).save(owner_id=session.username, profile=profile, now=_now())
    return {"profile": profile.model_dump(mode="json"), "execution_receipts": [receipt]}


@router.post("/morning-brief/generate")
def generate_morning_brief(
    payload: BriefGenerateRequest,
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    config = WakeConfigurationService(db).get(owner_id=session.username)
    timezone_name = payload.timezone or config.timezone
    try:
        zone = ZoneInfo(timezone_name)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="invalid timezone") from exc
    current = _now().astimezone(zone)
    brief_date = payload.brief_date or current.date()
    event_store = ProactiveEventStore(db)
    trigger_key = f"manual-morning-brief:{session.username}:{brief_date.isoformat()}"
    trigger = event_store.repo.get_event_by_idempotency(session.username, trigger_key)
    if trigger is None:
        trigger = event_store.normalize(DomainEventInput(
            owner_id=session.username,
            event_type=DomainEventType.MORNING_BRIEF_TRIGGER,
            source="user_request",
            timestamp=current,
            entity_type="daily_brief",
            entity_id=brief_date.isoformat(),
            payload={"manual": True, "brief_date": brief_date.isoformat()},
            confidence=1.0,
            dedupe_key=trigger_key,
            actor_type="user",
            actor_id=session.username,
        )).record
    projection = MorningBriefService(db).compose(
        owner_id=session.username,
        brief_date=brief_date,
        timezone_name=timezone_name,
        now=current,
        news_enabled=config.news_enabled if payload.news_enabled is None else payload.news_enabled,
        knowledge_enabled=config.knowledge_enabled if payload.knowledge_enabled is None else payload.knowledge_enabled,
        trigger_event_id=trigger.id,
    )
    row = db.get(DailyBriefRecord, projection.brief_id)
    return {"brief": _brief_payload(row) if row is not None else projection.model_dump(mode="json")}


@router.post("/morning-brief/{brief_id}/open")
def open_morning_brief(
    brief_id: str,
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        row = MorningBriefService(db).mark_opened(owner_id=session.username, brief_id=brief_id, now=_now())
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"brief_id": row.id, "opened_at": row.opened_at}


@router.post("/morning-brief/{brief_id}/news/refresh")
def refresh_morning_news(
    brief_id: str,
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        row, receipt = MorningBriefService(db).refresh_news(
            owner_id=session.username,
            brief_id=brief_id,
            now=_now(),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"brief": _brief_payload(row), "execution_receipts": [receipt]}


@router.post("/morning-brief/{brief_id}/podcast/generate")
def generate_morning_podcast(
    brief_id: str,
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        podcast, receipt = MorningBriefService(db).generate_podcast(
            owner_id=session.username,
            brief_id=brief_id,
            now=_now(),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"podcast": podcast.model_dump(mode="json"), "execution_receipts": [receipt]}


@router.post("/morning-brief/{brief_id}/news-feedback")
def save_morning_news_feedback(
    brief_id: str,
    payload: NewsPreferenceFeedback,
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        feedback, profile, receipts, replayed = MorningBriefService(db).record_news_feedback(
            owner_id=session.username,
            brief_id=brief_id,
            feedback=payload,
            now=_now(),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "feedback": feedback.model_dump(mode="json"),
        "profile": profile.model_dump(mode="json"),
        "replayed": replayed,
        "execution_receipts": receipts,
    }


@router.post("/morning-brief/{brief_id}/checkin")
def morning_brief_checkin(
    brief_id: str,
    payload: StateCheckinRequest,
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        state, plan, receipts = MorningBriefService(db).record_checkin(
            owner_id=session.username,
            brief_id=brief_id,
            value=payload.value,
            now=_now(),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "human_state": state.model_dump(mode="json"),
        "plan": {
            "id": plan.id,
            "status": plan.status,
            "pending_state": (plan.proposal_json or {}).get("pending_state"),
            "capacity": (plan.proposal_json or {}).get("capacity"),
            "core_tasks": (plan.proposal_json or {}).get("core_tasks") or [],
            "blocks": (plan.proposal_json or {}).get("blocks") or [],
        },
        "execution_receipts": receipts,
    }


@router.get("/notifications")
def list_notifications(
    limit: int = Query(default=30, ge=1, le=100),
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    return {"items": ProactiveNotificationService(db).list_notifications(owner_id=session.username, limit=limit)}


@router.post("/notifications/{notification_id}/reaction")
def react_to_notification(
    notification_id: str,
    payload: ReactionRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    request_id = (idempotency_key or str(uuid4())).strip()
    now = _now()
    try:
        reaction_event, replayed = ProactiveNotificationService(db).react(
            owner_id=session.username,
            notification_id=notification_id,
            reaction=payload.reaction,
            request_id=request_id,
            now=now,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    notification = db.scalar(select(EventRecord).where(
        EventRecord.owner_id == session.username,
        EventRecord.event_type == NOTIFICATION_CREATED_EVENT,
        EventRecord.subject_id == notification_id,
    ).limit(1))
    data = dict((notification.payload or {}).get("data") or {}) if notification else {}
    receipts: list[dict[str, object]] = []
    action_result: dict[str, object] = {"status": "recorded"}
    plan_id = str(data.get("plan_id") or "")
    task_id = str(data.get("task_id") or "")
    if payload.reaction == NotificationReaction.ACCEPT and plan_id:
        try:
            plan = accept_plan(db, owner_id=session.username, plan_id=plan_id)
        except (LookupError, ValueError) as exc:
            action_result = {"status": "failed", "error": str(exc)}
        else:
            receipts.extend([
                dict(row) for row in list((plan.proposal_json or {}).get("execution_receipts") or []) if isinstance(row, dict)
            ])
            action_result = {"status": plan.status, "plan_id": plan.id}
    elif payload.reaction == NotificationReaction.REJECT and plan_id:
        plan = db.scalar(select(SchedulePlanRecord).where(
            SchedulePlanRecord.owner_id == session.username,
            SchedulePlanRecord.id == plan_id,
        ))
        if plan is not None and plan.status == "draft":
            plan.status = "rejected"
            receipt = make_execution_receipt(
                "UPDATE",
                result=SUCCESS,
                entity_id=plan.id,
                local_result=SUCCESS,
                external_result="NOT_APPLICABLE",
                before={"status": "draft"},
                after={"status": "rejected"},
                details={"resource": "SchedulePlan", "reaction": "REJECT"},
            )
            receipts.append(receipt)
            action_result = {"status": "rejected", "plan_id": plan.id}
    elif payload.reaction == NotificationReaction.DEFER and task_id:
        try:
            task, assessment, receipt, _ = TaskAgingService(db).record_deferral(
                owner_id=session.username,
                task_id=task_id,
                reason=DeferReason.USER_REJECTED,
                transition_id=f"notification:{notification_id}:{request_id}",
                occurred_at=now,
                source="notification_reaction",
            )
        except LookupError as exc:
            action_result = {"status": "failed", "error": str(exc)}
        else:
            receipts.append(receipt)
            action_result = {
                "status": "deferred_for_reassessment",
                "task_id": task.id,
                "strategy": assessment.strategy.value,
            }
    elif payload.reaction == NotificationReaction.ASK_WHY:
        action_result = {
            "status": "explanation",
            "reason_codes": list((notification.payload or {}).get("reason_codes") or []) if notification else [],
        }
    return {
        "notification_id": notification_id,
        "reaction": payload.reaction.value,
        "reaction_event_id": reaction_event.id,
        "replayed": replayed,
        "action": action_result,
        "execution_receipts": receipts,
    }


@router.get("/metrics")
def metrics(
    metric_date: date | None = Query(default=None, alias="date"),
    timezone_name: str | None = Query(default=None, alias="timezone"),
    session: AuthSession = Depends(require_auth_session),
    db: Session = Depends(get_db_session),
) -> dict[str, object]:
    config = WakeConfigurationService(db).get(owner_id=session.username)
    zone_name = timezone_name or config.timezone
    zone = ZoneInfo(zone_name)
    target = metric_date or datetime.now(zone).date()
    return proactive_metrics(db, owner_id=session.username, metric_date=target, timezone_name=zone_name)


def _brief_payload(row: DailyBriefRecord) -> dict[str, Any]:
    source_snapshot = dict(row.source_snapshot or {})
    podcast = MorningBriefService._podcast_from_row(row)
    return {
        "id": row.id,
        "brief_date": row.brief_date.isoformat(),
        "generated_at": row.generated_at.isoformat(),
        "summary": row.summary,
        "fixed_events": list(row.fixed_events or []),
        "core_tasks": list(row.core_tasks or []),
        "deferred_risk": dict(row.deferred_risk or {}),
        "news_items": list(row.news_items or []),
        "knowledge_item": dict(row.knowledge_item or {}),
        "podcast": podcast.model_dump(mode="json") if podcast is not None else {},
        "first_action": row.first_action,
        "state_checkin": dict(row.state_checkin or {}),
        "delivery_status": row.delivery_status,
        "delivered_at": row.delivered_at.isoformat() if row.delivered_at else None,
        "opened_at": row.opened_at.isoformat() if row.opened_at else None,
        "state_response": dict(row.state_response or {}),
        "actions_taken": list(row.actions_taken or []),
        "source_snapshot": source_snapshot,
    }


__all__ = ["router"]
