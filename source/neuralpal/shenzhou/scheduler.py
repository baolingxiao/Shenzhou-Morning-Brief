# -*- coding: utf-8 -*-
"""沈昼世界定时任务：日结/流水线/拉取上下文 + 主动消息 + 长期压缩归档。"""

from __future__ import annotations

import logging
import threading
from datetime import date, datetime
from zoneinfo import ZoneInfo

from neuralpal.config import get_settings
from neuralpal.shenzhou.context_archive import run_context_archive
from neuralpal.shenzhou.client import fetch_life_context, ping, run_daily_pipeline, sync_planning_snapshot
from neuralpal.shenzhou.proactive import proactive_status, run_proactive_outreach
from neuralpal.shenzhou.sync import cache_life_context, push_user_day_to_world

logger = logging.getLogger(__name__)

_scheduler_lock = threading.Lock()
_scheduler_started = False


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().shenzhou_timezone)


def _now_local() -> datetime:
    return datetime.now(_tz())


def job_sync_user_day(session_id: str | None = None) -> dict:
    settings = get_settings()
    sid = (session_id or settings.shenzhou_default_session_id).strip()
    if not sid:
        logger.warning("[shenzhou-scheduler] skip user sync: no session_id")
        return {"ok": False, "reason": "no_session"}
    try:
        result = push_user_day_to_world(
            sid,
            _now_local().date(),
            user_display_name=settings.shenzhou_user_display_name,
        )
        return {"ok": True, "result": result}
    except Exception as exc:
        logger.exception("[shenzhou-scheduler] user day sync failed")
        return {"ok": False, "error": str(exc)}


def job_world_daily_pipeline(*, skip_bulk_fix: bool = False, skip_simulation: bool = False) -> dict:
    try:
        result = run_daily_pipeline(
            _now_local().date(),
            skip_bulk_fix=skip_bulk_fix,
            skip_simulation=skip_simulation,
        )
        return {"ok": True, "result": result}
    except Exception as exc:
        logger.exception("[shenzhou-scheduler] daily pipeline failed")
        return {"ok": False, "error": str(exc)}


def job_pull_life_context() -> dict:
    today = _now_local().date()
    try:
        ctx = fetch_life_context(today)
        path = cache_life_context(ctx, today)
        out: dict = {"ok": True, "cache": str(path), "date": today.isoformat()}
        settings = get_settings()
        if settings.shenzhou_world_knowledge_auto_sync:
            try:
                from neuralpal.memory.admin_service import sync_shenzhou_world_knowledge
                from neuralpal.memory.character_palace import palace_paths_for_character_id

                _, _, name = palace_paths_for_character_id(None)
                out["world_knowledge"] = sync_shenzhou_world_knowledge(name)
            except Exception as exc:
                logger.warning("[shenzhou-scheduler] world knowledge sync after pull failed: %s", exc)
        return out
    except Exception as exc:
        logger.exception("[shenzhou-scheduler] pull life context failed")
        return {"ok": False, "error": str(exc)}


def job_sync_planning(owner_id: str | None = None) -> dict:
    """Publish canonical planning state and persist world proposals locally."""
    settings = get_settings()
    session_owner = settings.shenzhou_default_session_id.strip()
    if session_owner.startswith("user-"):
        session_owner = session_owner[5:]
    owner = (owner_id or settings.shenzhou_planning_owner_id or session_owner or settings.shenzhou_user_entity_slug).strip()
    try:
        from infrastructure.postgres.session import session_scope
        from neuralpal.schedule.platform import ingest_world_proposals, planning_snapshot

        with session_scope() as db:
            snapshot = planning_snapshot(
                db,
                owner_id=owner,
                start_day=_now_local().date(),
                days=7,
                timezone_name=settings.shenzhou_timezone,
            )
        result = sync_planning_snapshot(snapshot)
        callback = ((result.get("data") or {}).get("callbackPayload") or {}) if isinstance(result, dict) else {}
        accepted = 0
        if callback:
            with session_scope() as db:
                accepted = ingest_world_proposals(db, callback)
        return {"ok": True, "snapshot_version": snapshot["snapshot_version"], "accepted": accepted, "result": result}
    except Exception as exc:
        logger.exception("[shenzhou-scheduler] planning sync failed")
        return {"ok": False, "error": str(exc)}


def job_archive_life_context(*, backfill: bool = False) -> dict:
    try:
        result = run_context_archive(now=_now_local(), backfill=backfill)
        return {"ok": bool(result.get("ok", True)), "result": result}
    except Exception as exc:
        logger.exception("[shenzhou-scheduler] archive life context failed")
        return {"ok": False, "error": str(exc)}


def job_proactive_message(*, force: bool = False) -> dict:
    try:
        result = run_proactive_outreach(now=_now_local(), force=force)
        return {"ok": bool(result.get("ok", True)), "result": result}
    except Exception as exc:
        logger.exception("[shenzhou-scheduler] proactive message failed")
        return {"ok": False, "error": str(exc)}


def job_proactive_daily_life() -> dict:
    """Run the Phase 4 event-driven wake/brief and evening-wrap adapters."""
    try:
        from neuralpal.proactive.runtime import run_proactive_cycle

        return {"ok": True, "result": run_proactive_cycle(now=_now_local())}
    except Exception as exc:
        logger.exception("[shenzhou-scheduler] proactive daily-life cycle failed")
        return {"ok": False, "error": str(exc)}


