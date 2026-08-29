"""Phase 4B-4H reliability and product-behavior regressions."""

from __future__ import annotations

import pytest

pytest.importorskip("infrastructure.postgres.models")

from contextlib import contextmanager
from datetime import date, datetime, timedelta
import re
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from infrastructure.postgres.models import (
    DailyBriefRecord,
    EventRecord,
    SchedulePlanRecord,
    TaskRecord,
    UserPreferenceRecord,
)
from neuralpal.life_loop.errors import IdempotencyConflictError
from neuralpal.proactive.chat import extract_activity_intents
from neuralpal.proactive.defer import DEFER_ASSESSED_EVENT, TaskAgingService
from neuralpal.proactive.domain import (
    DeferReason,
    DeferStrategy,
    DomainEventInput,
    DomainEventType,
    HumanState,
    HumanStateSource,
    InterventionContext,
    InterventionDecision,
    InterestProfile,
    LifeDomain,
    NewsItem,
    NewsPreferenceFeedback,
    PodcastEpisode,
    WorkingMode,
)
from neuralpal.proactive.events import ProactiveEventStore
from neuralpal.proactive.human_state import (
    BehavioralSignals,
    HumanStateEngine,
    explicit_state_from_text,
    infer_behavioral_state,
)
from neuralpal.proactive.morning_brief import (
    INTEREST_PROFILE_KEY,
    InterestProfileService,
    MorningBriefService,
    WakeConfigurationService,
)
from neuralpal.proactive.metrics import (
    FAKE_COMPLETION_DETECTED_EVENT,
    WRONG_MUTATION_DETECTED_EVENT,
    proactive_metrics,
    record_quality_violation,
)
from neuralpal.proactive.notifications import ProactiveNotificationService, register_in_app_sender
from neuralpal.proactive.orchestrator import AUTHORIZED_EVENT, SUPPRESSED_EVENT, ProactiveOrchestrator
from neuralpal.proactive.podcast import (
    DoubaoPodcastGenerator,
    _editorial_validation_issues,
    _pad_near_complete_script,
    _require_numeric_grounding,
    _require_grounding_pass,
    _unavailable_script,
)
from neuralpal.proactive.providers import EmptyKnowledgeProvider, EmptyNewsProvider, ExistingSourceNewsProvider
from neuralpal.proactive.runtime import run_due_wake_triggers, run_pending_event_evaluations
from neuralpal.schedule import platform
from neuralpal.schedule.intelligence import (
    SchedulingRequest,
    SchedulingTask,
    UserSchedulingState,
    build_schedule,
)
from neuralpal.topic_radar.morning_news_rules import get_morning_news_editorial_rules


ZONE = ZoneInfo("America/New_York")
DAY = date(2026, 9, 8)


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, 8, hour, minute, tzinfo=ZONE)


def _trigger(owner: str, index: int, *, at: datetime | None = None) -> DomainEventInput:
    current = at or _at(10)
    return DomainEventInput(
        owner_id=owner,
        event_type=DomainEventType.TIME_TRIGGER,
        source="test",
        timestamp=current,
        entity_type="test_trigger",
        entity_id=str(index),
        payload={"index": index},
        confidence=1.0,
        dedupe_key=f"trigger:{owner}:{index}",
    )


def _p2_context() -> InterventionContext:
    return InterventionContext(
        urgency=0.55,
        consequence=0.50,
        confidence=1.0,
        expected_value=0.70,
        interruption_cost=0.20,
        recommended_action="NOTIFY",
    )


def test_event_dedupe_is_owner_scoped_and_conflicting_reuse_fails(db) -> None:
    store = ProactiveEventStore(db)
    first = store.normalize(_trigger("alice", 1))
    replay = store.normalize(_trigger("alice", 1))
    other_owner = store.normalize(_trigger("bob", 1))
    assert first.replayed is False
    assert replay.replayed is True
    assert replay.record.id == first.record.id
    assert other_owner.record.id != first.record.id

    changed = _trigger("alice", 1).model_copy(update={"payload": {"index": 999}})
    with pytest.raises(IdempotencyConflictError):
        store.normalize(changed)


