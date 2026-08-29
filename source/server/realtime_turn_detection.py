"""Shared noise-aware turn detection policy for browser Realtime sessions."""

from __future__ import annotations

from typing import Any

from neuralpal.config import get_settings


def build_realtime_turn_detection() -> dict[str, Any]:
    settings = get_settings()
    return {
        "type": "server_vad",
        # A moderately high threshold avoids waking on fans and room noise.
        "threshold": float(settings.openai_realtime_vad_threshold),
        "prefix_padding_ms": int(settings.openai_realtime_vad_prefix_padding_ms),
        "silence_duration_ms": int(settings.openai_realtime_vad_silence_duration_ms),
        "interrupt_response": True,
        "create_response": True,
    }


__all__ = ["build_realtime_turn_detection"]
