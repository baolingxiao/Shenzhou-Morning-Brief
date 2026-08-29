"""Authenticated product API coverage for Morning Brief and wake controls."""

from __future__ import annotations

import pytest

pytest.importorskip("infrastructure.postgres.models")

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient

from infrastructure.postgres.models import DailyBriefRecord
from infrastructure.postgres.session import get_db_session
from neuralpal.topic_radar.morning_news_rules import get_morning_news_editorial_rules
from neuralpal.schedule import platform
from server.auth_session import AuthSession, require_auth_session
from server.proactive_routes import router


def _client(db) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_auth_session] = lambda: AuthSession(username="alice", role="user")

    def override_db():
        yield db

    app.dependency_overrides[get_db_session] = override_db
    return TestClient(app)


def test_wake_configuration_and_capability_labels_are_truthful(db) -> None:
    with _client(db) as client:
        capabilities = client.get("/api/v1/proactive/capabilities")
        assert capabilities.status_code == 200
        assert capabilities.json() == {
            "app_notification": True,
            "push_notification": False,
            "voice_playback": True,
            "system_alarm": False,
        }
        response = client.put("/api/v1/proactive/wake-config", json={
            "wake_enabled": True,
            "wake_time": "06:50",
            "timezone": "America/New_York",
            "weekdays": [0, 1, 2, 3, 4, 5, 6],
            "brief_enabled": True,
            "news_enabled": False,
            "knowledge_enabled": False,
            "weather_enabled": True,
            "weather_city": "Charlotte",
        })
        assert response.status_code == 200
        body = response.json()
        assert body["config"]["wake_enabled"] is True
        assert body["execution_receipts"][0]["result"] == "SUCCESS"
        assert client.get("/api/v1/proactive/wake-config").json()["config"]["wake_time"] == "06:50:00"

        round_trip = client.put("/api/v1/proactive/wake-config", json=body["config"])
        assert round_trip.status_code == 200
        assert round_trip.json()["config"]["wake_time"] == "06:50:00"


def test_current_weather_is_truthful_and_failure_does_not_invent_data(db, monkeypatch) -> None:
    monkeypatch.setattr(
        "server.proactive_routes.fetch_current_weather",
        lambda **_kwargs: {
            "available": True,
            "provider": "Open-Meteo",
            "city": "Charlotte",
            "temperature_f": 68,
            "spoken_summary": "早上好。Charlotte 现在 68 华氏度，局部多云。",
            "source_url": "https://api.open-meteo.com/v1/forecast",
        },
    )
    with _client(db) as client:
        response = client.get("/api/v1/proactive/weather/current")
        assert response.status_code == 200
        assert response.json()["provider"] == "Open-Meteo"
        assert response.json()["temperature_f"] == 68

    def unavailable(**_kwargs):
        from neuralpal.proactive.weather import WeatherUnavailable
        raise WeatherUnavailable("offline")

    monkeypatch.setattr("server.proactive_routes.fetch_current_weather", unavailable)
    with _client(db) as client:
        response = client.get("/api/v1/proactive/weather/current")
        assert response.status_code == 200
        assert response.json()["available"] is False
        assert response.json()["error"] == "WEATHER_UNAVAILABLE"
        assert "不猜测" in response.json()["spoken_summary"]


def test_wake_playback_receipt_is_written_only_after_authenticated_report(db, monkeypatch, tmp_path) -> None:
    destination = tmp_path / "automatic-wake-latest.json"
    monkeypatch.setattr("server.proactive_routes.WAKE_RECEIPT_PATH", destination)
    script = "\n\n".join((
        "今天的主线，是从可靠来源里分清真正影响生活的变化。",
        "据权威来源，今天的事实材料已经完成中文整理。" + "这段内容只复述来源已经提供的事实。" * 23,
        "所以呢，先核实事实再采取行动，是今天共同的提醒。",
    ))
    assert 450 <= len("".join(script.split())) <= 600
    brief = DailyBriefRecord(
        id="brief-receipt",
        owner_id="alice",
        brief_date=date(2026, 8, 30),
        news_items=[
            {"url": "https://example.test/one"},
            {"url": "https://example.test/two"},
            {"url": "https://example.test/three"},
        ],
        source_snapshot={
            "podcast": {
                "title": "中文晨报",
                "script": script,
                "language": "zh-CN",
                "duration_seconds": 90,
                "generated_at": "2026-08-30T06:45:00-04:00",
                "provider": "doubao_pro",
                "playback_mode": "openai_realtime",
                "rules_version": get_morning_news_editorial_rules().version,
                "source_urls": [
                    "https://example.test/one",
                    "https://example.test/two",
                    "https://example.test/three",
                ],
                "topics": ["technology", "business", "world"],
            },
        },
    )
    db.add(brief)
    db.flush()
    with _client(db) as client:
        response = client.post("/api/v1/proactive/wake-playback-receipt", json={
            "brief_id": brief.id,
            "target_at": "2026-08-30T06:50:00-04:00",
            "weather_available": True,
            "playback_mode": "openai_realtime",
        })
    assert response.status_code == 200
    receipt = response.json()["receipt"]
    assert receipt["result"] == "STARTED"
    assert receipt["weather_city"] == "Charlotte"
    assert receipt["content_status"] == "VERIFIED_CHINESE_NEWS"
    assert receipt["podcast_provider"] == "doubao_pro"
    assert receipt["news_source_count"] == 3
    assert receipt["script_has_latin"] is False
    assert destination.exists()
    assert '"playback_mode": "openai_realtime"' in destination.read_text()


def test_manual_brief_and_state_checkin_are_persisted_and_return_a_draft(db, monkeypatch) -> None:
    monkeypatch.setattr(platform, "_load_external_events", lambda *_args, **_kwargs: ([], {"connected": False, "stale": True}))
    zone = ZoneInfo("America/New_York")
    morning = datetime.combine(datetime.now(zone).date(), time(9), tzinfo=zone)
    monkeypatch.setattr("server.proactive_routes._now", lambda: morning)
    platform.create_task(db, owner_id="alice", values={
        "title": "Submit lab",
        "priority": 1,
        "estimated_minutes": 45,
    })
    with _client(db) as client:
        client.put("/api/v1/proactive/wake-config", json={
            "wake_enabled": False,
            "wake_time": "06:50",
            "timezone": "America/New_York",
            "weekdays": [0, 1, 2, 3, 4, 5, 6],
            "brief_enabled": True,
            "news_enabled": False,
            "knowledge_enabled": False,
        })
        generated = client.post("/api/v1/proactive/morning-brief/generate", json={})
        assert generated.status_code == 200
        brief = generated.json()["brief"]
        assert brief["first_action"]
        assert 1 <= len(brief["core_tasks"]) <= 4
        assert brief["news_items"] == []

        opened = client.post(f"/api/v1/proactive/morning-brief/{brief['id']}/open")
        assert opened.status_code == 200
        assert opened.json()["opened_at"]

        checked = client.post(
            f"/api/v1/proactive/morning-brief/{brief['id']}/checkin",
            json={"value": "LOW"},
        )
        assert checked.status_code == 200
        result = checked.json()
        assert result["human_state"]["energy"] == "LOW"
        assert result["plan"]["status"] in {"draft", "infeasible"}
        assert result["execution_receipts"][0]["result"] == "SUCCESS"