def test_ten_useful_triggers_create_at_most_three_notifications(db) -> None:
    engine = ProactiveOrchestrator(db, daily_notification_limit=3)
    results = [
        engine.ingest_and_evaluate(_trigger("alice", index), _p2_context(), timezone_name=ZONE.key, now=_at(10))
        for index in range(10)
    ]
    assert sum(str(row.decision) == InterventionDecision.NOTIFY.value for row in results) == 3
    assert sum(str(row.decision) == InterventionDecision.SUPPRESSED.value for row in results) == 7
    assert all(
        "daily_notification_budget_exhausted" in row.reason_codes
        for row in results[3:]
    )
    assert db.scalar(select(func.count()).select_from(EventRecord).where(
        EventRecord.owner_id == "alice",
        EventRecord.event_type == AUTHORIZED_EVENT,
    )) == 3
    assert db.scalar(select(func.count()).select_from(EventRecord).where(
        EventRecord.owner_id == "alice",
        EventRecord.event_type == SUPPRESSED_EVENT,
    )) == 7


def test_duplicate_trigger_does_not_duplicate_evaluation_or_budget(db) -> None:
    engine = ProactiveOrchestrator(db)
    first = engine.ingest_and_evaluate(_trigger("alice", 1), _p2_context(), timezone_name=ZONE.key, now=_at(10))
    second = engine.ingest_and_evaluate(_trigger("alice", 1), _p2_context(), timezone_name=ZONE.key, now=_at(10))
    assert first.decision_event_id == second.decision_event_id
    assert second.replayed is True
    assert db.scalar(select(func.count()).select_from(EventRecord).where(
        EventRecord.owner_id == "alice",
        EventRecord.event_type == AUTHORIZED_EVENT,
    )) == 1


def test_human_state_respects_explicit_precedence_ttl_and_override(db) -> None:
    engine = HumanStateEngine(db)
    inferred = HumanState(
        energy="LOW",
        working_mode=WorkingMode.LOW,
        confidence=0.9,
        source=HumanStateSource.BEHAVIORAL,
        observed_at=_at(8),
        expires_at=_at(12),
        reason_codes=["schedule_churn"],
    )
    explicit = HumanState(
        energy="HIGH",
        working_mode=WorkingMode.HIGH,
        confidence=1.0,
        source=HumanStateSource.EXPLICIT,
        observed_at=_at(9),
        expires_at=_at(13),
        reason_codes=["explicit_energy_recovery"],
    )
    engine.update(owner_id="alice", state=inferred, dedupe_key="behavioral:alice:8")
    engine.update(owner_id="alice", state=explicit, dedupe_key="explicit:alice:9")
    assert engine.resolve(owner_id="alice", at=_at(10)).energy == "HIGH"
    expired = engine.resolve(owner_id="alice", at=_at(14))
    assert expired.source == HumanStateSource.BASELINE
    assert expired.energy == "NORMAL"


def test_semantic_state_and_behavioral_inference_never_emit_medical_claims() -> None:
    state = explicit_state_from_text("我上午困死了，下午还想出去走走", observed_at=_at(9))
    assert state is not None and state.energy == "LOW"
    assert infer_behavioral_state(BehavioralSignals(task_overruns=1), observed_at=_at(9)) is None
    inferred = infer_behavioral_state(
        BehavioralSignals(task_overruns=3, repeated_deferrals=3, schedule_churn=4),
        observed_at=_at(9),
    )
    assert inferred is not None
    assert inferred.source == HumanStateSource.BEHAVIORAL
    assert all("medical" not in code.casefold() for code in inferred.reason_codes)