def _should_run(hour: int, minute: int, last_key: str, state: dict) -> bool:
    now = _now_local()
    key = f"{now.date().isoformat()}:{hour:02d}:{minute:02d}"
    if now.hour == hour and now.minute == minute and state.get(last_key) != key:
        state[last_key] = key
        return True
    return False


def _should_run_every(minutes: int, last_key: str, state: dict) -> bool:
    if minutes <= 0:
        return False
    now = _now_local()
    slot = (now.hour * 60 + now.minute) // minutes
    key = f"{now.date().isoformat()}:{slot}"
    if state.get(last_key) == key:
        return False
    state[last_key] = key
    return True


def _tick(state: dict) -> None:
    settings = get_settings()
    world_enabled = bool(settings.shenzhou_integration_enabled)
    calendar_proactive = bool(
        settings.google_calendar_enabled and settings.google_calendar_proactive_enabled
    )
    proactive_engine = bool(settings.shenzhou_proactive_engine_enabled)
    if not world_enabled and not calendar_proactive and not proactive_engine:
        return

    if world_enabled and _should_run(settings.shenzhou_sync_hour, settings.shenzhou_sync_minute, "last_sync", state):
        logger.info("[shenzhou-scheduler] running 23:59 user day sync")
        job_sync_user_day()

    if world_enabled and _should_run(
        settings.shenzhou_pipeline_hour,
        settings.shenzhou_pipeline_minute,
        "last_pipeline",
        state,
    ):
        logger.info("[shenzhou-scheduler] running world daily pipeline")
        job_world_daily_pipeline()

    if world_enabled and _should_run(
        settings.shenzhou_pull_hour,
        settings.shenzhou_pull_minute,
        "last_pull",
        state,
    ):
        logger.info("[shenzhou-scheduler] pulling life context")
        job_pull_life_context()
        if settings.shenzhou_context_archive_enabled:
            logger.info("[shenzhou-scheduler] archiving life context after pull")
            job_archive_life_context(backfill=False)

    if world_enabled and settings.shenzhou_context_archive_enabled and _should_run_every(60, "last_archive_hour", state):
        job_archive_life_context(backfill=False)

    if world_enabled and _should_run_every(15, "last_planning_sync", state):
        job_sync_planning()

    if proactive_engine and _should_run_every(1, "last_proactive_daily_life", state):
        job_proactive_daily_life()

    # The legacy path predates the centralized notification budget. It remains
    # available as a rollback switch, but never runs alongside the Phase 4 engine.
    if settings.shenzhou_proactive_message_enabled and not proactive_engine:
        if _should_run_every(settings.shenzhou_proactive_check_interval_minutes, "last_proactive", state):
            job_proactive_message(force=False)


def _scheduler_loop(interval_seconds: int) -> None:
    import time

    state: dict = {}
    logger.info("[shenzhou-scheduler] started interval=%ss tz=%s", interval_seconds, get_settings().shenzhou_timezone)
    while True:
        try:
            _tick(state)
        except Exception:
            logger.exception("[shenzhou-scheduler] tick failed")
        time.sleep(interval_seconds)


def start_shenzhou_scheduler(*, interval_seconds: int = 30) -> bool:
    global _scheduler_started
    settings = get_settings()
    calendar_proactive = bool(
        settings.google_calendar_enabled and settings.google_calendar_proactive_enabled
    )
    if (
        not settings.shenzhou_integration_enabled
        and not calendar_proactive
        and not settings.shenzhou_proactive_engine_enabled
    ) or not settings.shenzhou_scheduler_enabled:
        logger.info("[shenzhou-scheduler] disabled (integration=%s calendar=%s scheduler=%s)",
                    settings.shenzhou_integration_enabled, calendar_proactive, settings.shenzhou_scheduler_enabled)
        return False

    with _scheduler_lock:
        if _scheduler_started:
            return True
        if settings.shenzhou_integration_enabled and settings.shenzhou_world_api_url.strip() and not ping():
            logger.warning(
                "[shenzhou-scheduler] world engine not reachable at %s — scheduler still started",
                settings.shenzhou_world_api_url,
            )
        t = threading.Thread(
            target=_scheduler_loop,
            args=(interval_seconds,),
            name="shenzhou-scheduler",
            daemon=True,
        )
        t.start()
        _scheduler_started = True
        return True


def run_daily_for_user(user_id: str, *, companion_instance_id: str | None = None) -> None:
    del companion_instance_id
    job_sync_user_day(user_id)


def scheduler_status() -> dict[str, object]:
    s = get_settings()
    return {
        "enabled": s.shenzhou_scheduler_enabled and (
            s.shenzhou_integration_enabled
            or (s.google_calendar_enabled and s.google_calendar_proactive_enabled)
            or s.shenzhou_proactive_engine_enabled
        ),
        "proactive_engine_enabled": s.shenzhou_proactive_engine_enabled,
        "proactive": proactive_status(),
        "context_archive": {
            "enabled": s.shenzhou_context_archive_enabled,
            "keep_raw_days": s.shenzhou_context_keep_raw_days,
        },
    }
