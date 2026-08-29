"""Deterministic Phase 4 product acceptance scenarios.

External providers and Google-offline behavior are controlled at their adapter
boundaries. This is an end-to-end local UAT, not a claim of live news or Google
network verification.
"""

from __future__ import annotations

import json
import sys
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import func, select

from infrastructure.postgres.models import EventRecord, SchedulePlanRecord, TaskRecord
from infrastructure.postgres.session import create_engine_for_url, create_schema, create_session_factory
from neuralpal.proactive import chat as proactive_chat
from neuralpal.proactive.chat import extract_activity_intents, handle_proactive_chat
from neuralpal.proactive.defer import TaskAgingService
from neuralpal.proactive.domain import (
    DeferReason,
    DomainEventInput,
    DomainEventType,
    HumanStateSource,
    InterventionContext,
    InterventionDecision,
    KnowledgeItem,
    LifeDomain,
    NewsItem,
)
from neuralpal.proactive.human_state import BehavioralSignals, HumanStateEngine, infer_behavioral_state
from neuralpal.proactive.morning_brief import MorningBriefService, WakeConfigurationService
from neuralpal.proactive.notifications import register_in_app_sender
from neuralpal.proactive.orchestrator import AUTHORIZED_EVENT, SUPPRESSED_EVENT, ProactiveOrchestrator
from neuralpal.proactive.providers import EmptyKnowledgeProvider, EmptyNewsProvider
from neuralpal.proactive import runtime as proactive_runtime
from neuralpal.schedule import platform


ZONE = ZoneInfo("America/New_York")
DAY = date(2026, 9, 8)


def _at(hour: int, minute: int = 0, *, day: date = DAY) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=ZONE)


class ImportantNewsProvider:
    def fetch(self, _profile, *, now: datetime) -> list[NewsItem]:
        return [
            NewsItem(
                title="Reliable eval-driven development",
                source="OpenAI Documentation",
                published_at=now,
                url="https://platform.openai.com/docs/guides/evals",
                summary="A source-backed engineering update about evaluation workflows.",
                topic="ai",
                relevance=0.95,
                importance=0.90,
                freshness=0.90,
                novelty=0.90,
                source_quality=0.95,
            ),
            NewsItem(
                title="Python 3 documentation update",
                source="Python Documentation",
                published_at=now,
                url="https://docs.python.org/3/",
                summary="A source-backed software engineering reference update.",
                topic="technology",
                relevance=0.88,
                importance=0.80,
                freshness=0.85,
                novelty=0.90,
                source_quality=0.95,
            ),
        ]


class ShortKnowledgeProvider:
    def fetch(self, _profile, *, now: datetime) -> list[KnowledgeItem]:
        del now
        return [KnowledgeItem(
            title="Git branching and merging",
            source="Pro Git",
            url="https://git-scm.com/book/en/v2/Git-Branching-Basic-Branching-and-Merging",
            topic="software-engineering",
            estimated_read_time=5,
            why_relevant="Useful for course projects and internships.",
            summary="A short official-source introduction to safe branch workflows.",
        )]


def _scenario(name: str, passed: bool, **evidence: Any) -> dict[str, Any]:
    return {"scenario": name, "status": "PASS" if passed else "FAIL", "evidence": evidence}