def test_task_aging_escalates_from_keep_to_reschedule_to_ask_why(db) -> None:
    task = platform.create_task(db, owner_id="alice", values={
        "title": "Salesforce",
        "estimated_minutes": 40,
        "life_domain": "GROWTH",
    })
    service = TaskAgingService(db)
    strategies: list[DeferStrategy] = []
    for index in range(3):
        task, assessment, receipt, replayed = service.record_deferral(
            owner_id="alice",
            task_id=task.id,
            reason=DeferReason.USER_REJECTED,
            transition_id=f"day-{index}",
            occurred_at=_at(18) + timedelta(days=index),
        )
        assert receipt["result"] == "SUCCESS"
        assert replayed is False
        strategies.append(assessment.strategy)
    assert strategies == [DeferStrategy.KEEP, DeferStrategy.RESCHEDULE, DeferStrategy.ASK_WHY]
    assert task.defer_count == 3
    assert len(service.history(owner_id="alice", task_id=task.id)) == 3
    assert db.scalar(select(func.count()).select_from(EventRecord).where(
        EventRecord.owner_id == "alice",
        EventRecord.event_type == DEFER_ASSESSED_EVENT,
    )) == 3
    assert proactive_metrics(
        db,
        owner_id="alice",
        metric_date=DAY + timedelta(days=2),
        timezone_name=ZONE.key,
    )["defer_escalation_count"] == 1


def test_life_and_recovery_are_scheduling_constraints_not_discarded_priorities() -> None:
    tasks = (
        SchedulingTask("must", "Deadline", 45, 1, life_domain="OBLIGATION", metadata={"classification": "MUST"}),
        SchedulingTask("work", "Work", 45, 2, life_domain="GROWTH", metadata={"classification": "SHOULD"}),
        SchedulingTask("shopping", "Shopping", 45, 5, life_domain="JOY", metadata={"classification": "OPTIONAL"}),
        SchedulingTask("recovery", "Recovery", 45, 5, life_domain="RECOVERY", metadata={"protected_recovery": True}),
    )
    result = build_schedule(SchedulingRequest(
        plan_day=DAY,
        timezone_name=ZONE.key,
        tasks=tasks,
        user_state=UserSchedulingState(),
        max_core_tasks=3,
    ))
    assert "recovery" in result.core_task_ids
    assert any(task_id in result.core_task_ids for task_id in ("shopping", "recovery"))
    assert result.metrics["critical_life_balance_violation"] == 0


def test_quality_metrics_count_recorded_anomalies_instead_of_fixed_zeroes(db) -> None:
    record_quality_violation(
        db,
        owner_id="alice",
        event_type=FAKE_COMPLETION_DETECTED_EVENT,
        occurred_at=_at(11),
        subject_type="chat_session",
        subject_id="session-1",
        details={"blocked_before_user_delivery": True},
    )
    record_quality_violation(
        db,
        owner_id="alice",
        event_type=WRONG_MUTATION_DETECTED_EVENT,
        occurred_at=_at(12),
        subject_type="calendar_event",
        subject_id="event-1",
        details={"verification": "mismatch"},
    )
    report = proactive_metrics(
        db,
        owner_id="alice",
        metric_date=DAY,
        timezone_name=ZONE.key,
    )
    assert report["fake_completion_count"] == 1
    assert report["wrong_mutation_count"] == 1


def test_mixed_life_sentence_only_marks_the_trailing_conditional_task_optional() -> None:
    intents = extract_activity_intents("今天想看书、逛街，如果有时间提前做作业。")
    by_title = {row.title: row for row in intents}
    assert by_title["阅读"].optional is False
    assert by_title["逛街"].life_domain == LifeDomain.JOY
    assert by_title["完成作业"].optional is True


