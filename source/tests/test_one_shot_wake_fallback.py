from __future__ import annotations

from datetime import datetime
import json

from scripts.macos.one_shot_wake_fallback import (
    ensure_audible_volume,
    matching_receipt,
    write_outcome,
)


def test_matching_receipt_requires_same_wake_and_realtime_started(tmp_path) -> None:
    expected = datetime.fromisoformat("2026-08-30T06:50:00-04:00")
    receipt = tmp_path / "wake.json"
    receipt.write_text(json.dumps({
        "result": "STARTED",
        "target_at": "2026-08-30T10:50:00+00:00",
        "playback_mode": "openai_realtime",
    }))
    assert matching_receipt(receipt, expected) is True

    receipt.write_text(json.dumps({
        "result": "FAILED",
        "target_at": "2026-08-30T10:50:00+00:00",
        "playback_mode": "openai_realtime",
    }))
    assert matching_receipt(receipt, expected) is False


def test_volume_guard_clamps_level_and_unmutes(monkeypatch) -> None:
    calls: list[tuple[list[str], dict]] = []

    class Result:
        returncode = 0

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return Result()

    monkeypatch.setattr("scripts.macos.one_shot_wake_fallback.subprocess.run", fake_run)

    assert ensure_audible_volume(180) is True
    assert calls == [(
        [
            "/usr/bin/osascript",
            "-e",
            "set volume output volume 100 without output muted",
        ],
        {"check": False, "capture_output": True, "text": True},
    )]


def test_fallback_outcome_is_persisted_atomically(tmp_path) -> None:
    destination = tmp_path / "run" / "fallback.json"
    write_outcome(destination, {
        "result": "ARMED",
        "wake_at": "2026-08-30T06:50:00-04:00",
    })
    assert json.loads(destination.read_text()) == {
        "result": "ARMED",
        "wake_at": "2026-08-30T06:50:00-04:00",
    }
    assert not destination.with_suffix(".json.tmp").exists()
