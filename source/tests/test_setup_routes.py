from __future__ import annotations

from fastapi.testclient import TestClient

from server.main import app


def test_setup_api_matches_env_example_and_masks_secrets(tmp_path, monkeypatch) -> None:
    example = tmp_path / ".env.example"
    example.write_text((
        "DOUBAO_API_KEY=\n"
        "OPENAI_API_KEY=\n"
        "X_OAUTH2_CLIENT_ID=\n"
        "X_OAUTH2_CLIENT_SECRET=\n"
    ), encoding="utf-8")
    monkeypatch.setattr("server.env_store.repo_root", lambda: tmp_path)
    monkeypatch.setattr("server.env_store.reload_settings", lambda: None)

    client = TestClient(app)
    empty = client.get("/api/v1/setup")
    assert empty.status_code == 200
    payload = empty.json()
    keys = {field["key"] for field in payload["fields"]}
    assert "DOUBAO_API_KEY" in keys
    assert "OPENAI_API_KEY" in keys
    assert "X_OAUTH2_CLIENT_ID" in keys
    assert payload["x_guide"]["optional"] is True
    assert payload["ready"]["x"] is False
    assert any("Developer Portal" in step for step in payload["x_guide"]["steps"])

    saved = client.put("/api/v1/setup", json={
        "values": {
            "DOUBAO_API_KEY": "doubao-secret-1234",
            "OPENAI_API_KEY": "sk-test-abcdef",
            "X_OAUTH2_CLIENT_ID": "client-id",
            "X_OAUTH2_CLIENT_SECRET": "client-secret",
        }
    })
    assert saved.status_code == 200
    body = saved.json()
    values = {field["key"]: field for field in body["fields"]}
    assert values["DOUBAO_API_KEY"]["configured"] is True
    assert "doubao-secret-1234" not in saved.text
    assert values["DOUBAO_API_KEY"]["value"].endswith("1234")
    assert body["ready"]["doubao"] is True
    assert body["ready"]["openai"] is True
    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "DOUBAO_API_KEY=doubao-secret-1234" in env_text
    assert "X_OAUTH2_CLIENT_ID=client-id" in env_text