def test_morning_brief_has_budgets_first_action_and_no_hallucinated_news(db, monkeypatch) -> None:
    monkeypatch.setattr(platform, "_load_external_events", lambda *_args, **_kwargs: ([], {"connected": False, "stale": True}))
    for index in range(6):
        platform.create_task(db, owner_id="alice", values={
            "title": f"Task {index}",
            "priority": 1 if index < 2 else 3,
            "estimated_minutes": 30,
        })
    service = MorningBriefService(
        db,
        news_provider=EmptyNewsProvider(),
        knowledge_provider=EmptyKnowledgeProvider(),
    )
    first = service.compose(
        owner_id="alice",
        brief_date=DAY,
        timezone_name=ZONE.key,
        now=_at(6, 50),
    )
    second = service.compose(
        owner_id="alice",
        brief_date=DAY,
        timezone_name=ZONE.key,
        now=_at(6, 51),
    )
    assert first.brief_id == second.brief_id
    assert 1 <= len(first.core_tasks) <= 4
    assert len(first.fixed_events) <= 5
    assert first.news_items == []
    assert first.knowledge_item is None
    assert first.first_action
    row = db.get(DailyBriefRecord, first.brief_id)
    assert row is not None and len(row.summary) <= 700
    assert db.scalar(select(func.count()).select_from(EventRecord).where(
        EventRecord.owner_id == "alice",
        EventRecord.event_type == "event.morning_brief_generated.v1",
    )) == 1


def test_trusted_rss_news_is_real_attributed_and_domain_diverse() -> None:
    def fetch(url: str) -> bytes:
        category = "technology" if "technology" in url or "arstechnica" in url else "business" if "business" in url else "world"
        return f"""<?xml version="1.0"?><rss><channel><item>
          <title>{category.title()} verified headline</title>
          <link>https://example.test/{category}</link>
          <description>Source-provided {category} summary.</description>
          <pubDate>Tue, 08 Sep 2026 10:00:00 GMT</pubDate>
        </item></channel></rss>""".encode()

    provider = ExistingSourceNewsProvider(fetch=fetch)
    rows = provider.fetch(
        InterestProfile(
            interest_topics=["technology", "business", "world"],
            priority_topics=["technology"],
        ),
        now=_at(7),
    )

    assert [row.topic for row in rows] == ["technology", "business", "world"]
    assert all(row.url.startswith("https://example.test/") for row in rows)
    assert all(row.source and row.published_at for row in rows)


def test_expanded_news_topics_route_to_distinct_trusted_feeds() -> None:
    provider = ExistingSourceNewsProvider(fetch=lambda _url: b"")
    profile = InterestProfile(
        priority_topics=["sports", "culture", "education", "environment", "startups", "science"],
    )

    assert provider._categories(profile) == [
        "sports",
        "culture",
        "education",
        "environment",
        "startups",
        "science",
    ]
    assert "BBC Sport" in provider._FEEDS["sports"][0][0]
    assert "TechCrunch" in provider._FEEDS["startups"][0][0]


