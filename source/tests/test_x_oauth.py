from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from neuralpal.proactive.x_oauth import XOAuthError, XOAuthService, X_READ_SCOPES


def _settings(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        x_oauth2_client_id="client-id",
        x_oauth2_client_secret="client-secret",
        x_oauth2_redirect_uri="http://127.0.0.1:8766/api/x/oauth/callback",
        x_oauth2_token_path=tmp_path / "x-token.json",
    )


def test_authorization_url_uses_pkce_read_only_scopes_and_owner_bound_state(tmp_path: Path) -> None:
    service = XOAuthService(_settings(tmp_path))

    url = service.authorization_url(owner_id="戴金鑫")
    query = parse_qs(urlparse(url).query)

    assert query["response_type"] == ["code"]
    assert query["client_id"] == ["client-id"]
    assert query["redirect_uri"] == ["http://127.0.0.1:8766/api/x/oauth/callback"]
    assert query["code_challenge_method"] == ["S256"]
    assert set(query["scope"][0].split()) == set(X_READ_SCOPES)
    assert "tweet.write" not in query["scope"][0]
    assert query["state"][0] in service._pending_states


def test_exchange_saves_verified_token_without_exposing_secrets_in_status(tmp_path: Path, monkeypatch) -> None:
    service = XOAuthService(_settings(tmp_path))
    url = service.authorization_url(owner_id="戴金鑫")
    state = parse_qs(urlparse(url).query)["state"][0]
    monkeypatch.setattr(service, "_token_request", lambda *_args, **_kwargs: {
        "access_token": "access-value",
        "refresh_token": "refresh-value",
        "expires_in": 7200,
        "scope": " ".join(X_READ_SCOPES),
    })
    monkeypatch.setattr(service, "_fetch_me", lambda _token: {
        "id": "x-user-1",
        "username": "qianggood",
        "name": "Dai Jinxin",
    })

    status = service.exchange_code(code="authorization-code", state=state)

    assert status["connected"] is True
    assert status["health"] == "CONNECTED"
    assert status["username"] == "qianggood"
    assert "access_token" not in status
    assert "refresh_token" not in status
    assert service.token_path.stat().st_mode & 0o777 == 0o600
    connection = service.get_connection(owner_id="戴金鑫")
    assert connection == {
        "access_token": "access-value",
        "user_id": "x-user-1",
        "username": "qianggood",
    }


def test_invalid_state_does_not_create_connection(tmp_path: Path) -> None:
    service = XOAuthService(_settings(tmp_path))

    with pytest.raises(XOAuthError, match="state 无效"):
        service.exchange_code(code="code", state="unknown")

    assert service.status()["connected"] is False


def test_expired_access_token_refreshes_and_preserves_account_binding(tmp_path: Path, monkeypatch) -> None:
    service = XOAuthService(_settings(tmp_path))
    service._save_token({
        "owner_id": "戴金鑫",
        "access_token": "expired",
        "refresh_token": "refresh-value",
        "expires_at": (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat(),
        "x_user_id": "x-user-1",
        "x_username": "qianggood",
    })
    monkeypatch.setattr(service, "_token_request", lambda *_args, **_kwargs: {
        "access_token": "fresh-access",
        "expires_in": 7200,
    })

    assert service.get_access_token(owner_id="戴金鑫") == "fresh-access"
    assert service.get_connection(owner_id="戴金鑫")["user_id"] == "x-user-1"


def test_owner_mismatch_cannot_reuse_or_disconnect_another_users_token(tmp_path: Path) -> None:
    service = XOAuthService(_settings(tmp_path))
    service._save_token({
        "owner_id": "戴金鑫",
        "access_token": "access",
        "refresh_token": "refresh",
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
    })

    with pytest.raises(XOAuthError, match="尚未连接自己的"):
        service.get_access_token(owner_id="Jason")
    with pytest.raises(XOAuthError, match="不能断开其他用户"):
        service.disconnect(owner_id="Jason")
    assert service.token_path.exists()
