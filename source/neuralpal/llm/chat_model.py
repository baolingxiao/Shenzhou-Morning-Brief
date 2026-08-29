"""Minimal Doubao ChatOpenAI factory used by Morning Brief editorial generation."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from neuralpal.config import get_settings


def make_chat_model(
    model: str,
    *,
    temperature: float,
    max_tokens: int | None = None,
    extra_body: dict[str, Any] | None = None,
) -> BaseChatModel:
    settings = get_settings()
    if not (settings.doubao_api_key or "").strip():
        raise RuntimeError("未配置 DOUBAO_API_KEY，无法初始化豆包 ChatOpenAI。")
    token_limit = max_tokens if max_tokens is not None else settings.doubao_max_tokens
    return ChatOpenAI(
        model=model,
        temperature=temperature,
        max_tokens=token_limit,
        api_key=settings.doubao_api_key,
        base_url=settings.doubao_base_url,
        streaming=False,
        timeout=settings.llm_request_timeout_seconds,
        max_retries=1,
        extra_body=extra_body,
    )