def test_post_podcast_feedback_is_idempotent_and_prioritizes_tomorrow_topics(db) -> None:
    row = DailyBriefRecord(
        id="brief-feedback",
        owner_id="alice",
        brief_date=DAY,
        generated_at=_at(7),
        first_action="先吃早餐。",
        source_snapshot={},
    )
    db.add(row)
    db.flush()
    feedback = NewsPreferenceFeedback(
        source_call_id="call-feedback-1",
        liked_topics=["business"],
        requested_topics=["travel", "food"],
        less_topics=["politics"],
        overall_satisfaction="positive",
        comment="今天财经不错，明天想多听旅游和美食，政治少一点。",
        source="realtime",
    )

    service = MorningBriefService(db)
    saved, profile, receipts, replayed = service.record_news_feedback(
        owner_id="alice",
        brief_id=row.id,
        feedback=feedback,
        now=_at(8),
    )

    assert saved == feedback
    assert replayed is False
    assert profile.priority_topics == ["ai"]
    assert profile.interest_topics[:3] == ["travel", "food", "business"]
    assert "politics" in profile.avoid_topics
    assert receipts[0]["result"] == "SUCCESS"
    tomorrow_profile = service._profile_for_brief(
        owner_id="alice",
        brief_date=DAY + timedelta(days=1),
    )
    assert tomorrow_profile.priority_topics[:3] == ["travel", "food", "business"]
    assert ExistingSourceNewsProvider(fetch=lambda _url: b"")._categories(tomorrow_profile)[:3] == [
        "travel",
        "food",
        "business",
    ]
    assert service._profile_for_brief(
        owner_id="alice",
        brief_date=DAY + timedelta(days=2),
    ).priority_topics == ["ai"]
    latest = (row.source_snapshot or {})["latest_news_feedback"]
    assert latest["applies_to_date"] == (DAY + timedelta(days=1)).isoformat()
    active_count = db.scalar(select(func.count()).select_from(UserPreferenceRecord).where(
        UserPreferenceRecord.owner_id == "alice",
        UserPreferenceRecord.key == INTEREST_PROFILE_KEY,
        UserPreferenceRecord.status == "active",
    ))
    assert active_count == 1

    _saved, replay_profile, replay_receipts, replayed = service.record_news_feedback(
        owner_id="alice",
        brief_id=row.id,
        feedback=feedback,
        now=_at(8, 1),
    )
    assert replayed is True
    assert replay_profile == InterestProfileService(db).get(owner_id="alice")
    assert replay_receipts[0]["details"]["replayed"] is True
    assert len((row.source_snapshot or {})["news_feedback_history"]) == 1
    assert db.scalar(select(func.count()).select_from(UserPreferenceRecord).where(
        UserPreferenceRecord.owner_id == "alice",
        UserPreferenceRecord.key == INTEREST_PROFILE_KEY,
        UserPreferenceRecord.status == "active",
    )) == 1

    with pytest.raises(ValueError, match="already used"):
        service.record_news_feedback(
            owner_id="alice",
            brief_id=row.id,
            feedback=feedback.model_copy(update={"requested_topics": ["health"]}),
            now=_at(8, 2),
        )


def test_news_feedback_rejects_unsupported_or_conflicting_topics(db) -> None:
    row = DailyBriefRecord(
        id="brief-invalid-feedback",
        owner_id="alice",
        brief_date=DAY,
        generated_at=_at(7),
        first_action="先吃早餐。",
    )
    db.add(row)
    db.flush()
    service = MorningBriefService(db)
    with pytest.raises(ValueError, match="unsupported news topics"):
        service.record_news_feedback(
            owner_id="alice",
            brief_id=row.id,
            feedback=NewsPreferenceFeedback(
                source_call_id="bad-topic",
                requested_topics=["celebrity-gossip"],
            ),
            now=_at(8),
        )
    with pytest.raises(ValueError, match="both preferred and reduced"):
        service.record_news_feedback(
            owner_id="alice",
            brief_id=row.id,
            feedback=NewsPreferenceFeedback(
                source_call_id="conflict-topic",
                requested_topics=["travel"],
                less_topics=["travel"],
            ),
            now=_at(8),
        )


