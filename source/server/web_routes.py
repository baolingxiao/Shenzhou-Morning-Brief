"""Website Morning Brief API. Persistence is local JSON, not Postgres."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from neuralpal.config import repo_root
from neuralpal.proactive.domain import InterestProfile, NewsPreferenceFeedback, WakeConfiguration
from neuralpal.proactive.providers import news_source_catalog
from neuralpal.proactive.weather import WeatherUnavailable, fetch_current_weather
from server.auth_session import AuthSession, require_auth_session
from server import web_brief


router = APIRouter(prefix="/api/v1/proactive", tags=["proactive-daily-life"])
WAKE_RECEIPT_PATH = repo_root() / "data" / "run" / "automatic-wake-latest.json"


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
    news_enabled: bool | None = None


class StateCheckinRequest(BaseModel):
    value: Literal["LOW", "NORMAL", "HIGH"]


class ReactionRequest(BaseModel):
    reaction: Literal["ACCEPT", "DEFER", "REJECT", "ASK_WHY"]


class NewsFeedbackRequest(BaseModel):
    source_call_id: str = Field(min_length=1, max_length=160)
    liked_topics: list[str] = Field(default_factory=list)
    requested_topics: list[str] = Field(default_factory=list)
    less_topics: list[str] = Field(default_factory=list)
    overall_satisfaction: Literal["positive", "neutral", "negative", "unspecified"] = "unspecified"
    comment: str = ""
    source: Literal["realtime", "ui"] = "realtime"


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
def get_wake_config(_: AuthSession = Depends(require_auth_session)) -> dict[str, Any]:
    return {"config": web_brief.get_wake_config().model_dump(mode="json")}


@router.put("/wake-config")
def put_wake_config(
    payload: WakeConfigRequest,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    try:
        saved = web_brief.save_wake_config(WakeConfiguration.model_validate(payload.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"config": saved.model_dump(mode="json")}


@router.get("/weather/current")
def current_weather(_: AuthSession = Depends(require_auth_session)) -> dict[str, object]:
    config = web_brief.get_wake_config()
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
) -> dict[str, object]:
    started_at = _now()
    try:
        brief = web_brief.get_brief(payload.brief_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="brief not found") from exc
    episode = brief.get("podcast") if isinstance(brief.get("podcast"), dict) else None
    news_source_count = len(list(brief.get("news_items") or []))
    script = str((episode or {}).get("script") or "")
    script_length = len(re.sub(r"\s+", "", script))
    paragraph_count = len([row for row in re.split(r"\n\s*\n", script) if row.strip()])
    script_has_latin = bool(re.search(r"[A-Za-z]", script))
    verified_news = bool(
        news_source_count > 0
        and episode is not None
        and episode.get("provider") == "doubao_pro"
        and episode.get("playback_mode") == "openai_realtime"
        and 450 <= script_length <= 600
        and 3 <= paragraph_count <= 5
        and not script_has_latin
        and len(list(episode.get("source_urls") or [])) == news_source_count
    )
    if news_source_count == 0:
        content_status = "NO_VERIFIED_NEWS"
    elif verified_news:
        content_status = "VERIFIED_CHINESE_NEWS"
    else:
        content_status = "UNVERIFIED_NEWS"
    config = web_brief.get_wake_config()
    receipt = {
        "result": "STARTED",
        "owner_id": session.username,
        "brief_id": payload.brief_id,
        "target_at": payload.target_at.isoformat(),
        "started_at": started_at.isoformat(),
        "weather_available": payload.weather_available,
        "weather_city": config.weather_city,
        "playback_mode": payload.playback_mode,
        "content_status": content_status,
        "podcast_provider": (episode or {}).get("provider"),
        "podcast_rules_version": (episode or {}).get("rules_version"),
        "news_source_count": news_source_count,
        "script_length": script_length,
        "paragraph_count": paragraph_count,
        "script_has_latin": script_has_latin,
    }
    WAKE_RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = WAKE_RECEIPT_PATH.with_suffix(f"{WAKE_RECEIPT_PATH.suffix}.tmp")
    temporary.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(WAKE_RECEIPT_PATH)
    return {"receipt": receipt}


@router.get("/interest-profile")
def get_interest_profile(_: AuthSession = Depends(require_auth_session)) -> dict[str, Any]:
    return {"profile": web_brief.get_interest_profile().model_dump(mode="json")}


@router.put("/interest-profile")
def put_interest_profile(
    payload: InterestProfileRequest,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    profile = web_brief.save_interest_profile(InterestProfile.model_validate(payload.model_dump()))
    return {"profile": profile.model_dump(mode="json")}


@router.get("/news-sources")
def news_sources(_: AuthSession = Depends(require_auth_session)) -> dict[str, Any]:
    return news_source_catalog()


@router.post("/morning-brief/generate")
def generate_morning_brief(
    payload: BriefGenerateRequest | None = None,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    config = web_brief.get_wake_config()
    news_enabled = config.news_enabled if payload is None or payload.news_enabled is None else payload.news_enabled
    return {"brief": web_brief.generate_brief(news_enabled=news_enabled)}


@router.post("/morning-brief/{brief_id}/open")
def open_morning_brief(
    brief_id: str,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    try:
        row = web_brief.mark_opened(brief_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"brief_id": row["id"], "opened_at": row.get("opened_at")}


@router.post("/morning-brief/{brief_id}/news/refresh")
def refresh_morning_news(
    brief_id: str,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    try:
        brief = web_brief.refresh_news(brief_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"brief": brief}


@router.post("/morning-brief/{brief_id}/podcast/generate")
def generate_morning_podcast(
    brief_id: str,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    try:
        podcast = web_brief.generate_podcast(brief_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"podcast": podcast.model_dump(mode="json")}


@router.post("/morning-brief/{brief_id}/news-feedback")
def save_morning_news_feedback(
    brief_id: str,
    payload: NewsFeedbackRequest,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    try:
        feedback, profile, replayed = web_brief.record_news_feedback(
            brief_id,
            NewsPreferenceFeedback.model_validate(payload.model_dump()),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "feedback": feedback.model_dump(mode="json"),
        "profile": profile.model_dump(mode="json"),
        "replayed": replayed,
    }


@router.post("/morning-brief/{brief_id}/checkin")
def morning_state_checkin(
    brief_id: str,
    payload: StateCheckinRequest,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    try:
        return web_brief.save_checkin(brief_id, payload.value)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/notifications")
def notifications(
    limit: int = 30,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    items = web_brief.list_notifications()[: max(0, min(limit, 50))]
    return {"items": items}


@router.post("/notifications/{notification_id}/reaction")
def notification_reaction(
    notification_id: str,
    payload: ReactionRequest,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, Any]:
    try:
        return web_brief.react_notification(notification_id, payload.reaction)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
