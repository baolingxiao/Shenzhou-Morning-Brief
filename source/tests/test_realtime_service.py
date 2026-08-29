from __future__ import annotations

from types import SimpleNamespace

from neuralpal.config.settings import get_settings
from server import realtime_service


def test_realtime_session_uses_one_audio_model_and_exposes_renewal(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_REALTIME_MODEL", "gpt-realtime-2.1")
    monkeypatch.setenv("OPENAI_REALTIME_VOICE", "alloy")
    monkeypatch.setenv("OPENAI_REALTIME_RENEW_AFTER_SECONDS", "3300")
    get_settings.cache_clear()
    captured: dict[str, object] = {}

    class FakeClientSecrets:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(value="ephemeral", expires_at=1_788_000_000)

    fake_client = SimpleNamespace(
        realtime=SimpleNamespace(client_secrets=FakeClientSecrets())
    )
    monkeypatch.setattr(realtime_service, "OpenAI", lambda **_: fake_client)

    result = realtime_service.create_realtime_session(
        character_id="default",
        session_id="session-1",
        mode="podcast_narration",
    )
    session = captured["session"]
    assert isinstance(session, dict)
    assert session["model"] == "gpt-realtime-2.1"
    assert session["output_modalities"] == ["audio"]
    assert session["audio"]["input"]["turn_detection"]["type"] == "server_vad"
    assert "晨间新闻播客模式" in session["instructions"]
    assert session["tool_choice"] == "auto"
    assert [tool["name"] for tool in session["tools"]] == ["save_morning_news_feedback"]
    schema = session["tools"][0]["parameters"]
    assert schema["additionalProperties"] is False
    assert "travel" in schema["properties"]["requested_topics"]["items"]["enum"]
    assert "sports" in schema["properties"]["requested_topics"]["items"]["enum"]
    assert "startups" in schema["properties"]["requested_topics"]["items"]["enum"]
    assert result.renew_after_seconds == 3300

    monkeypatch.undo()
    get_settings.cache_clear()