def test_podcast_is_generated_from_persisted_sources_and_replayed(db, monkeypatch) -> None:
    monkeypatch.setattr(platform, "_load_external_events", lambda *_args, **_kwargs: ([], {"connected": False, "stale": True}))

    class StaticNews:
        def fetch(self, _profile, *, now):
            return [NewsItem(
                title="Verified story",
                source="BBC News · Technology",
                published_at=now,
                url="https://example.test/story",
                summary="A source-provided summary.",
                topic="technology",
                relevance=0.9,
                importance=0.8,
                freshness=1.0,
                novelty=1.0,
                source_quality=0.9,
            )]

    class StaticPodcast:
        calls = 0

        def generate(self, items, *, now):
            self.calls += 1
            return PodcastEpisode(
                title="今日中文晨报",
                script="早上好，这是严格根据真实来源生成的中文新闻播客。" * 4,
                duration_seconds=120,
                generated_at=now,
                provider="doubao_pro",
                playback_mode="openai_realtime",
                rules_version=get_morning_news_editorial_rules().version,
                source_urls=[items[0].url],
                topics=[items[0].topic],
            )

    generator = StaticPodcast()
    service = MorningBriefService(
        db,
        news_provider=StaticNews(),
        knowledge_provider=EmptyKnowledgeProvider(),
        podcast_generator=generator,
    )
    brief = service.compose(
        owner_id="alice",
        brief_date=DAY,
        timezone_name=ZONE.key,
        now=_at(6, 50),
    )
    first, first_receipt = service.generate_podcast(
        owner_id="alice", brief_id=brief.brief_id, now=_at(6, 55),
    )
    replay, replay_receipt = service.generate_podcast(
        owner_id="alice", brief_id=brief.brief_id, now=_at(6, 56),
    )

    assert first == replay
    assert first.provider == "doubao_pro"
    assert first.playback_mode == "openai_realtime"
    assert first.source_urls == ["https://example.test/story"]
    assert generator.calls == 1
    assert first_receipt["result"] == "SUCCESS"
    assert replay_receipt["details"]["replayed"] is True


def test_doubao_pro_podcast_uses_only_source_grounded_narration() -> None:
    item = NewsItem(
        title="Verified title",
        source="BBC News · Technology",
        published_at=_at(7),
        url="https://example.test/story",
        summary="Verified source summary.",
        topic="technology",
    )
    opening = "今天的主线很清楚：信息越快，越要分清事实和判断。"
    impact = "所以呢，这条消息的价值，是提醒我们先确认来源，再决定是否调整行动。"
    story = (
        "据英国广播公司科技版，经过核验的标题对应一条科技消息。来源摘要也被忠实整理成中文。"
        + "稿件只复述标题和摘要里的已知内容，不补写人物观点、事件因果、地点或数字。" * 10
        + impact
    )
    closing = "这也是今天的共同启示：先弄清发生了什么，再判断它为什么和自己有关。"
    script = "\n\n".join((opening, story, closing))
    assert 450 <= len("".join(script.split())) <= 600
    valid_payload = {
        "paragraphs": [opening, story, closing],
        "mainline_sentence": opening,
        "source_mentions": [{"index": 1, "phrase": "英国广播公司科技版"}],
        "impact_sentences": [{"index": 1, "sentence": impact}],
    }
    calls: list[tuple[str, str]] = []
    verification_calls: list[tuple[str, str]] = []

    def invoke(system: str, prompt: str) -> str:
        calls.append((system, prompt))
        if len(calls) == 1:
            return '{"script":"太短","mainline_sentence":"太短"}'
        import json
        return json.dumps(valid_payload, ensure_ascii=False)

    def verify(source_text: str, candidate: str) -> str:
        verification_calls.append((source_text, candidate))
        return '{"result":"PASS","unsupported_claims":[],"reason":"all grounded"}'

    generator = DoubaoPodcastGenerator(invoke=invoke, verify=verify)

    episode = generator.generate([item], now=_at(7))

    assert episode.provider == "doubao_pro"
    assert episode.playback_mode == "openai_realtime"
    assert "英国广播公司科技版" in episode.script
    assert "经过核验的标题" in episode.script
    assert "为什么和自己有关" in episode.script
    assert len(calls) == 2
    assert len(verification_calls) == 1
    assert "Verified source summary" in verification_calls[0][0]
    assert "资深晨报主编" in calls[0][0]
    assert "全篇450-600字" in calls[0][0]
    assert "不得在正文中出现任何英文字母" in calls[0][0]
    assert "上一次草稿未通过交付检查" in calls[1][1]
    with pytest.raises(ValueError, match="来源一致性未通过"):
        _require_grounding_pass(
            '{"result":"FAIL","unsupported_claims":["机场已经启动临时供水"],"reason":"来源未提供"}'
        )
    padded = _pad_near_complete_script("甲" * 444)
    assert 450 <= len(padded) <= 600
    assert "今天主线" in padded


