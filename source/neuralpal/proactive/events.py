"""Append-only normalized event intake for proactive evaluation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from infrastructure.postgres.models import EventRecord
from infrastructure.postgres.repositories import LifeLoopRepository
from neuralpal.life_loop.domain import Event, Sensitivity, new_id, utc_now
from neuralpal.life_loop.errors import IdempotencyConflictError
from neuralpal.life_loop.locking import acquire_owner_lock
from neuralpal.proactive.domain import DomainEventInput


def _json_default(value: object) -> str:
    if isinstance(value, datetime):
        aware = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return aware.astimezone(timezone.utc).isoformat()
    return str(value)


def canonical_hash(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=_json_default,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class NormalizedEvent:
    record: EventRecord
    replayed: bool


class ProactiveEventStore:
    """Owner-scoped event writer using the existing canonical EventRecord."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = LifeLoopRepository(session)

    def normalize(self, value: DomainEventInput) -> NormalizedEvent:
        acquire_owner_lock(self.session, value.owner_id)
        event_type = str(value.event_type)
        digest = canonical_hash({
            "event_type": event_type,
            "source": value.source,
            "timestamp": value.timestamp,
            "entity_type": value.entity_type,
            "entity_id": value.entity_id,
            "payload": value.payload,
            "confidence": value.confidence,
        })
        existing = self.repo.get_event_by_idempotency(value.owner_id, value.dedupe_key)
        if existing is not None:
            if self.repo.existing_event_payload_hash(existing) != digest:
                raise IdempotencyConflictError(
                    "dedupe_key has already been used for different event content"
                )
            return NormalizedEvent(existing, True)

        record = self.repo.add(Event(
            owner_id=value.owner_id,
            event_type=event_type,
            event_version=1,
            occurred_at=value.timestamp,
            received_at=utc_now(),
            source=value.source,
            actor_type=value.actor_type,
            actor_id=value.actor_id,
            subject_type=value.entity_type,
            subject_id=value.entity_id,
            correlation_id=value.correlation_id or new_id(),
            causation_id=value.causation_id,
            idempotency_key=value.dedupe_key,
            sensitivity=Sensitivity(value.sensitivity),
            payload=dict(value.payload),
            metadata_json={
                "request_content_hash": digest,
                "deterministic_ingestion": True,
                "confidence": value.confidence,
                "dedupe_key": value.dedupe_key,
            },
        ))
        return NormalizedEvent(record, False)

    def append_derived(
        self,
        *,
        owner_id: str,
        event_type: str,
        dedupe_key: str,
        payload: dict[str, Any],
        occurred_at: datetime,
        causation_id: str,
        correlation_id: str,
        subject_type: str | None = None,
        subject_id: str | None = None,
        sensitivity: str = "personal",
        source: str = "proactive_engine",
    ) -> NormalizedEvent:
        acquire_owner_lock(self.session, owner_id)
        digest = canonical_hash({
            "event_type": event_type,
            "payload": payload,
            "causation_id": causation_id,
            "subject_type": subject_type,
            "subject_id": subject_id,
        })
        existing = self.repo.get_event_by_idempotency(owner_id, dedupe_key)
        if existing is not None:
            if self.repo.existing_event_payload_hash(existing) != digest:
                raise IdempotencyConflictError(
                    "derived event dedupe_key has already been used for different content"
                )
            return NormalizedEvent(existing, True)
        record = self.repo.add(Event(
            owner_id=owner_id,
            event_type=event_type,
            event_version=1,
            occurred_at=occurred_at,
            received_at=utc_now(),
            source=source,
            actor_type="system",
            actor_id="proactive-engine",
            subject_type=subject_type,
            subject_id=subject_id,
            correlation_id=correlation_id,
            causation_id=causation_id,
            idempotency_key=dedupe_key,
            sensitivity=Sensitivity(sensitivity),
            payload=dict(payload),
            metadata_json={
                "request_content_hash": digest,
                "deterministic_ingestion": True,
                "content_minimal_trace": True,
            },
        ))
        return NormalizedEvent(record, False)

    def count_events(
        self,
        *,
        owner_id: str,
        event_type: str,
        start_at: datetime,
        end_at: datetime,
    ) -> int:
        return int(self.session.scalar(
            select(func.count()).select_from(EventRecord).where(
                EventRecord.owner_id == owner_id,
                EventRecord.event_type == event_type,
                EventRecord.occurred_at >= start_at,
                EventRecord.occurred_at < end_at,
            )
        ) or 0)

    def list_events(
        self,
        *,
        owner_id: str,
        event_types: tuple[str, ...] = (),
        limit: int = 100,
    ) -> list[EventRecord]:
        query = select(EventRecord).where(EventRecord.owner_id == owner_id)
        if event_types:
            query = query.where(EventRecord.event_type.in_(event_types))
        return list(self.session.scalars(
            query.order_by(EventRecord.received_at.desc(), EventRecord.id.desc()).limit(
                max(1, min(int(limit), 500))
            )
        ))


__all__ = ["NormalizedEvent", "ProactiveEventStore", "canonical_hash"]
