"""File-backed Morning Brief for the website-only distribution."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from neuralpal.execution_receipts import SUCCESS, make_execution_receipt
from neuralpal.proactive.domain import (
    InterestProfile,
    NewsItem,
    NewsPreferenceFeedback,
    PodcastEpisode,
    WakeConfiguration,
)
from neuralpal.proactive.news_topics import SUPPORTED_NEWS_TOPICS
from neuralpal.proactive.podcast import DoubaoPodcastGenerator
from neuralpal.proactive.providers import MultiSourceNewsProvider, rank_news
from neuralpal.topic_radar.morning_news_rules import get_morning_news_editorial_rules
from server.local_store import mutate_state, new_id


def _now() -> datetime:
    return datetime.now(timezone.utc)


def get_wake_config() -> WakeConfiguration:
    state = mutate_state(lambda _: None)
    try:
        return WakeConfiguration.model_validate(state.get("wake_config") or {})
    except Exception:
        return WakeConfiguration()


def save_wake_config(config: WakeConfiguration) -> WakeConfiguration:
    try:
        ZoneInfo(config.timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("invalid timezone") from exc

    def write(state: dict[str, Any]) -> None:
        state["wake_config"] = config.model_dump(mode="json")

    mutate_state(write)
    return config


def get_interest_profile() -> InterestProfile:
    state = mutate_state(lambda _: None)
    try:
        return InterestProfile.model_validate(state.get("interest_profile") or {})
    except Exception:
        return InterestProfile()


def save_interest_profile(profile: InterestProfile) -> InterestProfile:
    def write(state: dict[str, Any]) -> None:
        state["interest_profile"] = profile.model_dump(mode="json")

    mutate_state(write)
    return profile


def _brief_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "brief_date": row["brief_date"],
        "generated_at": row.get("generated_at"),
        "summary": row.get("summary") or "",
        "fixed_events": row.get("fixed_events") or [],
        "core_tasks": row.get("core_tasks") or [],
        "deferred_risk": row.get("deferred_risk"),
        "news_items": row.get("news_items") or [],
        "knowledge_item": row.get("knowledge_item"),
        "podcast": row.get("podcast"),
        "first_action": row.get("first_action") or "先打开今天的新闻晨报。",
        "state_checkin": row.get("state_checkin") or {
            "question": "今天感觉怎么样？",
            "options": [
                {"value": "LOW", "label": "😫 很累"},
                {"value": "NORMAL", "label": "🙂 一般"},
                {"value": "HIGH", "label": "⚡ 很好"},
            ],
        },
        "delivery_status": row.get("delivery_status") or "ready",
        "delivered_at": row.get("delivered_at"),
        "opened_at": row.get("opened_at"),
        "state_response": row.get("state_response"),
    }


def _news_items(values: list[Any]) -> list[NewsItem]:
    items: list[NewsItem] = []
    for value in values:
        try:
            items.append(NewsItem.model_validate(value))
        except Exception:
            continue
    return items


def generate_brief(*, news_enabled: bool = True) -> dict[str, Any]:
    now = _now()
    profile = get_interest_profile()
    news: list[NewsItem] = []
    if news_enabled:
        news = rank_news(MultiSourceNewsProvider().fetch(profile, now=now), profile=profile, limit=3)
    first_action = (
        "先听今天已经核实来源的新闻晨报，再安排第一件要做的事。"
        if news
        else "今天还没有通过筛选的可靠新闻。先处理你已经确定的第一件事，不要用猜测凑晨报。"
    )
    row = {
        "id": new_id("brief"),
        "brief_date": now.date().isoformat(),
        "generated_at": now.isoformat(),
        "summary": first_action,
        "fixed_events": [],
        "core_tasks": [],
        "deferred_risk": None,
        "news_items": [item.model_dump(mode="json") for item in news],
        "knowledge_item": None,
        "podcast": None,
        "first_action": first_action,
        "state_checkin": {
            "question": "今天感觉怎么样？",
            "options": [
                {"value": "LOW", "label": "😫 很累"},
                {"value": "NORMAL", "label": "🙂 一般"},
                {"value": "HIGH", "label": "⚡ 很好"},
            ],
        },
        "delivery_status": "ready",
        "delivered_at": None,
        "opened_at": None,
        "state_response": None,
        "news_feedback_history": [],
    }

    def write(state: dict[str, Any]) -> None:
        briefs = dict(state.get("briefs") or {})
        briefs[row["id"]] = row
        state["briefs"] = briefs

    mutate_state(write)
    return _brief_payload(row)


def get_brief(brief_id: str) -> dict[str, Any]:
    state = mutate_state(lambda _: None)
    row = dict((state.get("briefs") or {}).get(brief_id) or {})
    if not row:
        raise LookupError("brief not found")
    return row


def mark_opened(brief_id: str) -> dict[str, Any]:
    now = _now().isoformat()

    def write(state: dict[str, Any]) -> None:
        row = dict((state.get("briefs") or {}).get(brief_id) or {})
        if not row:
            raise LookupError("brief not found")
        row["opened_at"] = row.get("opened_at") or now
        briefs = dict(state.get("briefs") or {})
        briefs[brief_id] = row
        state["briefs"] = briefs

    mutate_state(write)
    return _brief_payload(get_brief(brief_id))


def refresh_news(brief_id: str) -> dict[str, Any]:
    now = _now()
    profile = get_interest_profile()
    news = rank_news(MultiSourceNewsProvider().fetch(profile, now=now), profile=profile, limit=3)

    def write(state: dict[str, Any]) -> None:
        row = dict((state.get("briefs") or {}).get(brief_id) or {})
        if not row:
            raise LookupError("brief not found")
        row["news_items"] = [item.model_dump(mode="json") for item in news]
        row["podcast"] = None
        briefs = dict(state.get("briefs") or {})
        briefs[brief_id] = row
        state["briefs"] = briefs

    mutate_state(write)
    return _brief_payload(get_brief(brief_id))


def generate_podcast(brief_id: str) -> PodcastEpisode:
    row = get_brief(brief_id)
    existing = row.get("podcast")
    current_rules = get_morning_news_editorial_rules()
    if isinstance(existing, dict):
        try:
            cached = PodcastEpisode.model_validate(existing)
        except Exception:
            cached = None
        else:
            if (
                cached.rules_version == current_rules.version
                and cached.playback_mode == "openai_realtime"
                and cached.provider == "doubao_pro"
            ):
                return cached
    items = _news_items(list(row.get("news_items") or []))
    if not items:
        raise ValueError("brief has no sourced news for podcast")
    episode = DoubaoPodcastGenerator().generate(items[:5], now=_now())
    payload = episode.model_dump(mode="json")

    def write(state: dict[str, Any]) -> None:
        current = dict((state.get("briefs") or {}).get(brief_id) or {})
        if not current:
            raise LookupError("brief not found")
        current["podcast"] = payload
        briefs = dict(state.get("briefs") or {})
        briefs[brief_id] = current
        state["briefs"] = briefs

    mutate_state(write)
    return episode


def record_news_feedback(
    brief_id: str,
    feedback: NewsPreferenceFeedback,
) -> tuple[NewsPreferenceFeedback, InterestProfile, bool]:
    _validate_news_feedback(feedback)
    row = get_brief(brief_id)
    history = [
        dict(value)
        for value in list(row.get("news_feedback_history") or [])
        if isinstance(value, dict)
    ]
    for existing in history:
        if str(existing.get("source_call_id") or "") != feedback.source_call_id:
            continue
        comparable = {
            key: existing.get(key)
            for key in (
                "source_call_id",
                "liked_topics",
                "requested_topics",
                "less_topics",
                "overall_satisfaction",
                "comment",
                "source",
            )
        }
        incoming = {
            "source_call_id": feedback.source_call_id,
            "liked_topics": feedback.liked_topics,
            "requested_topics": feedback.requested_topics,
            "less_topics": feedback.less_topics,
            "overall_satisfaction": feedback.overall_satisfaction,
            "comment": feedback.comment,
            "source": feedback.source,
        }
        if comparable == incoming:
            return feedback, get_interest_profile(), True
        raise ValueError("news feedback call_id already used")

    profile = get_interest_profile()
    requested = [topic for topic in feedback.requested_topics if topic in SUPPORTED_NEWS_TOPICS]
    liked = [topic for topic in feedback.liked_topics if topic in SUPPORTED_NEWS_TOPICS]
    less = [topic for topic in feedback.less_topics if topic in SUPPORTED_NEWS_TOPICS]
    interest = list(dict.fromkeys([*requested, *liked, *profile.interest_topics]))
    avoided = [topic for topic in [*profile.avoid_topics, *less] if topic not in requested]
    next_profile = InterestProfile(
        interest_topics=interest[:30],
        avoid_topics=list(dict.fromkeys(avoided))[:30],
        priority_topics=list(dict.fromkeys([*requested, *profile.priority_topics]))[:30],
    )
    history.append({
        "source_call_id": feedback.source_call_id,
        "liked_topics": feedback.liked_topics,
        "requested_topics": feedback.requested_topics,
        "less_topics": feedback.less_topics,
        "overall_satisfaction": feedback.overall_satisfaction,
        "comment": feedback.comment,
        "source": feedback.source,
    })

    def write(state: dict[str, Any]) -> None:
        current = dict((state.get("briefs") or {}).get(brief_id) or {})
        if not current:
            raise LookupError("brief not found")
        current["news_feedback_history"] = history
        briefs = dict(state.get("briefs") or {})
        briefs[brief_id] = current
        state["briefs"] = briefs
        state["interest_profile"] = next_profile.model_dump(mode="json")

    mutate_state(write)
    make_execution_receipt(
        "UPDATE",
        result=SUCCESS,
        entity_id=brief_id,
        local_result=SUCCESS,
        external_result="NOT_APPLICABLE",
        details={"resource": "InterestProfile"},
    )
    return feedback, next_profile, False


def save_checkin(brief_id: str, value: str) -> dict[str, Any]:
    now = _now().isoformat()

    def write(state: dict[str, Any]) -> None:
        current = dict((state.get("briefs") or {}).get(brief_id) or {})
        if not current:
            raise LookupError("brief not found")
        current["state_response"] = {"value": value, "received_at": now}
        briefs = dict(state.get("briefs") or {})
        briefs[brief_id] = current
        state["briefs"] = briefs
        state["human_state"] = {"energy": value, "observed_at": now}

    mutate_state(write)
    return {"human_state": {"energy": value}, "plan": {"status": "unchanged"}}


def list_notifications() -> list[dict[str, Any]]:
    state = mutate_state(lambda _: None)
    items = state.get("notifications") or []
    return [item for item in items if isinstance(item, dict)]


def react_notification(notification_id: str, reaction: str) -> dict[str, Any]:
    def write(state: dict[str, Any]) -> None:
        rows = [
            dict(item)
            for item in list(state.get("notifications") or [])
            if isinstance(item, dict)
        ]
        found = False
        for item in rows:
            if item.get("id") != notification_id:
                continue
            item["reaction"] = reaction
            found = True
        if not found:
            raise LookupError("notification not found")
        state["notifications"] = rows

    mutate_state(write)
    return {"action": {"status": "recorded", "reaction": reaction}}


def _validate_news_feedback(feedback: NewsPreferenceFeedback) -> None:
    allowed = set(SUPPORTED_NEWS_TOPICS)
    for group in (feedback.liked_topics, feedback.requested_topics, feedback.less_topics):
        if any(topic not in allowed for topic in group):
            raise ValueError("unsupported news topic")
