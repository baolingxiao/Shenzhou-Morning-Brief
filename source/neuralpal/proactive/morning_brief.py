"""Wake configuration and source-grounded Morning Brief composition."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from infrastructure.postgres.models import (
    CalendarEventRecord,
    DailyBriefRecord,
    SchedulePlanRecord,
    TaskRecord,
    UserPreferenceRecord,
)
from neuralpal.execution_receipts import SUCCESS, make_execution_receipt
from neuralpal.life_loop.domain import UserModelStatus, UserPreference, new_id
from neuralpal.life_loop.locking import acquire_owner_lock
from neuralpal.life_loop.services import DailyBriefService
from neuralpal.proactive.domain import (
    HumanState,
    HumanStateSource,
    InterestProfile,
    KnowledgeItem,
    MorningBriefProjection,
    NewsItem,
    NewsPreferenceFeedback,
    PodcastEpisode,
    WakeConfiguration,
    WorkingMode,
)
from neuralpal.proactive.events import ProactiveEventStore
from neuralpal.proactive.human_state import HumanStateEngine
from neuralpal.proactive.news_topics import SUPPORTED_NEWS_TOPICS
from neuralpal.proactive.providers import (
    CuratedKnowledgeProvider,
    ExistingSourceNewsProvider,
    MultiSourceNewsProvider,
    KnowledgeProvider,
    NewsProvider,
    rank_news,
)
from neuralpal.proactive.podcast import DoubaoPodcastGenerator, PodcastGenerator
from neuralpal.schedule.platform import generate_daily_plan
from neuralpal.topic_radar.morning_news_rules import get_morning_news_editorial_rules


WAKE_CONFIG_KEY = "proactive.wake_config"
INTEREST_PROFILE_KEY = "proactive.interest_profile"
class WakeConfigurationService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, *, owner_id: str, default_timezone: str = "America/New_York") -> WakeConfiguration:
        row = self.session.scalar(select(UserPreferenceRecord).where(
            UserPreferenceRecord.owner_id == owner_id,
            UserPreferenceRecord.key == WAKE_CONFIG_KEY,
            UserPreferenceRecord.status == UserModelStatus.ACTIVE.value,
        ).order_by(UserPreferenceRecord.updated_at.desc(), UserPreferenceRecord.id.desc()).limit(1))
        if row is None:
            return WakeConfiguration(timezone=default_timezone)
        try:
            return WakeConfiguration.model_validate(dict(row.value or {}))
        except Exception:
            return WakeConfiguration(timezone=default_timezone)

    def save(
        self,
        *,
        owner_id: str,
        config: WakeConfiguration,
        now: datetime,
    ) -> tuple[WakeConfiguration, dict[str, object]]:
        try:
            ZoneInfo(config.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("invalid timezone") from exc
        acquire_owner_lock(self.session, owner_id)
        prior = self.session.scalar(select(UserPreferenceRecord).where(
            UserPreferenceRecord.owner_id == owner_id,
            UserPreferenceRecord.key == WAKE_CONFIG_KEY,
            UserPreferenceRecord.status == UserModelStatus.ACTIVE.value,
        ).order_by(UserPreferenceRecord.updated_at.desc()).limit(1))
        before = dict(prior.value or {}) if prior else {}
        if prior is not None:
            prior.status = UserModelStatus.SUPERSEDED.value
            prior.updated_at = now
        value = config.model_dump(mode="json")
        row = UserPreferenceRecord(
            id=new_id(),
            owner_id=owner_id,
            key=WAKE_CONFIG_KEY,
            value=value,
            description="Wake and Morning Brief delivery configuration",
            confidence=1.0,
            sensitivity="personal",
            first_observed_at=now,
            last_confirmed_at=now,
            status=UserModelStatus.ACTIVE.value,
            user_verified=True,
            evidence_kind="user_asserted",
            supersedes_id=prior.id if prior else None,
        )
        self.session.add(row)
        self.session.flush()
        receipt = make_execution_receipt(
            "UPDATE",
            result=SUCCESS,
            entity_id=row.id,
            local_result=SUCCESS,
            external_result="NOT_APPLICABLE",
            before=before,
            after=value,
            details={"resource": "WakeConfiguration"},
        )
        return config, receipt


class InterestProfileService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, *, owner_id: str) -> InterestProfile:
        row = self.session.scalar(select(UserPreferenceRecord).where(
            UserPreferenceRecord.owner_id == owner_id,
            UserPreferenceRecord.key == INTEREST_PROFILE_KEY,
            UserPreferenceRecord.status == UserModelStatus.ACTIVE.value,
        ).order_by(UserPreferenceRecord.updated_at.desc()).limit(1))
        if row is None:
            return InterestProfile(
                interest_topics=["ai", "technology", "software-engineering"],
                priority_topics=["ai"],
            )
        try:
            return InterestProfile.model_validate(dict(row.value or {}))
        except Exception:
            return InterestProfile()

    def save(self, *, owner_id: str, profile: InterestProfile, now: datetime) -> dict[str, object]:
        acquire_owner_lock(self.session, owner_id)
        prior = self.session.scalar(select(UserPreferenceRecord).where(
            UserPreferenceRecord.owner_id == owner_id,
            UserPreferenceRecord.key == INTEREST_PROFILE_KEY,
            UserPreferenceRecord.status == UserModelStatus.ACTIVE.value,
        ).order_by(UserPreferenceRecord.updated_at.desc()).limit(1))
        before = dict(prior.value or {}) if prior else {}
        if prior is not None:
            prior.status = UserModelStatus.SUPERSEDED.value
            prior.updated_at = now
        row = UserPreferenceRecord(
            id=new_id(),
            owner_id=owner_id,
            key=INTEREST_PROFILE_KEY,
            value=profile.model_dump(mode="json"),
            description="Lightweight Morning Brief interests",
            confidence=1.0,
            sensitivity="personal",
            first_observed_at=now,
            last_confirmed_at=now,
            status=UserModelStatus.ACTIVE.value,
            user_verified=True,
            evidence_kind="user_asserted",
            supersedes_id=prior.id if prior else None,
        )
        self.session.add(row)
        self.session.flush()
        return make_execution_receipt(
            "UPDATE",
            result=SUCCESS,
            entity_id=row.id,
            local_result=SUCCESS,
            external_result="NOT_APPLICABLE",
            before=before,
            after=profile.model_dump(mode="json"),
            details={"resource": "InterestProfile"},
        )


class MorningBriefService:
    def __init__(
        self,
        session: Session,
        *,
        news_provider: NewsProvider | None = None,
        knowledge_provider: KnowledgeProvider | None = None,
        podcast_generator: PodcastGenerator | None = None,
    ) -> None:
        self.session = session
        self.events = ProactiveEventStore(session)
        self.news_provider = news_provider or MultiSourceNewsProvider()
        self.knowledge_provider = knowledge_provider or CuratedKnowledgeProvider()
        self.podcast_generator = podcast_generator or DoubaoPodcastGenerator()

    def compose(
        self,
        *,
        owner_id: str,
        brief_date: date,
        timezone_name: str,
        now: datetime,
        news_enabled: bool = True,
        knowledge_enabled: bool = True,
        trigger_event_id: str | None = None,
    ) -> MorningBriefProjection:
        try:
            zone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("invalid timezone") from exc
        current = now.astimezone(zone)
        existing = self.session.scalar(select(DailyBriefRecord).where(
            DailyBriefRecord.owner_id == owner_id,
            DailyBriefRecord.brief_date == brief_date,
        ).order_by(DailyBriefRecord.generated_at.desc(), DailyBriefRecord.id.desc()).limit(1))
        # A daily brief is a persisted snapshot. Scheduler retries and duplicate
        # button presses must reuse it instead of consuming providers again or
        # creating conflicting event payloads.
        if existing is not None and existing.first_action and existing.source_snapshot:
            return self._projection_from_row(existing)
        start = datetime.combine(brief_date, time.min, tzinfo=zone)
        end = start + timedelta(days=1)
        base = DailyBriefService(self.session).generate(owner_id, brief_date, timezone_value=zone)
        human = HumanStateEngine(self.session).resolve(owner_id=owner_id, at=current)
        plan = self.session.scalar(select(SchedulePlanRecord).where(
            SchedulePlanRecord.owner_id == owner_id,
            SchedulePlanRecord.plan_date == brief_date,
            SchedulePlanRecord.status.in_(("draft", "accepted", "day_complete")),
        ).order_by(SchedulePlanRecord.created_at.desc()).limit(1))
        if plan is None:
            plan = generate_daily_plan(
                self.session,
                owner_id=owner_id,
                plan_day=brief_date,
                timezone_name=timezone_name,
                now=current,
                user_state=self._scheduler_state(human),
                replan_reason="morning_brief",
            )
        proposal = dict(plan.proposal_json or {})

        event_rows = list(self.session.scalars(select(CalendarEventRecord).where(
            CalendarEventRecord.owner_id == owner_id,
            CalendarEventRecord.status == "confirmed",
            CalendarEventRecord.start_at < end,
            CalendarEventRecord.end_at > start,
        ).order_by(CalendarEventRecord.start_at.asc()).limit(30)))
        fixed_events = [
            {
                "id": row.id,
                "title": row.title,
                "start_at": self._in_zone(row.start_at, zone).isoformat(),
                "end_at": self._in_zone(row.end_at, zone).isoformat(),
                "kind": row.kind,
                "source": row.source,
            }
            for row in sorted(
                event_rows,
                key=lambda row: (row.kind == "focus_block", self._in_zone(row.start_at, zone)),
            )[:5]
        ]
        core_tasks = [
            dict(row)
            for row in list(proposal.get("core_tasks") or [])
            if isinstance(row, dict)
        ][:4]
        risk_task = self.session.scalar(select(TaskRecord).where(
            TaskRecord.owner_id == owner_id,
            TaskRecord.status.notin_(("completed", "cancelled")),
            TaskRecord.defer_count > 0,
        ).order_by(TaskRecord.defer_count.desc(), TaskRecord.due_at.asc(), TaskRecord.id.asc()).limit(1))
        deferred_risk = (
            {
                "task_id": risk_task.id,
                "title": risk_task.title,
                "defer_count": risk_task.defer_count,
                "reason": risk_task.last_defer_reason,
                "risk": risk_task.defer_risk,
                "strategy": risk_task.current_defer_strategy,
            }
            if risk_task is not None
            else {}
        )

        profile = self._profile_for_brief(owner_id=owner_id, brief_date=brief_date)
        try:
            news = self.news_provider.fetch(profile, now=current) if news_enabled else []
            news = rank_news(news, profile=profile, limit=3)
        except Exception:
            news = []
        try:
            knowledge_rows = self.knowledge_provider.fetch(profile, now=current) if knowledge_enabled else []
            knowledge = next(
                (
                    item for item in knowledge_rows
                    if item.url.startswith(("https://", "http://")) and item.estimated_read_time <= 5
                ),
                None,
            )
        except Exception:
            knowledge = None

        first_action = self._first_action(current, fixed_events, core_tasks)
        state_checkin = {
            "question": "今天感觉怎么样？",
            "options": [
                {"value": "LOW", "label": "😫 很累"},
                {"value": "NORMAL", "label": "🙂 一般"},
                {"value": "HIGH", "label": "⚡ 很好"},
            ],
        }
        calendar_status = {
            "mode": "local_authoritative",
            "available": True,
            "external_sync_required_for_mutation": True,
        }
        generated = current
        projection = MorningBriefProjection(
            brief_id=base.id,
            brief_date=brief_date,
            generated_at=generated,
            fixed_events=fixed_events,
            core_tasks=core_tasks,
            deferred_risk=deferred_risk,
            news_items=news[:3],
            knowledge_item=knowledge,
            podcast=None,
            first_action=first_action,
            state_checkin=state_checkin,
            calendar_status=calendar_status,
        )
        base.generated_at = generated
        base.fixed_events = fixed_events
        base.core_tasks = core_tasks
        base.deferred_risk = deferred_risk
        base.news_items = [item.model_dump(mode="json") for item in news[:3]]
        base.knowledge_item = knowledge.model_dump(mode="json") if knowledge else {}
        base.first_action = first_action
        base.state_checkin = state_checkin
        base.source_snapshot = {
            "plan_id": plan.id,
            "plan_status": plan.status,
            "human_state": human.model_dump(mode="json"),
            "calendar_event_ids": [row["id"] for row in fixed_events],
            "task_ids": [str(row.get("task_id") or "") for row in core_tasks],
            "trigger_event_id": trigger_event_id,
            "captured_at": generated.isoformat(),
            "calendar_status": calendar_status,
            "timezone": timezone_name,
        }
        base.morning_items = self._morning_items(projection)
        base.summary = self._summary(projection)
        base.content_expires_at = generated + timedelta(days=7)
        self.session.flush()
        self.events.append_derived(
            owner_id=owner_id,
            event_type="event.morning_brief_generated.v1",
            dedupe_key=f"morning-brief:{owner_id}:{brief_date.isoformat()}",
            occurred_at=generated,
            causation_id=trigger_event_id or plan.id,
            correlation_id=trigger_event_id or plan.id,
            subject_type="daily_brief",
            subject_id=base.id,
            payload={
                "brief_id": base.id,
                "fixed_event_count": len(fixed_events),
                "core_task_count": len(core_tasks),
                "news_item_count": len(news[:3]),
                "knowledge_item_count": int(knowledge is not None),
                "first_action_present": bool(first_action),
            },
        )
        return projection

    @staticmethod
    def _projection_from_row(row: DailyBriefRecord) -> MorningBriefProjection:
        news: list[NewsItem] = []
        for item in list(row.news_items or []):
            try:
                news.append(NewsItem.model_validate(item))
            except Exception:
                continue
        knowledge: KnowledgeItem | None = None
        if row.knowledge_item:
            try:
                knowledge = KnowledgeItem.model_validate(dict(row.knowledge_item))
            except Exception:
                knowledge = None
        return MorningBriefProjection(
            brief_id=row.id,
            brief_date=row.brief_date,
            generated_at=row.generated_at,
            fixed_events=list(row.fixed_events or []),
            core_tasks=list(row.core_tasks or []),
            deferred_risk=dict(row.deferred_risk or {}),
            news_items=news,
            knowledge_item=knowledge,
            podcast=MorningBriefService._podcast_from_row(row),
            first_action=str(row.first_action or ""),
            state_checkin=dict(row.state_checkin or {}),
            calendar_status=dict((row.source_snapshot or {}).get("calendar_status") or {}),
        )

    def mark_opened(self, *, owner_id: str, brief_id: str, now: datetime) -> DailyBriefRecord:
        row = self.session.scalar(select(DailyBriefRecord).where(
            DailyBriefRecord.owner_id == owner_id,
            DailyBriefRecord.id == brief_id,
        ))
        if row is None:
            raise LookupError("brief not found")
        row.opened_at = row.opened_at or now
        self.session.flush()
        return row

    def refresh_news(
        self,
        *,
        owner_id: str,
        brief_id: str,
        now: datetime,
    ) -> tuple[DailyBriefRecord, dict[str, object]]:
        row = self.session.scalar(select(DailyBriefRecord).where(
            DailyBriefRecord.owner_id == owner_id,
            DailyBriefRecord.id == brief_id,
        ))
        if row is None:
            raise LookupError("brief not found")
        profile = self._profile_for_brief(owner_id=owner_id, brief_date=row.brief_date)
        before_urls = [str(item.get("url") or "") for item in list(row.news_items or []) if isinstance(item, dict)]
        news = rank_news(self.news_provider.fetch(profile, now=now), profile=profile, limit=3)
        row.news_items = [item.model_dump(mode="json") for item in news]
        snapshot = dict(row.source_snapshot or {})
        snapshot.pop("podcast", None)
        snapshot["news_refreshed_at"] = now.isoformat()
        row.source_snapshot = snapshot
        self.session.flush()
        receipt = make_execution_receipt(
            "UPDATE",
            result=SUCCESS,
            entity_id=row.id,
            local_result=SUCCESS,
            external_result="NOT_APPLICABLE",
            before={"news_urls": before_urls},
            after={"news_urls": [item.url for item in news]},
            details={"resource": "DailyBrief.news_items", "source_count": len(news)},
        )
        return row, receipt

    def generate_podcast(
        self,
        *,
        owner_id: str,
        brief_id: str,
        now: datetime,
    ) -> tuple[PodcastEpisode, dict[str, object]]:
        row = self.session.scalar(select(DailyBriefRecord).where(
            DailyBriefRecord.owner_id == owner_id,
            DailyBriefRecord.id == brief_id,
        ))
        if row is None:
            raise LookupError("brief not found")
        existing = self._podcast_from_row(row)
        current_rules = get_morning_news_editorial_rules()
        if (
            existing is not None
            and existing.rules_version == current_rules.version
            and existing.playback_mode == "openai_realtime"
            and existing.provider == "doubao_pro"
        ):
            return existing, make_execution_receipt(
                "UPDATE",
                result=SUCCESS,
                entity_id=row.id,
                local_result=SUCCESS,
                external_result="NOT_APPLICABLE",
                before={"podcast": "cached"},
                after={"podcast": "cached"},
                details={"resource": "DailyBrief.podcast", "replayed": True},
            )
        items: list[NewsItem] = []
        for value in list(row.news_items or []):
            try:
                items.append(NewsItem.model_validate(value))
            except Exception:
                continue
        if not items:
            raise ValueError("brief has no sourced news for podcast")
        episode = self.podcast_generator.generate(items[:5], now=now).model_copy(update={
            "title": f"{row.brief_date:%m月%d日} 沈昼中文晨报",
        })
        snapshot = dict(row.source_snapshot or {})
        snapshot["podcast"] = episode.model_dump(mode="json")
        row.source_snapshot = snapshot
        self.session.flush()
        receipt = make_execution_receipt(
            "UPDATE",
            result=SUCCESS,
            entity_id=row.id,
            local_result=SUCCESS,
            external_result="NOT_APPLICABLE",
            before={"podcast": "stale" if existing is not None else None},
            after={
                "provider": episode.provider,
                "source_count": len(episode.source_urls),
                "duration_seconds": episode.duration_seconds,
            },
            details={"resource": "DailyBrief.podcast"},
        )
        return episode, receipt

    def record_news_feedback(
        self,
        *,
        owner_id: str,
        brief_id: str,
        feedback: NewsPreferenceFeedback,
        now: datetime,
    ) -> tuple[NewsPreferenceFeedback, InterestProfile, list[dict[str, object]], bool]:
        """Persist one explicit survey answer and apply it to future ranking.

        The Realtime model proposes bounded topic values. This method validates
        the proposal, owns the mutation, and returns receipts that the voice
        layer must observe before it can say the preference was saved.
        """
        row = self.session.scalar(select(DailyBriefRecord).where(
            DailyBriefRecord.owner_id == owner_id,
            DailyBriefRecord.id == brief_id,
        ))
        if row is None:
            raise LookupError("brief not found")
        self._validate_news_feedback(feedback)
        acquire_owner_lock(self.session, owner_id)

        snapshot = dict(row.source_snapshot or {})
        history = [
            dict(value)
            for value in list(snapshot.get("news_feedback_history") or [])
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
            if comparable != feedback.model_dump(mode="json"):
                raise ValueError("source_call_id was already used for different news feedback")
            profile = InterestProfileService(self.session).get(owner_id=owner_id)
            replay_receipt = make_execution_receipt(
                "UPDATE",
                result=SUCCESS,
                entity_id=row.id,
                local_result=SUCCESS,
                external_result="NOT_APPLICABLE",
                before={"news_feedback": "recorded"},
                after={"news_feedback": "recorded"},
                details={"resource": "DailyBrief.news_feedback", "replayed": True},
            )
            return feedback, profile, [replay_receipt], True

        prior_profile = InterestProfileService(self.session).get(owner_id=owner_id)
        next_profile = self._profile_with_news_feedback(prior_profile, feedback)
        profile_receipts: list[dict[str, object]] = []
        if next_profile != prior_profile:
            profile_receipts.append(InterestProfileService(self.session).save(
                owner_id=owner_id,
                profile=next_profile,
                now=now,
            ))

        recorded = {
            **feedback.model_dump(mode="json"),
            "recorded_at": now.isoformat(),
            "applies_to_date": (row.brief_date + timedelta(days=1)).isoformat(),
        }
        history.append(recorded)
        snapshot["news_feedback_history"] = history[-20:]
        snapshot["latest_news_feedback"] = recorded
        row.source_snapshot = snapshot
        actions = list(row.actions_taken or [])
        actions.append({
            "type": "NEWS_FEEDBACK_RECORDED",
            "source_call_id": feedback.source_call_id,
            "requested_topics": feedback.requested_topics,
            "at": now.isoformat(),
        })
        row.actions_taken = actions[-100:]
        self.session.flush()

        feedback_receipt = make_execution_receipt(
            "UPDATE",
            result=SUCCESS,
            entity_id=row.id,
            local_result=SUCCESS,
            external_result="NOT_APPLICABLE",
            before={"news_feedback_count": len(history) - 1},
            after={
                "news_feedback_count": len(history),
                "applies_to_date": recorded["applies_to_date"],
                "requested_topics": feedback.requested_topics,
            },
            details={"resource": "DailyBrief.news_feedback", "replayed": False},
        )
        return feedback, next_profile, [feedback_receipt, *profile_receipts], False

    @staticmethod
    def _validate_news_feedback(feedback: NewsPreferenceFeedback) -> None:
        supplied = {
            *feedback.liked_topics,
            *feedback.requested_topics,
            *feedback.less_topics,
        }
        unsupported = sorted(supplied - SUPPORTED_NEWS_TOPICS)
        if unsupported:
            raise ValueError("unsupported news topics: " + ", ".join(unsupported))
        positive = {*feedback.liked_topics, *feedback.requested_topics}
        conflict = sorted(positive & set(feedback.less_topics))
        if conflict:
            raise ValueError("topics cannot be both preferred and reduced: " + ", ".join(conflict))

    @staticmethod
    def _profile_with_news_feedback(
        profile: InterestProfile,
        feedback: NewsPreferenceFeedback,
    ) -> InterestProfile:
        positive = list(dict.fromkeys([*feedback.requested_topics, *feedback.liked_topics]))
        reduced = set(feedback.less_topics)

        def ordered(*groups: list[str], limit: int) -> list[str]:
            values: list[str] = []
            for group in groups:
                for value in group:
                    if value not in values:
                        values.append(value)
            return values[:limit]

        # A single daily answer must not permanently dominate the profile.
        # Explicit requested/liked themes are promoted strongly only on their
        # applies_to_date by _profile_for_brief below. Long term they remain a
        # softer interest signal; explicit "less" choices remain exclusions.
        priority = ordered(
            [value for value in profile.priority_topics if value not in reduced],
            limit=8,
        )
        interests = ordered(
            positive,
            [value for value in profile.interest_topics if value not in reduced],
            limit=16,
        )
        avoided = ordered(
            [value for value in profile.avoid_topics if value not in positive],
            feedback.less_topics,
            limit=16,
        )
        return InterestProfile(
            interest_topics=interests,
            priority_topics=priority,
            avoid_topics=avoided,
        )

    def _profile_for_brief(self, *, owner_id: str, brief_date: date) -> InterestProfile:
        """Overlay only feedback explicitly targeting this brief date.

        This one-day boost is intentionally separate from the durable profile:
        it obeys "明天想听" without overfitting all future mornings to one answer.
        """
        base = InterestProfileService(self.session).get(owner_id=owner_id)
        recent = list(self.session.scalars(select(DailyBriefRecord).where(
            DailyBriefRecord.owner_id == owner_id,
            DailyBriefRecord.brief_date < brief_date,
        ).order_by(DailyBriefRecord.brief_date.desc()).limit(7)))
        targeted: dict[str, object] | None = None
        for row in recent:
            value = dict((row.source_snapshot or {}).get("latest_news_feedback") or {})
            if str(value.get("applies_to_date") or "") == brief_date.isoformat():
                targeted = value
                break
        if targeted is None:
            return base

        requested = [
            str(value) for value in list(targeted.get("requested_topics") or [])
            if str(value) in SUPPORTED_NEWS_TOPICS
        ]
        liked = [
            str(value) for value in list(targeted.get("liked_topics") or [])
            if str(value) in SUPPORTED_NEWS_TOPICS
        ]
        reduced = {
            str(value) for value in list(targeted.get("less_topics") or [])
            if str(value) in SUPPORTED_NEWS_TOPICS
        }

        def merged(*groups: list[str], limit: int) -> list[str]:
            values: list[str] = []
            for group in groups:
                for value in group:
                    if value not in reduced and value not in values:
                        values.append(value)
            return values[:limit]

        return InterestProfile(
            priority_topics=merged(requested, liked, base.priority_topics, limit=8),
            interest_topics=merged(requested, liked, base.interest_topics, limit=16),
            avoid_topics=merged(base.avoid_topics, list(reduced), limit=16),
        )

    @staticmethod
    def _podcast_from_row(row: DailyBriefRecord) -> PodcastEpisode | None:
        value = dict((row.source_snapshot or {}).get("podcast") or {})
        if not value:
            return None
        try:
            episode = PodcastEpisode.model_validate(value)
        except Exception:
            return None
        # Editorial/grounding rules are part of the generated artifact's
        # validity contract. A persisted script from an older rule version
        # must not be shown as playable merely because its JSON still parses.
        current_rules = get_morning_news_editorial_rules()
        if (
            episode.rules_version != current_rules.version
            or episode.playback_mode != "openai_realtime"
            or episode.provider != "doubao_pro"
        ):
            return None
        return episode

    def record_checkin(
        self,
        *,
        owner_id: str,
        brief_id: str,
        value: str,
        now: datetime,
    ) -> tuple[HumanState, SchedulePlanRecord, list[dict[str, object]]]:
        row = self.session.scalar(select(DailyBriefRecord).where(
            DailyBriefRecord.owner_id == owner_id,
            DailyBriefRecord.id == brief_id,
        ))
        if row is None:
            raise LookupError("brief not found")
        normalized = value.upper()
        if normalized not in {"LOW", "NORMAL", "HIGH"}:
            raise ValueError("state must be LOW, NORMAL, or HIGH")
        mode = WorkingMode(normalized)
        state = HumanState(
            energy=normalized,
            working_mode=mode,
            confidence=1.0,
            source=HumanStateSource.CHECK_IN,
            observed_at=now,
            expires_at=now + timedelta(hours=6),
            reason_codes=["morning_brief_checkin"],
        )
        snapshot, receipt, _replayed = HumanStateEngine(self.session).update(
            owner_id=owner_id,
            state=state,
            dedupe_key=f"brief-checkin:{owner_id}:{brief_id}:{normalized}",
        )
        row.state_response = {"value": normalized, "received_at": now.isoformat()}
        plan = generate_daily_plan(
            self.session,
            owner_id=owner_id,
            plan_day=row.brief_date,
            timezone_name=str((row.source_snapshot or {}).get("timezone") or now.tzinfo or "UTC"),
            now=now,
            user_state=self._scheduler_state(state),
            replan_reason="morning_state_checkin",
        )
        actions = list(row.actions_taken or [])
        actions.append({
            "type": "REPLAN_PROPOSED",
            "plan_id": plan.id,
            "pending_state": str((plan.proposal_json or {}).get("pending_state") or plan.status),
            "at": now.isoformat(),
        })
        proposal = dict(plan.proposal_json or {})
        handled = [str(value) for value in list(proposal.get("proactive_handled_event_ids") or [])]
        proposal["proactive_handled_event_ids"] = sorted(set([*handled, snapshot.as_of_event_id]))
        plan.proposal_json = proposal
        row.actions_taken = actions
        self.session.flush()
        return state, plan, [receipt]

    @staticmethod
    def _in_zone(value: datetime, zone: ZoneInfo) -> datetime:
        return value.replace(tzinfo=zone) if value.tzinfo is None else value.astimezone(zone)

    @staticmethod
    def _scheduler_state(state: HumanState) -> dict[str, object]:
        return {
            "energy": state.energy,
            "focus": state.focus.casefold(),
            "stress": state.stress.casefold(),
            "decision_fatigue": state.decision_fatigue.casefold(),
            "recovering": "recovery" in state.reason_codes[0] if state.reason_codes else False,
        }

    @staticmethod
    def _first_action(
        current: datetime,
        fixed_events: list[dict[str, object]],
        core_tasks: list[dict[str, object]],
    ) -> str:
        future = [row for row in fixed_events if str(row.get("start_at") or "") > current.isoformat()]
        if future:
            first = min(future, key=lambda row: str(row.get("start_at") or ""))
            try:
                start = datetime.fromisoformat(str(first["start_at"]).replace("Z", "+00:00")).astimezone(current.tzinfo)
            except ValueError:
                start = current + timedelta(hours=2)
            if start - current <= timedelta(hours=2):
                return f"先起床洗漱吃点东西，然后准备 {start:%H:%M} 的“{first.get('title') or '固定安排'}”。"
        if core_tasks:
            task = core_tasks[0]
            minutes = max(15, min(45, int(task.get("planned_minutes") or 25)))
            return f"先起床洗漱吃早餐，然后从“{task.get('title') or '第一个核心任务'}”开始 {minutes} 分钟。"
        return "先起床洗漱、补充水和早餐；今天暂时没有必须立刻开始的任务。"

    @staticmethod
    def _morning_items(projection: MorningBriefProjection) -> list[dict[str, object]]:
        return [
            {"type": "calendar", "count": len(projection.fixed_events), "items": projection.fixed_events},
            {"type": "core_tasks", "count": len(projection.core_tasks), "items": projection.core_tasks},
            {"type": "deferred_risk", "count": int(bool(projection.deferred_risk)), "item": projection.deferred_risk},
            {"type": "news", "count": len(projection.news_items), "items": [item.model_dump(mode="json") for item in projection.news_items]},
            {"type": "knowledge", "count": int(projection.knowledge_item is not None), "item": projection.knowledge_item.model_dump(mode="json") if projection.knowledge_item else {}},
            {"type": "first_action", "count": 1, "text": projection.first_action},
        ]

    @staticmethod
    def _summary(projection: MorningBriefProjection) -> str:
        parts = [
            "早上好，该起床了。",
            f"今天有 {len(projection.fixed_events)} 个重要固定安排，先保留 {len(projection.core_tasks)} 个核心任务。",
        ]
        if projection.deferred_risk:
            parts.append(
                f"“{projection.deferred_risk.get('title') or '一个任务'}”已经延期 "
                f"{projection.deferred_risk.get('defer_count') or 0} 次，今天会按 "
                f"{projection.deferred_risk.get('strategy') or 'REASSESS'} 处理。"
            )
        parts.append(
            f"今天有 {len(projection.news_items)} 条值得看的新闻。"
            if projection.news_items
            else "今天没有必须知道的重要新闻。"
        )
        if projection.knowledge_item is not None:
            parts.append("另外留了一个不超过 5 分钟的小知识。")
        parts.extend([projection.first_action, "今天感觉怎么样？"])
        return "".join(parts)[:700]


__all__ = [
    "INTEREST_PROFILE_KEY",
    "WAKE_CONFIG_KEY",
    "InterestProfileService",
    "MorningBriefService",
    "WakeConfigurationService",
]
