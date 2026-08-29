"""Canonical HumanState persistence, precedence, TTL, and safe inference."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from infrastructure.postgres.models import (
    CalendarEventRecord,
    EventRecord,
    TaskAllocationRecord,
    TaskRecord,
    WorldStateSnapshotRecord,
)
from neuralpal.execution_receipts import SUCCESS, make_execution_receipt
from neuralpal.life_loop.domain import new_id
from neuralpal.life_loop.locking import acquire_owner_lock
from neuralpal.proactive.domain import (
    DomainEventInput,
    DomainEventType,
    HumanState,
    HumanStateSource,
    WorkingMode,
)
from neuralpal.proactive.events import ProactiveEventStore


_SOURCE_RANK = {
    HumanStateSource.EXPLICIT.value: 5,
    HumanStateSource.CHECK_IN.value: 4,
    HumanStateSource.BEHAVIORAL.value: 3,
    HumanStateSource.PHYSIOLOGICAL.value: 2,
    HumanStateSource.BASELINE.value: 1,
}
_DEFAULT_TTL = {
    HumanStateSource.EXPLICIT: timedelta(hours=4),
    HumanStateSource.CHECK_IN: timedelta(hours=6),
    HumanStateSource.BEHAVIORAL: timedelta(hours=2),
    HumanStateSource.PHYSIOLOGICAL: timedelta(hours=1),
    HumanStateSource.BASELINE: timedelta(hours=24),
}
_STATE_FIELDS = (
    "time_state",
    "location_state",
    "activity_state",
    "attention_state",
    "energy_state",
    "human_state",
    "schedule_state",
    "goal_state",
    "project_state",
    "open_loop_state",
    "device_state",
    "environment_state",
    "risk_state",
    "communication_state",
)


class PhysiologicalStateProvider(Protocol):
    """Future adapter boundary; Phase 4 does not implement wearable access."""

    def read_scheduling_state(self, owner_id: str, *, at: datetime) -> HumanState | None: ...


@dataclass(frozen=True)
class BehavioralSignals:
    task_overruns: int = 0
    repeated_deferrals: int = 0
    task_rejections: int = 0
    completed_focus_blocks: int = 0
    schedule_churn: int = 0
    longest_focus_minutes: int = 0
    fixed_event_minutes: int = 0


def infer_behavioral_state(signals: BehavioralSignals, *, observed_at: datetime) -> HumanState | None:
    """Infer a scheduling mode only; never emit a medical conclusion."""

    pressure = (
        min(signals.task_overruns, 3) * 0.18
        + min(signals.repeated_deferrals, 3) * 0.14
        + min(signals.task_rejections, 3) * 0.10
        + min(signals.schedule_churn, 4) * 0.08
        + (0.16 if signals.longest_focus_minutes >= 120 else 0.0)
        + (0.14 if signals.fixed_event_minutes >= 360 else 0.0)
    )
    recovery = min(signals.completed_focus_blocks, 4) * 0.04
    confidence = round(max(0.0, min(0.96, 0.45 + pressure - recovery)), 3)
    if confidence < 0.72:
        return None
    return HumanState(
        energy="LOW",
        focus="LOW" if signals.task_overruns >= 2 or signals.longest_focus_minutes >= 120 else "NORMAL",
        stress="HIGH" if signals.schedule_churn >= 3 or signals.fixed_event_minutes >= 420 else "NORMAL",
        decision_fatigue="HIGH" if signals.task_rejections >= 2 or signals.schedule_churn >= 3 else "NORMAL",
        working_mode=WorkingMode.LOW,
        confidence=confidence,
        source=HumanStateSource.BEHAVIORAL,
        observed_at=observed_at,
        expires_at=observed_at + _DEFAULT_TTL[HumanStateSource.BEHAVIORAL],
        reason_codes=[
            code
            for condition, code in (
                (signals.task_overruns >= 2, "repeated_task_overrun"),
                (signals.repeated_deferrals >= 2, "repeated_deferral"),
                (signals.task_rejections >= 2, "repeated_rejection"),
                (signals.schedule_churn >= 3, "schedule_churn"),
                (signals.longest_focus_minutes >= 120, "long_focus_session"),
                (signals.fixed_event_minutes >= 360, "dense_fixed_schedule"),
            )
            if condition
        ],
    )


def explicit_state_from_text(text: str, *, observed_at: datetime) -> HumanState | None:
    """Recognize semantic state families even when mixed with other intents."""

    low = str(text or "").casefold()
    recovered = any(token in low for token in (
        "睡了一觉", "睡了会", "休息好了", "好多了", "恢复了", "精神回来了",
        "refreshed", "feel better", "energy is back",
    ))
    exhausted = any(token in low for token in (
        "困死", "累死", "太累", "特别累", "没力气", "没精神", "脑子不转",
        "exhausted", "drained", "really tired",
    ))
    high = recovered or any(token in low for token in ("精神很好", "状态很好", "精力很好", "很有精神"))
    normal = any(token in low for token in ("感觉一般", "状态一般", "还行", "normal energy"))
    if exhausted and not recovered:
        energy, mode, reasons = "LOW", WorkingMode.LOW, ["explicit_low_energy"]
    elif high:
        energy, mode, reasons = "HIGH", WorkingMode.HIGH, ["explicit_energy_recovery" if recovered else "explicit_high_energy"]
    elif normal:
        energy, mode, reasons = "NORMAL", WorkingMode.NORMAL, ["explicit_normal_energy"]
    else:
        return None
    return HumanState(
        energy=energy,
        focus="LOW" if "脑子不转" in low else "NORMAL",
        stress="HIGH" if any(token in low for token in ("压力", "焦虑", "崩溃", "overwhelmed")) else "NORMAL",
        decision_fatigue="HIGH" if any(token in low for token in ("不想决定", "脑子不转", "选择困难")) else "NORMAL",
        working_mode=mode,
        confidence=1.0,
        source=HumanStateSource.EXPLICIT,
        observed_at=observed_at,
        expires_at=observed_at + _DEFAULT_TTL[HumanStateSource.EXPLICIT],
        reason_codes=reasons,
    )


class HumanStateEngine:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.events = ProactiveEventStore(session)

    def resolve(self, *, owner_id: str, at: datetime | None = None) -> HumanState:
        current = at or datetime.now(timezone.utc)
        rows = list(self.session.scalars(
            select(WorldStateSnapshotRecord).where(
                WorldStateSnapshotRecord.owner_id == owner_id,
            ).order_by(WorldStateSnapshotRecord.recorded_at.desc(), WorldStateSnapshotRecord.id.desc()).limit(100)
        ))
        candidates: list[HumanState] = []
        for row in rows:
            raw = dict(row.human_state or {})
            if not raw:
                continue
            try:
                state = HumanState.model_validate(raw)
            except Exception:
                continue
            if state.expires_at <= current:
                continue
            if state.source == HumanStateSource.BEHAVIORAL and state.confidence < 0.72:
                continue
            candidates.append(state)
        if candidates:
            selected = max(
                candidates,
                key=lambda value: (_SOURCE_RANK[str(value.source)], value.observed_at),
            )
            total = max(1.0, (selected.expires_at - selected.observed_at).total_seconds())
            remaining = max(0.0, (selected.expires_at - current).total_seconds())
            decayed_confidence = max(0.5, min(1.0, remaining / total)) * selected.confidence
            return selected.model_copy(update={"confidence": round(decayed_confidence, 3)})

        # Only pre-HumanState projections may use the legacy energy fallback.
        # Otherwise an expired LOW/HIGH state would silently become a fresh
        # 24-hour baseline and defeat TTL semantics.
        legacy = next((
            row for row in rows
            if not dict(row.human_state or {})
            and dict(row.energy_state or {}).get("level")
        ), None)
        if legacy is not None:
            level = str(dict(legacy.energy_state or {}).get("level") or "NORMAL").upper()
            if level not in {"LOW", "NORMAL", "HIGH"}:
                level = "NORMAL"
            return HumanState(
                energy=level,
                working_mode=WorkingMode(level),
                confidence=max(0.3, min(float(legacy.confidence or 0.5), 0.7)),
                source=HumanStateSource.BASELINE,
                observed_at=current,
                expires_at=current + _DEFAULT_TTL[HumanStateSource.BASELINE],
                reason_codes=["legacy_energy_projection"],
            )
        return HumanState(
            observed_at=current,
            expires_at=current + _DEFAULT_TTL[HumanStateSource.BASELINE],
            reason_codes=["historical_baseline"],
        )

    def update(
        self,
        *,
        owner_id: str,
        state: HumanState,
        dedupe_key: str,
        source_text_hash: str = "",
    ) -> tuple[WorldStateSnapshotRecord, dict[str, object], bool]:
        acquire_owner_lock(self.session, owner_id)
        event_type = (
            DomainEventType.BEHAVIORAL_STATE_SIGNAL
            if state.source == HumanStateSource.BEHAVIORAL
            else DomainEventType.USER_STATE_CHANGED
        )
        normalized = self.events.normalize(DomainEventInput(
            owner_id=owner_id,
            event_type=event_type,
            source="human_state_engine",
            timestamp=state.observed_at,
            entity_type="human_state",
            entity_id=owner_id,
            payload={
                "state": state.model_dump(mode="json"),
                "source_text_hash": source_text_hash,
                "medical_diagnosis": False,
            },
            confidence=state.confidence,
            dedupe_key=dedupe_key,
            actor_type="user" if state.source in {HumanStateSource.EXPLICIT, HumanStateSource.CHECK_IN} else "system",
            actor_id=owner_id if state.source in {HumanStateSource.EXPLICIT, HumanStateSource.CHECK_IN} else "human-state-engine",
            sensitivity="sensitive",
        ))
        if normalized.replayed:
            existing = self.session.scalar(select(WorldStateSnapshotRecord).where(
                WorldStateSnapshotRecord.owner_id == owner_id,
                WorldStateSnapshotRecord.as_of_event_id == normalized.record.id,
            ).limit(1))
            if existing is None:
                raise RuntimeError("state event exists without its projection")
            return existing, self._receipt(existing, before={}, replayed=True), True

        prior = self.session.scalar(select(WorldStateSnapshotRecord).where(
            WorldStateSnapshotRecord.owner_id == owner_id,
        ).order_by(WorldStateSnapshotRecord.recorded_at.desc(), WorldStateSnapshotRecord.id.desc()).limit(1))
        copied = {name: dict(getattr(prior, name, {}) or {}) for name in _STATE_FIELDS}
        before = dict(copied.get("human_state") or {})
        state_payload = state.model_dump(mode="json")
        copied["human_state"] = state_payload
        copied["energy_state"] = {
            **dict(copied.get("energy_state") or {}),
            "level": state.energy,
            "source": str(state.source),
            "updated_at": state.observed_at.isoformat(),
            "expires_at": state.expires_at.isoformat(),
        }
        row = WorldStateSnapshotRecord(
            id=new_id(),
            owner_id=owner_id,
            as_of_event_id=normalized.record.id,
            captured_at=state.observed_at,
            recorded_at=datetime.now(timezone.utc),
            valid_until=state.expires_at,
            source_reference_id=prior.source_reference_id if prior is not None else None,
            confidence=state.confidence,
            sensitivity="sensitive",
            **copied,
        )
        self.session.add(row)
        self.session.flush()
        return row, self._receipt(row, before=before, replayed=False), False

    @staticmethod
    def _receipt(
        row: WorldStateSnapshotRecord,
        *,
        before: dict[str, object],
        replayed: bool,
    ) -> dict[str, object]:
        return make_execution_receipt(
            "UPDATE",
            result=SUCCESS,
            entity_id=row.id,
            local_result=SUCCESS,
            external_result="NOT_APPLICABLE",
            before={"human_state": before},
            after={"human_state": dict(row.human_state or {})},
            details={"resource": "HumanState", "replayed": replayed},
        )


class BehavioralStateService:
    """Project recent scheduling behavior into a cautious, expiring state."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def evaluate(self, *, owner_id: str, at: datetime) -> HumanState | None:
        window_start = at - timedelta(hours=6)
        events = list(self.session.scalars(select(EventRecord).where(
            EventRecord.owner_id == owner_id,
            EventRecord.occurred_at >= window_start,
            EventRecord.occurred_at <= at,
        )))
        tasks = list(self.session.scalars(select(TaskRecord).where(
            TaskRecord.owner_id == owner_id,
            TaskRecord.status.notin_(("completed", "cancelled")),
        )))
        allocations = list(self.session.scalars(select(TaskAllocationRecord).where(
            TaskAllocationRecord.owner_id == owner_id,
        )))
        day_start = at.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        calendar_rows = list(self.session.scalars(select(CalendarEventRecord).where(
            CalendarEventRecord.owner_id == owner_id,
            CalendarEventRecord.status == "confirmed",
            CalendarEventRecord.start_at < day_end,
            CalendarEventRecord.end_at > day_start,
        )))
        signals = BehavioralSignals(
            task_overruns=sum(row.event_type == DomainEventType.TASK_OVERRUN.value for row in events),
            repeated_deferrals=sum(max(0, int(row.defer_count or 0)) >= 2 for row in tasks),
            task_rejections=sum(
                row.event_type == "event.proactive_notification_reaction.v1"
                and str((row.payload or {}).get("reaction") or "") == "REJECT"
                for row in events
            ),
            completed_focus_blocks=sum(row.status == "completed" for row in allocations),
            schedule_churn=sum(row.event_type == DomainEventType.CALENDAR_CHANGED.value for row in events),
            longest_focus_minutes=max((int(row.planned_minutes or 0) for row in allocations), default=0),
            fixed_event_minutes=sum(
                max(0, int((row.end_at - row.start_at).total_seconds() // 60))
                for row in calendar_rows
                if row.kind != "focus_block"
            ),
        )
        state = infer_behavioral_state(signals, observed_at=at)
        if state is None:
            return None
        key = f"behavioral-state:{owner_id}:{at:%Y%m%d%H}"
        event_store = ProactiveEventStore(self.session)
        if event_store.repo.get_event_by_idempotency(owner_id, key) is not None:
            return HumanStateEngine(self.session).resolve(owner_id=owner_id, at=at)
        HumanStateEngine(self.session).update(owner_id=owner_id, state=state, dedupe_key=key)
        return state


__all__ = [
    "BehavioralSignals",
    "BehavioralStateService",
    "HumanStateEngine",
    "PhysiologicalStateProvider",
    "explicit_state_from_text",
    "infer_behavioral_state",
]
