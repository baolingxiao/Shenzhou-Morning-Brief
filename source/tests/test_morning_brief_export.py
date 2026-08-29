from __future__ import annotations

from pathlib import Path


def test_repository_is_website_only() -> None:
    root = Path(__file__).resolve().parents[2]
    assert not (root / "source/firmware").exists()
    assert not (root / "source/server/box3_morning_brief.py").exists()
    assert not (root / "source/server/box3_realtime_bridge.py").exists()
    env = (root / ".env.example").read_text(encoding="utf-8")
    assert "DOUBAO_API_KEY=" in env
    assert "OPENAI_API_KEY=" in env
    assert "X_OAUTH2_CLIENT_SECRET=" in env
    assert "SHENZHOU_BOX3" not in env
    assert "BOX-3" not in env
    assert "Optional" in env
    assert (root / "source/src/components/life/SetupPanel.tsx").is_file()
    assert (root / "source/src/App.tsx").is_file()
    assert (root / "source/server/main.py").is_file()