def test_stale_editorial_rule_version_is_not_exposed_as_playable_podcast() -> None:
    episode = PodcastEpisode(
        title="旧晨报",
        script="这是旧规则生成的播客稿，不能继续当作当前有效内容。",
        duration_seconds=90,
        generated_at=_at(7),
        provider="doubao_pro",
        playback_mode="openai_realtime",
        rules_version="obsolete-rules-v1",
        source_urls=["https://example.test/story"],
        topics=["technology"],
    )
    row = DailyBriefRecord(
        id="stale-podcast",
        owner_id="alice",
        brief_date=DAY,
        generated_at=_at(7),
        source_snapshot={"podcast": episode.model_dump(mode="json")},
        first_action="Start",
    )
    assert MorningBriefService._podcast_from_row(row) is None

    row.source_snapshot = {
        "podcast": episode.model_copy(update={
            "rules_version": get_morning_news_editorial_rules().version,
        }).model_dump(mode="json"),
    }
    assert MorningBriefService._podcast_from_row(row) is not None


def test_deterministic_grounding_rejects_invented_money_amount() -> None:
    with pytest.raises(ValueError, match="来源没有的数字或数量"):
        _require_numeric_grounding(
            "事件：Get your Windows license refund\n来源摘要：用户可了解退款流程",
            "这份社区讨论介绍退款流程，符合条件的话能省几百块。",
            1,
        )
    _require_numeric_grounding(
        "来源摘要：社区热度：436 分，167 条讨论。",
        "社区热度是436分，有167条讨论。",
        1,
    )
    _require_numeric_grounding(
        "事件：三则新闻共同反映平台治理难题",
        "这背后是一个更大的共同问题：平台怎样平衡效率和责任。",
        3,
    )
    with pytest.raises(ValueError, match="七个"):
        _require_numeric_grounding(
            "事件：某平台修复应用问题",
            "平台一次修复了七个关键问题。",
            1,
        )


def test_editorial_validation_rejects_list_like_opening_variants() -> None:
    for opening in ("今天的几条消息都和日常决策有关。", "今天三条消息都指向预期变化。"):
        script = "\n\n".join((opening + "甲" * 150, "乙" * 150, "丙" * 150))
        issues = _editorial_validation_issues(
            {
                "mainline_sentence": opening,
                "source_mentions": [],
                "impact_sentences": [],
            },
            script,
            0,
        )
        assert any("禁用表达" in issue or "数量报幕" in issue for issue in issues)


def test_editorial_validation_rejects_investment_action_advice() -> None:
    opening = "今天的主线是政策变化正在改变决策条件。"
    script = "\n\n".join((opening + "甲" * 140, "不用急着布局高风险美元资产。" + "乙" * 140, "丙" * 140))
    issues = _editorial_validation_issues(
        {
            "mainline_sentence": opening,
            "source_mentions": [],
            "impact_sentences": [],
        },
        script,
        0,
    )
    assert any("投资动作建议" in issue for issue in issues)


def test_editorial_validation_rejects_english_copy_and_fallback_never_reads_sources() -> None:
    opening = "今天的主线是信息再热，也要先做语言和事实整理。"
    script = "\n\n".join((
        opening + "甲" * 130,
        "据路透社，Tennessee intends to name Nashville airport。" + "乙" * 130,
        "丙" * 160,
    ))
    issues = _editorial_validation_issues({
        "mainline_sentence": opening,
        "source_mentions": [],
        "impact_sentences": [],
    }, script, 0)
    assert any("正文必须全中文" in issue for issue in issues)

    unavailable = _unavailable_script()
    assert not re.search(r"[A-Za-z]", unavailable)
    assert "不会把英文原文" in unavailable


