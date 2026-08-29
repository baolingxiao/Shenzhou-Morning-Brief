"""Authenticated local API for X read-only user authorization."""

from __future__ import annotations

import asyncio
import html
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse

from neuralpal.proactive.x_oauth import XOAuthError, get_x_oauth_service
from server.auth_session import AuthSession, require_auth_session


router = APIRouter(prefix="/api/x", tags=["x-morning-brief"])
logger = logging.getLogger(__name__)


@router.get("/status")
async def api_x_status(
    probe: bool = Query(default=False),
    session: AuthSession = Depends(require_auth_session),
) -> dict[str, object]:
    return await asyncio.to_thread(
        get_x_oauth_service().status,
        owner_id=session.username,
        probe=probe,
    )


@router.post("/oauth/start")
async def api_x_oauth_start(
    session: AuthSession = Depends(require_auth_session),
) -> dict[str, object]:
    try:
        url = get_x_oauth_service().authorization_url(owner_id=session.username)
    except XOAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "authorization_url": url}


@router.get("/oauth/callback", response_class=HTMLResponse)
async def api_x_oauth_callback(
    code: str = "",
    state: str = "",
    error: str = "",
    error_description: str = "",
) -> HTMLResponse:
    if error:
        return _oauth_page(False, f"X 拒绝授权：{error_description or error}")
    if not code or not state:
        return _oauth_page(False, "授权回调缺少 code 或 state")
    try:
        status = await asyncio.to_thread(
            get_x_oauth_service().exchange_code,
            code=code,
            state=state,
        )
    except Exception as exc:
        logger.exception("X OAuth callback failed")
        return _oauth_page(False, f"连接失败：{type(exc).__name__}: {exc}")
    if status.get("health") == "CONNECTED":
        username = str(status.get("username") or "")
        suffix = f" @{username}" if username else ""
        return _oauth_page(True, f"X{suffix} 已连接，沉昼可以读取关注时间线。")
    return _oauth_page(
        False,
        f"X 授权已保存，但连接验证未通过：{status.get('error') or status.get('health')}",
    )


@router.post("/disconnect")
async def api_x_disconnect(
    session: AuthSession = Depends(require_auth_session),
) -> dict[str, object]:
    try:
        await asyncio.to_thread(
            get_x_oauth_service().disconnect,
            owner_id=session.username,
        )
    except XOAuthError as exc:
        raise HTTPException(status_code=exc.http_status or 400, detail=str(exc)) from exc
    return {"ok": True, "connected": False, "health": "DISCONNECTED"}


def _oauth_page(ok: bool, message: str) -> HTMLResponse:
    title = "连接成功" if ok else "连接未完成"
    color = "#34c759" if ok else "#ff9f0a"
    safe_message = html.escape(message)
    event = json.dumps({"type": "shenzhou-x-oauth", "ok": ok}, ensure_ascii=False)
    return HTMLResponse(
        f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>沈昼 · X {title}</title>
<style>body{{margin:0;background:#090b10;color:#f5f5f7;font-family:-apple-system,BlinkMacSystemFont,sans-serif;display:grid;place-items:center;min-height:100vh}}main{{max-width:520px;padding:32px;border:1px solid #272b35;border-radius:24px;background:#11141b}}i{{display:block;width:12px;height:12px;border-radius:50%;background:{color};box-shadow:0 0 24px {color};margin-bottom:18px}}h1{{font-size:24px;margin:0 0 10px}}p{{color:#aeb4c2;line-height:1.6}}</style></head>
<body><main><i></i><h1>{title}</h1><p>{safe_message}</p></main>
<script>window.opener?.postMessage({event}, "*");setTimeout(()=>window.close(),2400)</script></body></html>"""
    )


__all__ = ["router"]
