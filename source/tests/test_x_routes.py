from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

import server.x_routes as x_routes
from server.auth_session import AuthSession, require_auth_session


class _FakeXOAuth:
    disconnected = False

    def status(self, *, owner_id: str, probe: bool = False):
        assert owner_id == "戴金鑫"
        return {
            "configured": True,
            "connected": True,
            "health": "CONNECTED",
            "requires_authorization": False,
            "requires_credits": False,
            "username": "qianggood",
            "redirect_uri": "http://127.0.0.1:8766/api/x/oauth/callback",
            "probe": probe,
        }

    def authorization_url(self, *, owner_id: str) -> str:
        assert owner_id == "戴金鑫"
        return "https://x.com/i/oauth2/authorize?state=safe"

    def exchange_code(self, *, code: str, state: str):
        assert code == "code"
        assert state == "state"
        return {"health": "CONNECTED", "username": "qianggood"}

    def disconnect(self, *, owner_id: str) -> None:
        assert owner_id == "戴金鑫"
        self.disconnected = True


def _client(monkeypatch) -> tuple[TestClient, _FakeXOAuth]:
    service = _FakeXOAuth()
    monkeypatch.setattr(x_routes, "get_x_oauth_service", lambda: service)
    app = FastAPI()
    app.include_router(x_routes.router)
    app.dependency_overrides[require_auth_session] = lambda: AuthSession(username="戴金鑫", role="user")
    return TestClient(app), service


def test_x_status_and_start_never_return_credentials(monkeypatch) -> None:
    client, _service = _client(monkeypatch)

    status = client.get("/api/x/status?probe=true")
    start = client.post("/api/x/oauth/start")

    assert status.status_code == 200
    assert status.json()["connected"] is True
    assert "access_token" not in status.text
    assert "client_secret" not in status.text
    assert start.status_code == 200
    assert start.json()["authorization_url"].startswith("https://x.com/")


def test_x_callback_reports_verified_result_and_disconnect_is_owner_bound(monkeypatch) -> None:
    client, service = _client(monkeypatch)

    callback = client.get("/api/x/oauth/callback?code=code&state=state")
    disconnected = client.post("/api/x/disconnect")

    assert callback.status_code == 200
    assert "已连接" in callback.text
    assert disconnected.status_code == 200
    assert disconnected.json()["health"] == "DISCONNECTED"
    assert service.disconnected is True
