# -*- coding: utf-8 -*-
"""
OpenAI Realtime WebRTC — 后端 ephemeral token 签发。

官方流程（https://developers.openai.com/api/docs/guides/realtime-webrtc）：
  1. 本服务 POST /v1/realtime/client_secrets（Bearer 真实 OPENAI_API_KEY）
  2. 返回 response.value 给前端作为 ephemeral key
  3. 浏览器直连 POST /v1/realtime/calls（Bearer ephemeral + SDP）
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from openai import OpenAI

from neuralpal.config import get_settings
from neuralpal.proactive.news_topics import NEWS_TOPIC_VALUES
from server.realtime_prompt import build_realtime_instructions
from server.realtime_turn_detection import build_realtime_turn_detection

logger = logging.getLogger(__name__)

OPENAI_CLIENT_SECRETS_PATH = "/realtime/client_secrets"


def morning_news_feedback_tool() -> dict:
    topics = list(NEWS_TOPIC_VALUES)
    return {
        "type": "function",
        "name": "save_morning_news_feedback",
        "description": (
            "仅在晨报全文播完、系统已经发起每日兴趣回访后，用户明确回答了今天喜欢什么、"
            "明天想多听什么或以后想少听什么时调用。不要在播报中途或普通新闻追问时调用。"
            "调用后必须等待工具结果，只有 SUCCESS 才能告诉用户偏好已经保存。"
        ),
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "liked_topics": {
                    "type": "array",
                    "items": {"type": "string", "enum": topics},
                    "description": "用户明确说今天满意或喜欢的新闻领域。",
                },
                "requested_topics": {
                    "type": "array",
                    "items": {"type": "string", "enum": topics},
                    "description": "用户明确要求明天或未来多听的领域，优先级最高。",
                },
                "less_topics": {
                    "type": "array",
                    "items": {"type": "string", "enum": topics},
                    "description": "用户明确要求以后少听或不听的领域。",
                },
                "overall_satisfaction": {
                    "type": "string",
                    "enum": ["positive", "neutral", "negative", "unspecified"],
                },
                "comment": {
                    "type": "string",
                    "maxLength": 500,
                    "description": "对用户原意的简短中文概括，不添加用户没说过的偏好。",
                },
            },
            "required": [
                "liked_topics",
                "requested_topics",
                "less_topics",
                "overall_satisfaction",
                "comment",
            ],
        },
    }


@dataclass(frozen=True)
class RealtimeSessionResult:
    client_secret: str
    model: str
    voice: str
    expires_at: str
    session_id: str
    renew_after_seconds: int


def _safety_identifier(session_id: str) -> str:
    """OpenAI-Safety-Identifier：稳定、脱敏的用户标识。"""
    raw = (session_id or "default").strip()[:120] or "default"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _expires_at_iso(expires_at: int) -> str:
    return datetime.fromtimestamp(int(expires_at), tz=timezone.utc).isoformat()


def create_realtime_session(
    *,
    character_id: str | None,
    session_id: str,
    mode: str = "voice_chat",
    user_profile: dict[str, str] | None = None,
) -> RealtimeSessionResult:
    """
    向 OpenAI 申请 Realtime client secret（ephemeral token）。

    绝不记录或返回真实 OPENAI_API_KEY。
    """
    settings = get_settings()
    api_key = (settings.openai_api_key or "").strip()
    if not api_key:
        raise ValueError("未配置 OPENAI_API_KEY，无法创建 Realtime 会话")

    model = (settings.openai_realtime_model or "gpt-realtime-2.1").strip()
    voice = (settings.openai_realtime_voice or "alloy").strip()
    speed = float(settings.openai_realtime_speed or 1.0)
    speed = max(0.25, min(1.5, speed))
    sid = (session_id or "default").strip()[:120] or "default"

    logger.info("[RealtimeSession] request received mode=%s", mode)
    logger.info("[RealtimeSession] character_id=%s", character_id or "")
    logger.info("[RealtimeSession] session_id=%s", sid)
    logger.info("[RealtimeSession] model=%s voice=%s speed=%s", model, voice, speed)

    instructions = build_realtime_instructions(
        character_id,
        sid,
        user_profile=user_profile,
        mode=mode,
    )
    est_tokens = len(instructions) // 2  # 粗估，仅日志
    logger.info("[RealtimeSession] instructions_chars=%s est_tokens~%s", len(instructions), est_tokens)

    session_body: dict = {
        "type": "realtime",
        "model": model,
        "output_modalities": ["audio"],
        "instructions": instructions,
        "audio": {
            "input": {
                "turn_detection": build_realtime_turn_detection(),
            },
            "output": {"voice": voice, "speed": speed},
        },
    }
    if mode == "podcast_narration":
        session_body["tools"] = [morning_news_feedback_tool()]
        session_body["tool_choice"] = "auto"

    client = OpenAI(api_key=api_key)
    try:
        resp = client.realtime.client_secrets.create(
            session=session_body,
            extra_headers={"OpenAI-Safety-Identifier": _safety_identifier(sid)},
        )
    except Exception as exc:
        logger.error("[RealtimeSession] error %s", type(exc).__name__)
        raise RuntimeError(f"OpenAI Realtime client_secrets 失败：{exc}") from exc

    secret = (resp.value or "").strip()
    if not secret:
        logger.error("[RealtimeSession] error empty client secret")
        raise RuntimeError("OpenAI 未返回有效的 ephemeral client secret")

    expires_iso = _expires_at_iso(resp.expires_at)
    logger.info("[RealtimeSession] token created expires_at=%s", expires_iso)

    return RealtimeSessionResult(
        client_secret=secret,
        model=model,
        voice=voice,
        expires_at=expires_iso,
        session_id=sid,
        renew_after_seconds=int(settings.openai_realtime_renew_after_seconds),
    )
