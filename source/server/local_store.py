"""JSON persistence for the website-only Morning Brief."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from neuralpal.config import repo_root
from neuralpal.proactive.domain import InterestProfile, WakeConfiguration


_LOCK = RLock()


def _store_path() -> Path:
    path = repo_root() / "data" / "web" / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _empty_state() -> dict[str, Any]:
    return {
        "wake_config": WakeConfiguration().model_dump(mode="json"),
        "interest_profile": InterestProfile().model_dump(mode="json"),
        "briefs": {},
        "notifications": [],
        "human_state": {},
    }


def load_state() -> dict[str, Any]:
    path = _store_path()
    if not path.is_file():
        return _empty_state()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_state()
    if not isinstance(payload, dict):
        return _empty_state()
    state = _empty_state()
    state.update({key: payload.get(key, state[key]) for key in state})
    if not isinstance(state["briefs"], dict):
        state["briefs"] = {}
    if not isinstance(state["notifications"], list):
        state["notifications"] = []
    return state


def save_state(state: dict[str, Any]) -> None:
    path = _store_path()
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def mutate_state(mutator) -> dict[str, Any]:
    with _LOCK:
        state = load_state()
        mutator(state)
        save_state(state)
        return state


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"