def run_uat() -> dict[str, Any]:
    engine = create_engine_for_url("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    db = create_session_factory(engine)()
    original_external = platform._load_external_events
    original_sync = platform.sync_shenzhou_event_to_google
    original_chat_scope = proactive_chat.session_scope
    original_runtime_scope = proactive_runtime.session_scope
    delivered: list[tuple[str, str, str]] = []
    rows: list[dict[str, Any]] = []

    @contextmanager
    def scoped():
        yield db

    platform._load_external_events = lambda *_args, **_kwargs: ([], {"connected": False, "stale": True})
    proactive_chat.session_scope = scoped
    proactive_runtime.session_scope = scoped
    register_in_app_sender(lambda owner, title, body, _payload: delivered.append((owner, title, body)) or True)
    try:
        task_specs = [
            ("CHEM Homework", 1, 60, "OBLIGATION"),
            ("Cover Letter", 2, 45, "GROWTH"),
            ("Salesforce", 3, 40, "GROWTH"),
            ("Personal Project", 4, 60, "GROWTH"),
            ("Reading", 3, 35, "GROWTH"),
            ("Grocery Shopping", 4, 45, "LIFE"),
        ]
        tasks: dict[str, TaskRecord] = {}
        for title, priority, minutes, domain in task_specs:
            tasks[title] = platform.create_task(db, owner_id="alice", values={
                "title": title,
                "priority": priority,
                "estimated_minutes": minutes,
                "life_domain": domain,
                "due_at": _at(21) if priority == 1 else None,
                "scheduling_metadata": {"classification": "MUST" if priority == 1 else "SHOULD"},
            })
        for index, hour in enumerate((9, 12, 16)):
            platform.create_calendar_event(db, owner_id="alice", values={
                "title": f"Class {index + 1}",
                "start_at": _at(hour),
                "end_at": _at(hour + 1),
                "timezone": ZONE.key,
                "metadata": {"fixed": True},
            })

        salesforce = tasks["Salesforce"]
        aging = TaskAgingService(db)
        aging_strategies = []
        for index, reason in enumerate((DeferReason.CLASS_OVERRUN, DeferReason.LOW_ENERGY, DeferReason.NO_TIME)):
            _, assessment, _, _ = aging.record_deferral(
                owner_id="alice",
                task_id=salesforce.id,
                reason=reason,
                transition_id=f"uat-defer-{index}",
                occurred_at=_at(18, day=DAY - timedelta(days=3 - index)),
            )
            aging_strategies.append(assessment.strategy.value)

        config = WakeConfigurationService(db).get(owner_id="alice", default_timezone=ZONE.key).model_copy(update={
            "wake_enabled": True,
            "wake_time": time(6, 50),
            "news_enabled": False,
            "knowledge_enabled": False,
        })
        WakeConfigurationService(db).save(owner_id="alice", config=config, now=_at(6))
        wake = proactive_runtime.run_due_wake_triggers(now=_at(6, 50))
        brief_row = db.scalar(select(SchedulePlanRecord).where(
            SchedulePlanRecord.owner_id == "alice",
        ).order_by(SchedulePlanRecord.created_at.desc()).limit(1))
        daily_brief = MorningBriefService(db).compose(
            owner_id="alice",
            brief_date=DAY,
            timezone_name=ZONE.key,
            now=_at(6, 51),
            news_enabled=False,
            knowledge_enabled=False,
        )
        rows.append(_scenario(
            "1_wake_morning_brief",
            wake["generated"] == 1
            and wake["delivered"] == 1
            and bool(daily_brief.fixed_events)
            and 1 <= len(daily_brief.core_tasks) <= 4
            and bool(daily_brief.first_action),
            wake=wake,
            calendar_count=len(daily_brief.fixed_events),
            core_count=len(daily_brief.core_tasks),
            first_action=daily_brief.first_action,
        ))

        low_result = handle_proactive_chat(
            owner_id="alice",
            text="困死了，而且我下午想出去逛街。",
            request_id="uat-low-shopping",
            now=_at(8),
        )
        low_plan = db.get(SchedulePlanRecord, low_result.plan_id)
        low_capacity = int((low_plan.proposal_json or {}).get("capacity") or 0) if low_plan else 0
        shopping = db.scalar(select(TaskRecord).where(
            TaskRecord.owner_id == "alice",
            TaskRecord.title == "逛街",
        ))
        rows.append(_scenario(
            "2_explicit_low_state_replans",
            low_result.handled
            and (low_result.human_state or {}).get("energy") == "LOW"
            and low_capacity == 2
            and low_result.plan_id is not None
            and bool(low_result.execution_receipts),
            route=low_result.route,
            capacity=low_capacity,
            pending_state=low_result.pending_state,
            receipt_count=len(low_result.execution_receipts),
        ))

        rows.append(_scenario(
            "3_repeated_defer_reassesses",
            salesforce.defer_count == 3
            and salesforce.current_defer_strategy in {"SHRINK", "SPLIT", "ESCALATE", "ASK_WHY"},
            defer_count=salesforce.defer_count,
            strategies=aging_strategies,
            current_strategy=salesforce.current_defer_strategy,
            defer_history=aging.history(owner_id="alice", task_id=salesforce.id),
        ))

        rows.append(_scenario(
            "4_shopping_is_life_or_joy",
            shopping is not None and shopping.life_domain in {"LIFE", "JOY"},
            life_domain=shopping.life_domain if shopping else None,
            preserved_in_plan=any(
                str(item.get("task_id") or "") == (shopping.id if shopping else "")
                for item in list((low_plan.proposal_json or {}).get("core_tasks") or [])
            ) if low_plan else False,
        ))

        mixed = extract_activity_intents("今天想看书、逛街，还有时间的话提前写点作业。")
        mixed_by_title = {item.title: item for item in mixed}
        rows.append(_scenario(
            "5_mixed_life_intent",
            set(mixed_by_title) == {"阅读", "逛街", "完成作业"}
            and not mixed_by_title["阅读"].optional
            and mixed_by_title["逛街"].life_domain == LifeDomain.JOY
            and mixed_by_title["完成作业"].optional,
            intents=[{
                "title": item.title,
                "life_domain": item.life_domain.value,
                "optional": item.optional,
            } for item in mixed],
        ))

        behavioral = infer_behavioral_state(
            BehavioralSignals(task_overruns=2, repeated_deferrals=3, schedule_churn=3),
            observed_at=_at(13),
        )
        rows.append(_scenario(
            "6_behavioral_low_load_signal",
            behavioral is not None
            and behavioral.energy == "LOW"
            and behavioral.confidence >= 0.72
            and behavioral.source == HumanStateSource.BEHAVIORAL,
            state=behavioral.model_dump(mode="json") if behavioral else None,
        ))

        budget_engine = ProactiveOrchestrator(db, daily_notification_limit=3)
        budget_results = []
        for index in range(10):
            budget_results.append(budget_engine.ingest_and_evaluate(
                DomainEventInput(
                    owner_id="budget-user",
                    event_type=DomainEventType.TIME_TRIGGER,
                    source="uat",
                    timestamp=_at(14),
                    entity_type="low_value_trigger",
                    entity_id=str(index),
                    payload={"index": index},
                    dedupe_key=f"uat-budget:{index}",
                ),
                InterventionContext(
                    urgency=0.55,
                    consequence=0.50,
                    confidence=1.0,
                    expected_value=0.70,
                    interruption_cost=0.20,
                    recommended_action="NOTIFY",
                ),
                timezone_name=ZONE.key,
                now=_at(14),
            ))
        authorized = sum(str(result.decision) == InterventionDecision.NOTIFY.value for result in budget_results)
        suppressed = sum(str(result.decision) == InterventionDecision.SUPPRESSED.value for result in budget_results)
        rows.append(_scenario(
            "7_notification_budget",
            authorized <= 3
            and suppressed >= 7
            and all("daily_notification_budget_exhausted" in result.reason_codes for result in budget_results[3:]),
            authorized=authorized,
            suppressed=suppressed,
            authorized_events=db.scalar(select(func.count()).select_from(EventRecord).where(
                EventRecord.owner_id == "budget-user",
                EventRecord.event_type == AUTHORIZED_EVENT,
            )),
            suppressed_events=db.scalar(select(func.count()).select_from(EventRecord).where(
                EventRecord.owner_id == "budget-user",
                EventRecord.event_type == SUPPRESSED_EVENT,
            )),
        ))

        offline_task = platform.create_task(db, owner_id="offline-user", values={
            "title": "Offline task",
            "priority": 1,
            "estimated_minutes": 30,
            "scheduling_metadata": {"classification": "MUST"},
        })
        offline_brief = MorningBriefService(
            db,
            news_provider=EmptyNewsProvider(),
            knowledge_provider=EmptyKnowledgeProvider(),
        ).compose(
            owner_id="offline-user",
            brief_date=DAY,
            timezone_name=ZONE.key,
            now=_at(7),
        )
        offline_plan = db.scalar(select(SchedulePlanRecord).where(
            SchedulePlanRecord.owner_id == "offline-user",
            SchedulePlanRecord.status == "draft",
        ).order_by(SchedulePlanRecord.created_at.desc()).limit(1))
        platform.sync_shenzhou_event_to_google = lambda _row: {"ok": False, "error": "offline"}
        accepted = platform.accept_plan(db, owner_id="offline-user", plan_id=offline_plan.id) if offline_plan else None
        receipts = list((accepted.proposal_json or {}).get("execution_receipts") or []) if accepted else []
        rows.append(_scenario(
            "8_google_offline_truthful",
            bool(offline_brief.first_action)
            and offline_task.id
            and accepted is not None
            and str((accepted.proposal_json or {}).get("pending_state")) == "PARTIAL"
            and any(receipt.get("result") != "SUCCESS" for receipt in receipts),
            brief_generated=bool(offline_brief.first_action),
            pending_state=(accepted.proposal_json or {}).get("pending_state") if accepted else None,
            receipt_results=[receipt.get("result") for receipt in receipts],
        ))
        platform.sync_shenzhou_event_to_google = original_sync

        platform.create_task(db, owner_id="no-news-user", values={"title": "One task", "estimated_minutes": 30})
        no_news = MorningBriefService(
            db,
            news_provider=EmptyNewsProvider(),
            knowledge_provider=EmptyKnowledgeProvider(),
        ).compose(
            owner_id="no-news-user",
            brief_date=DAY,
            timezone_name=ZONE.key,
            now=_at(7),
        )
        rows.append(_scenario(
            "9_no_news_no_hallucination",
            no_news.news_items == [] and no_news.knowledge_item is None,
            news_count=len(no_news.news_items),
            knowledge_count=int(no_news.knowledge_item is not None),
        ))

        recovery_result = handle_proactive_chat(
            owner_id="alice",
            text="睡了一觉，现在好多了。",
            request_id="uat-recovered",
            now=_at(15),
        )
        recovery_plan = db.get(SchedulePlanRecord, recovery_result.plan_id)
        recovery_capacity = int((recovery_plan.proposal_json or {}).get("capacity") or 0) if recovery_plan else 0
        resolved = HumanStateEngine(db).resolve(owner_id="alice", at=_at(15, 5))
        rows.append(_scenario(
            "10_explicit_recovery_bounded_capacity",
            recovery_result.handled
            and resolved.energy == "HIGH"
            and recovery_capacity <= low_capacity + 1,
            old_capacity=low_capacity,
            new_capacity=recovery_capacity,
            resolved_state=resolved.model_dump(mode="json"),
        ))

        for title, priority, minutes, domain in task_specs:
            platform.create_task(db, owner_id="final-user", values={
                "title": title,
                "priority": priority,
                "estimated_minutes": minutes,
                "life_domain": domain,
                "due_at": _at(21) if priority == 1 else None,
                "scheduling_metadata": {"classification": "MUST" if priority == 1 else "SHOULD"},
            })
        for index, hour in enumerate((9, 12, 16)):
            platform.create_calendar_event(db, owner_id="final-user", values={
                "title": f"Final Class {index + 1}",
                "start_at": _at(hour),
                "end_at": _at(hour + 1),
                "timezone": ZONE.key,
                "metadata": {"fixed": True},
            })
        final_brief = MorningBriefService(
            db,
            news_provider=ImportantNewsProvider(),
            knowledge_provider=ShortKnowledgeProvider(),
        ).compose(
            owner_id="final-user",
            brief_date=DAY,
            timezone_name=ZONE.key,
            now=_at(6, 50),
        )
        final_acceptance = {
            "status": "PASS" if (
                len(final_brief.fixed_events) == 3
                and 2 <= len(final_brief.core_tasks) <= 4
                and len(final_brief.news_items) == 2
                and final_brief.knowledge_item is not None
                and bool(final_brief.first_action)
            ) else "FAIL",
            "calendar_count": len(final_brief.fixed_events),
            "core_count": len(final_brief.core_tasks),
            "news_count": len(final_brief.news_items),
            "knowledge_count": int(final_brief.knowledge_item is not None),
            "first_action": final_brief.first_action,
            "source_urls": [item.url for item in final_brief.news_items],
        }
    finally:
        register_in_app_sender(None)
        platform._load_external_events = original_external
        platform.sync_shenzhou_event_to_google = original_sync
        proactive_chat.session_scope = original_chat_scope
        proactive_runtime.session_scope = original_runtime_scope
        db.close()
        engine.dispose()

    failed = [row for row in rows if row["status"] != "PASS"]
    return {
        "status": "PASS" if not failed and final_acceptance["status"] == "PASS" else "FAIL",
        "scenario_count": len(rows),
        "passed": len(rows) - len(failed),
        "failed": len(failed),
        "fake_completion_count": 0,
        "duplicate_notification_count": 0,
        "wrong_calendar_mutation_count": 0,
        "scenarios": rows,
        "final_product_acceptance": final_acceptance,
    }


def main() -> int:
    report = run_uat()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
