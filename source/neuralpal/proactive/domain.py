"""Typed contracts for the Phase 4 proactive daily-life engine.

These contracts describe proposals and verified decisions.  They do not own
Task, Calendar, SchedulePlan, or ExecutionReceipt state.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ProactiveModel(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)


class DomainEventType(StrEnum):
    TIME_TRIGGER = "event.time_triggered.v1"
    WAKE_TRIGGER = "event.wake_triggered.v1"
    TASK_CREATED = "event.task_created.v1"
    TASK_COMPLETED = "event.task_completed.v1"
    TASK_DEFERRED = "event.task_deferred.v1"
    TASK_OVERRUN = "event.task_overrun.v1"
    TASK_DEADLINE_CHANGED = "event.task_deadline_changed.v1"
    CALENDAR_CHANGED = "event.calendar_changed.v1"
    EVENT_CANCELLED = "event.calendar_event_cancelled.v1"
    PLAN_BECAME_INFEASIBLE = "event.plan_became_infeasible.v1"
    USER_STATE_CHANGED = "event.user_state_changed.v1"
    BEHAVIORAL_STATE_SIGNAL = "event.behavioral_state_signal.v1"
    MORNING_BRIEF_TRIGGER = "event.morning_brief_triggered.v1"
    EVENING_WRAP_TRIGGER = "event.evening_wrap_triggered.v1"


class InterventionPriority(StrEnum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class InterventionDecision(StrEnum):
    NOTIFY = "NOTIFY"
    EVALUATE_PLAN = "EVALUATE_PLAN"
    SUPPRESSED = "SUPPRESSED"
    NO_ACTION = "NO_ACTION"


class NotificationReaction(StrEnum):
    ACCEPT = "ACCEPT"
    DEFER = "DEFER"
    REJECT = "REJECT"
    ASK_WHY = "ASK_WHY"


class LifeDomain(StrEnum):
    OBLIGATION = "OBLIGATION"
    GROWTH = "GROWTH"
    LIFE = "LIFE"
    RECOVERY = "RECOVERY"
    JOY = "JOY"


class DeferReason(StrEnum):
    LOW_ENERGY = "LOW_ENERGY"
    CLASS_OVERRUN = "CLASS_OVERRUN"
    USER_REJECTED = "USER_REJECTED"
    NO_TIME = "NO_TIME"
    CONFLICT = "CONFLICT"
    TASK_OVERRUN = "TASK_OVERRUN"
    PLAN_REBALANCE = "PLAN_REBALANCE"
    UNKNOWN = "UNKNOWN"


class DeferStrategy(StrEnum):
    KEEP = "KEEP"
    SHRINK = "SHRINK"
    SPLIT = "SPLIT"
    RESCHEDULE = "RESCHEDULE"
    ESCALATE = "ESCALATE"
    DROP_CANDIDATE = "DROP_CANDIDATE"
    ASK_WHY = "ASK_WHY"


class WorkingMode(StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    RECOVERY = "RECOVERY"
    UNKNOWN = "UNKNOWN"


class HumanStateSource(StrEnum):
    EXPLICIT = "EXPLICIT"
    CHECK_IN = "CHECK_IN"
    BEHAVIORAL = "BEHAVIORAL"
    PHYSIOLOGICAL = "PHYSIOLOGICAL"
    BASELINE = "BASELINE"


class DomainEventInput(ProactiveModel):
    owner_id: str = Field(min_length=1, max_length=160)
    event_type: DomainEventType
    source: str = Field(min_length=1, max_length=80)
    timestamp: datetime = Field(default_factory=utc_now)
    entity_type: str | None = Field(default=None, max_length=80)
    entity_id: str | None = Field(default=None, max_length=160)
    payload: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    dedupe_key: str = Field(min_length=1, max_length=255)
    actor_type: str = Field(default="system", max_length=40)
    actor_id: str = Field(default="proactive-engine", min_length=1, max_length=160)
    correlation_id: str | None = Field(default=None, max_length=64)
    causation_id: str | None = Field(default=None, max_length=64)
    sensitivity: str = Field(default="personal", pattern="^(public|personal|sensitive|restricted)$")

    @field_validator("timestamp")
    @classmethod
    def _aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must include a timezone")
        return value


class InterventionContext(ProactiveModel):
    urgency: float = Field(default=0.5, ge=0.0, le=1.0)
    consequence: float = Field(default=0.5, ge=0.0, le=1.0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    expected_value: float = Field(default=0.5, ge=0.0, le=1.0)
    interruption_cost: float = Field(default=0.25, ge=0.0, le=1.0)
    deadline_distance_minutes: int | None = Field(default=None, ge=0)
    user_already_knows: bool = False
    quiet_hours: bool = False
    current_state: WorkingMode = WorkingMode.UNKNOWN
    current_context: str = Field(default="", max_length=80)
    requires_user_attention: bool = True
    recommended_action: str = Field(default="NOTIFY", max_length=80)
    expires_at: datetime | None = None


class InterventionProposal(ProactiveModel):
    proposal_id: str
    trigger_event_id: str
    reason: str
    urgency: float = Field(ge=0.0, le=1.0)
    consequence: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    expected_value: float = Field(ge=0.0, le=1.0)
    interruption_cost: float = Field(ge=0.0, le=1.0)
    requires_user_attention: bool
    recommended_action: str
    expires_at: datetime | None = None
    dedupe_key: str


class InterventionResult(ProactiveModel):
    trigger_event_id: str
    proposal_id: str
    priority: InterventionPriority
    decision: InterventionDecision
    reason_codes: list[str]
    replayed: bool = False
    notification_budget_used: int = 0
    notification_budget_limit: int = 3
    decision_event_id: str | None = None


class HumanState(ProactiveModel):
    energy: str = Field(default="NORMAL", pattern="^(LOW|NORMAL|HIGH|UNKNOWN)$")
    focus: str = Field(default="NORMAL", pattern="^(LOW|NORMAL|HIGH|UNKNOWN)$")
    stress: str = Field(default="NORMAL", pattern="^(LOW|NORMAL|HIGH|UNKNOWN)$")
    decision_fatigue: str = Field(default="NORMAL", pattern="^(LOW|NORMAL|HIGH|UNKNOWN)$")
    working_mode: WorkingMode = WorkingMode.NORMAL
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    source: HumanStateSource = HumanStateSource.BASELINE
    observed_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime = Field(default_factory=lambda: utc_now() + timedelta(hours=4))
    reason_codes: list[str] = Field(default_factory=list)

    @field_validator("observed_at", "expires_at")
    @classmethod
    def _aware_state_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("HumanState timestamps must include a timezone")
        return value


class WakeConfiguration(ProactiveModel):
    wake_enabled: bool = False
    wake_time: time = time(6, 50)
    timezone: str = Field(default="America/New_York", min_length=1, max_length=80)
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    brief_enabled: bool = True
    news_enabled: bool = True
    knowledge_enabled: bool = True
    weather_enabled: bool = True
    weather_city: str = Field(default="Charlotte", pattern="^(Charlotte|New York)$")

    @field_validator("weekdays")
    @classmethod
    def _valid_weekdays(cls, value: list[int]) -> list[int]:
        normalized = sorted(set(value))
        if any(day < 0 or day > 6 for day in normalized):
            raise ValueError("weekdays must contain values from 0 to 6")
        return normalized


class NewsItem(ProactiveModel):
    title: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1, max_length=160)
    published_at: datetime | None = None
    url: str = Field(min_length=1, max_length=2048)
    summary: str = Field(default="", max_length=1000)
    topic: str = Field(default="general", max_length=80)
    relevance: float = Field(default=0.5, ge=0.0, le=1.0)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    freshness: float = Field(default=0.5, ge=0.0, le=1.0)
    novelty: float = Field(default=0.5, ge=0.0, le=1.0)
    source_quality: float = Field(default=0.5, ge=0.0, le=1.0)
    source_kind: Literal["publisher", "social", "community"] = "publisher"
    social_platform: str = Field(default="", max_length=40)
    social_author: str = Field(default="", max_length=160)
    follower_count: int | None = Field(default=None, ge=0)
    engagement_count: int | None = Field(default=None, ge=0)
    social_heat: float = Field(default=0.0, ge=0.0, le=1.0)
    canonical_source: str = Field(default="", max_length=160)


class NewsPreferenceFeedback(ProactiveModel):
    """One explicit post-podcast preference signal from the user.

    Realtime may extract these bounded fields from speech, but only the
    application service is allowed to persist them or change tomorrow's topic
    ordering.
    """

    source_call_id: str = Field(min_length=1, max_length=160)
    liked_topics: list[str] = Field(default_factory=list, max_length=16)
    requested_topics: list[str] = Field(default_factory=list, max_length=16)
    less_topics: list[str] = Field(default_factory=list, max_length=16)
    overall_satisfaction: Literal["positive", "neutral", "negative", "unspecified"] = "unspecified"
    comment: str = Field(default="", max_length=500)
    source: Literal["realtime", "ui"] = "realtime"

    @field_validator("liked_topics", "requested_topics", "less_topics")
    @classmethod
    def _unique_topics(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in values:
            topic = str(value or "").strip().casefold().replace("_", "-").replace(" ", "-")
            if topic and topic not in normalized:
                normalized.append(topic)
        return normalized


class KnowledgeItem(ProactiveModel):
    title: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1, max_length=160)
    url: str = Field(min_length=1, max_length=2048)
    topic: str = Field(default="general", max_length=80)
    estimated_read_time: int = Field(default=3, ge=1, le=5)
    why_relevant: str = Field(default="", max_length=500)
    summary: str = Field(default="", max_length=1000)


class InterestProfile(ProactiveModel):
    interest_topics: list[str] = Field(default_factory=list)
    avoid_topics: list[str] = Field(default_factory=list)
    priority_topics: list[str] = Field(default_factory=list)


class PodcastEpisode(ProactiveModel):
    title: str = Field(min_length=1, max_length=240)
    script: str = Field(min_length=1, max_length=5000)
    language: str = Field(default="zh-CN", max_length=20)
    duration_seconds: int = Field(ge=30, le=600)
    generated_at: datetime
    provider: str = Field(max_length=80)
    playback_mode: str = Field(default="openai_realtime", max_length=80)
    rules_version: str = Field(max_length=120)
    source_urls: list[str] = Field(default_factory=list, max_length=3)
    topics: list[str] = Field(default_factory=list, max_length=8)


class MorningBriefProjection(ProactiveModel):
    brief_id: str
    brief_date: date
    generated_at: datetime
    fixed_events: list[dict[str, Any]] = Field(default_factory=list, max_length=5)
    core_tasks: list[dict[str, Any]] = Field(default_factory=list, max_length=4)
    deferred_risk: dict[str, Any] = Field(default_factory=dict)
    news_items: list[NewsItem] = Field(default_factory=list, max_length=3)
    knowledge_item: KnowledgeItem | None = None
    podcast: PodcastEpisode | None = None
    first_action: str
    state_checkin: dict[str, Any]
    calendar_status: dict[str, Any] = Field(default_factory=dict)
