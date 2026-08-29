"""Local-only session for the website-only Morning Brief app."""

from __future__ import annotations

from dataclasses import dataclass

from neuralpal.config import get_settings


@dataclass(frozen=True)
class AuthSession:
    username: str
    role: str = "user"


def require_auth_session() -> AuthSession:
    settings = get_settings()
    username = str(getattr(settings, "shenzhou_default_session_id", "") or "").replace("user-", "", 1).strip()
    if not username:
        username = "local-user"
    return AuthSession(username=username, role="user")