def test_doubao_failure_returns_only_a_chinese_unavailable_notice() -> None:
    item = NewsItem(
        title="Tennessee intends to name Nashville airport after Dolly Parton",
        source="X · @Reuters",
        published_at=_at(7),
        url="https://example.test/story",
        summary="English source summary.",
        topic="business",
    )

    def fail(_system: str, _prompt: str) -> str:
        raise TimeoutError("provider timeout")

    episode = DoubaoPodcastGenerator(invoke=fail).generate([item], now=_at(7))
    assert episode.provider == "chinese_generation_unavailable"
    assert not re.search(r"[A-Za-z]", episode.script)
    assert "Tennessee" not in episode.script


def test_wake_trigger_generates_and_delivers_once(db, monkeypatch) -> None:
    monkeypatch.setattr(platform, "_load_external_events", lambda *_args, **_kwargs: ([], {"connected": False, "stale": True}))
    config = WakeConfigurationService(db).get(owner_id="alice", default_timezone=ZONE.key).model_copy(update={
        "wake_enabled": True,
        "wake_time": _at(6, 50).time().replace(tzinfo=None),
        "news_enabled": False,
        "knowledge_enabled": False,
    })
    WakeConfigurationService(db).save(owner_id="alice", config=config, now=_at(6))
    delivered: list[tuple[str, str, str]] = []
    register_in_app_sender(lambda owner, title, body, _payload: delivered.append((owner, title, body)) or True)

    @contextmanager
    def scoped():
        yield db

    monkeypatch.setattr("neuralpal.proactive.runtime.session_scope", scoped)
    try:
        first = run_due_wake_triggers(now=_at(6, 50))
        second = run_due_wake_triggers(now=_at(6, 52))
    finally:
        register_in_app_sender(None)
    assert first["generated"] == 1 and first["delivered"] == 1
    assert second["generated"] == 1 and second["delivered"] == 1
    assert len(delivered) == 1


def test_notification_failure_is_truthful_and_does_not_change_plan_state(db) -> None:
    intervention = ProactiveOrchestrator(db).ingest_and_evaluate(
        _trigger("alice", 1), _p2_context(), timezone_name=ZONE.key, now=_at(10),
    )
    register_in_app_sender(lambda *_args: False)
    try:
        service = ProactiveNotificationService(db)
        delivery = service.deliver_in_app(
            owner_id="alice",
            intervention=intervention,
            title="Test",
            body="Test body",
            now=_at(10),
        )
        replay = service.deliver_in_app(
            owner_id="alice",
            intervention=intervention,
            title="Test",
            body="Test body",
            now=_at(10),
        )
    finally:
        register_in_app_sender(None)
    assert delivery.status == "failed"
    assert delivery.receipt["result"] == "FAILED"
    assert delivery.receipt["external_result"] == "FAILED"
    assert replay.replayed is True
    assert replay.status == "failed"
    assert replay.receipt["result"] == "FAILED"


def test_authoritative_task_event_is_evaluated_into_one_plan_proposal(db, monkeypatch) -> None:
    current = datetime.now(ZONE)
    monkeypatch.setattr(platform, "_load_external_events", lambda *_args, **_kwargs: ([], {"connected": False, "stale": True}))
    task = platform.create_task(db, owner_id="alice", values={
        "title": "New assignment",
        "priority": 2,
        "estimated_minutes": 45,
    })
    assert task.source_event_id

    @contextmanager
    def scoped():
        yield db

    monkeypatch.setattr("neuralpal.proactive.runtime.session_scope", scoped)
    first = run_pending_event_evaluations(now=current)
    second = run_pending_event_evaluations(now=current + timedelta(minutes=1))
    assert first["evaluated"] == 1
    assert first["planned"] == 1
    assert first["notified"] == 0
    assert first["failed"] == 0
    assert second["evaluated"] == 0
    plans = list(db.scalars(select(SchedulePlanRecord).where(
        SchedulePlanRecord.owner_id == "alice",
    )))
    assert len(plans) == 1
    assert task.source_event_id in plans[0].proposal_json["proactive_handled_event_ids"]
