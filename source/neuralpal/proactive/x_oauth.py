"""X OAuth 2.0 user authorization and protected local token storage."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import ssl
import threading
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import certifi

from neuralpal.config import get_settings


AUTHORIZATION_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"
ME_URL = "https://api.x.com/2/users/me?user.fields=id,name,username"
X_READ_SCOPES = ("tweet.read", "users.read", "follows.read", "offline.access")


class XOAuthError(RuntimeError):
    def __init__(self, message: str, *, http_status: int | None = None, code: str = "") -> None:
        super().__init__(message)
        self.http_status = http_status
        self.code = code


class XOAuthService:
    """Own the X authorization state; callers never receive refresh tokens."""

    def __init__(self, settings: Any | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.RLock()
        self._pending_states: dict[str, tuple[datetime, str, str]] = {}

    @property
    def token_path(self) -> Path:
        return Path(self.settings.x_oauth2_token_path)

    def credentials_status(self) -> dict[str, object]:
        client_id, client_secret = self._credentials()
        return {
            "configured": bool(client_id and client_secret),
            "redirect_uri": str(self.settings.x_oauth2_redirect_uri),
            "scopes": list(X_READ_SCOPES),
        }

    def authorization_url(self, *, owner_id: str) -> str:
        client_id, client_secret = self._credentials()
        if not client_id or not client_secret:
            raise XOAuthError("请先配置 X OAuth 2.0 Client ID 与 Client Secret")
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).decode("ascii").rstrip("=")
        now = datetime.now(timezone.utc)
        with self._lock:
            cutoff = now - timedelta(minutes=15)
            self._pending_states = {
                key: value for key, value in self._pending_states.items() if value[0] >= cutoff
            }
            self._pending_states[state] = (now, verifier, owner_id.strip())
        query = urlencode({
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": str(self.settings.x_oauth2_redirect_uri),
            "scope": " ".join(X_READ_SCOPES),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        })
        return f"{AUTHORIZATION_URL}?{query}"

    def exchange_code(self, *, code: str, state: str) -> dict[str, object]:
        with self._lock:
            pending = self._pending_states.pop(state, None)
        if pending is None or datetime.now(timezone.utc) - pending[0] > timedelta(minutes=15):
            raise XOAuthError("X OAuth state 无效或已过期，请重新连接")
        _, verifier, owner_id = pending
        client_id, client_secret = self._credentials()
        payload = self._token_request({
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": str(self.settings.x_oauth2_redirect_uri),
            "code_verifier": verifier,
            "client_id": client_id,
        }, client_id=client_id, client_secret=client_secret)
        payload["owner_id"] = owner_id
        payload["scopes"] = str(payload.get("scope") or " ".join(X_READ_SCOPES)).split()
        payload["last_error"] = ""
        self._decorate_expiry(payload)
        self._save_token(payload)
        try:
            profile = self._fetch_me(str(payload.get("access_token") or ""))
        except XOAuthError as exc:
            payload["last_error"] = str(exc)
            payload["last_error_status"] = exc.http_status
        else:
            payload["x_user_id"] = str(profile.get("id") or "")
            payload["x_username"] = str(profile.get("username") or "")
            payload["x_name"] = str(profile.get("name") or "")
            payload["last_verified_at"] = datetime.now(timezone.utc).isoformat()
        self._save_token(payload)
        return self.status(owner_id=owner_id, probe=False)

    def status(self, *, owner_id: str = "", probe: bool = False) -> dict[str, object]:
        credentials = self.credentials_status()
        token = self._load_token()
        token_owner = str(token.get("owner_id") or "")
        owner_matches = not owner_id or not token_owner or owner_id == token_owner
        token_present = owner_matches and bool(token.get("access_token") or token.get("refresh_token"))
        health = "DISCONNECTED"
        error = ""
        requires_credits = False
        if not credentials["configured"]:
            health = "UNCONFIGURED"
        elif token_present:
            health = "CONNECTED"
            if self._is_expired(token) and not token.get("refresh_token"):
                health = "AUTH_EXPIRED"
            elif token.get("last_error"):
                health = "DEGRADED"
                error = str(token.get("last_error") or "")
                requires_credits = int(token.get("last_error_status") or 0) == 402 or "credit" in error.casefold()
        if probe and token_present:
            try:
                access_token = self.get_access_token(owner_id=owner_id)
                profile = self._fetch_me(access_token)
            except XOAuthError as exc:
                error = str(exc)
                health = "AUTH_EXPIRED" if exc.http_status in {400, 401, 403} else "DEGRADED"
                requires_credits = exc.http_status == 402 or "credit" in error.casefold()
            else:
                token = self._load_token()
                token["x_user_id"] = str(profile.get("id") or "")
                token["x_username"] = str(profile.get("username") or "")
                token["x_name"] = str(profile.get("name") or "")
                token["last_verified_at"] = datetime.now(timezone.utc).isoformat()
                token["last_error"] = ""
                token.pop("last_error_status", None)
                self._save_token(token)
                health = "CONNECTED"
                error = ""
                requires_credits = False
                if not token.get("x_user_id"):
                    health = "DEGRADED"
                    error = "X 账户身份尚未验证"
        return {
            **credentials,
            "connected": token_present and health in {"CONNECTED", "DEGRADED"},
            "health": health,
            "requires_authorization": bool(credentials["configured"] and not token_present),
            "requires_credits": requires_credits,
            "username": str(token.get("x_username") or "") if owner_matches else "",
            "name": str(token.get("x_name") or "") if owner_matches else "",
            "expires_at": str(token.get("expires_at") or "") if owner_matches else "",
            "last_verified_at": str(token.get("last_verified_at") or "") if owner_matches else "",
            "error": error[:300],
        }

    def get_connection(self, *, owner_id: str = "") -> dict[str, str]:
        access_token = self.get_access_token(owner_id=owner_id)
        token = self._load_token()
        user_id = str(token.get("x_user_id") or "")
        username = str(token.get("x_username") or "")
        if not user_id:
            profile = self._fetch_me(access_token)
            user_id = str(profile.get("id") or "")
            username = str(profile.get("username") or "")
            token["x_user_id"] = user_id
            token["x_username"] = username
            token["x_name"] = str(profile.get("name") or "")
            token["last_verified_at"] = datetime.now(timezone.utc).isoformat()
            token["last_error"] = ""
            token.pop("last_error_status", None)
            self._save_token(token)
        if not user_id:
            raise XOAuthError("X API 没有返回已授权账户 ID")
        return {"access_token": access_token, "user_id": user_id, "username": username}

    def get_access_token(self, *, owner_id: str = "", force_refresh: bool = False) -> str:
        with self._lock:
            token = self._load_token()
            token_owner = str(token.get("owner_id") or "")
            if owner_id and token_owner and owner_id != token_owner:
                raise XOAuthError("当前用户尚未连接自己的 X 账户", http_status=403)
            access_token = str(token.get("access_token") or "").strip()
            if access_token and not force_refresh and not self._is_expired(token, early_seconds=90):
                return access_token
            refresh_token = str(token.get("refresh_token") or "").strip()
            if not refresh_token:
                raise XOAuthError("X 尚未授权或 refresh token 已失效", http_status=401)
            client_id, client_secret = self._credentials()
            refreshed = self._token_request({
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
                "client_id": client_id,
            }, client_id=client_id, client_secret=client_secret)
            refreshed["refresh_token"] = str(refreshed.get("refresh_token") or refresh_token)
            for key in (
                "owner_id", "x_user_id", "x_username", "x_name", "last_verified_at",
            ):
                if token.get(key) is not None:
                    refreshed[key] = token[key]
            refreshed["scopes"] = str(refreshed.get("scope") or " ".join(token.get("scopes") or X_READ_SCOPES)).split()
            refreshed["last_error"] = ""
            self._decorate_expiry(refreshed)
            self._save_token(refreshed)
            return str(refreshed.get("access_token") or "")

    def disconnect(self, *, owner_id: str = "") -> None:
        with self._lock:
            token = self._load_token()
            token_owner = str(token.get("owner_id") or "")
            if owner_id and token_owner and owner_id != token_owner:
                raise XOAuthError("不能断开其他用户的 X 账户", http_status=403)
            try:
                self.token_path.unlink(missing_ok=True)
            except OSError as exc:
                raise XOAuthError(f"无法删除本地 X OAuth token：{type(exc).__name__}") from exc

    def _credentials(self) -> tuple[str, str]:
        return (
            str(self.settings.x_oauth2_client_id or "").strip(),
            str(self.settings.x_oauth2_client_secret or "").strip(),
        )

    def _load_token(self) -> dict[str, Any]:
        if not self.token_path.is_file():
            return {}
        try:
            payload = json.loads(self.token_path.read_text(encoding="utf-8"))
            return payload if isinstance(payload, dict) else {}
        except Exception:
            return {}

    def _save_token(self, payload: dict[str, Any]) -> None:
        path = self.token_path
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(path)

    def _fetch_me(self, access_token: str) -> dict[str, Any]:
        payload = self._request_json(Request(
            ME_URL,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        ))
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            raise XOAuthError("X API 没有返回已授权账户信息")
        return data

    def _token_request(
        self,
        fields: dict[str, str],
        *,
        client_id: str,
        client_secret: str,
    ) -> dict[str, Any]:
        basic = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8")).decode("ascii")
        request = Request(
            TOKEN_URL,
            data=urlencode(fields).encode("utf-8"),
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        payload = self._request_json(request)
        if payload.get("error"):
            raise XOAuthError(
                f"X OAuth 授权失败：{payload.get('error_description') or payload.get('error')}",
                code=str(payload.get("error") or ""),
            )
        return payload

    @staticmethod
    def _request_json(request: Request) -> dict[str, Any]:
        try:
            context = ssl.create_default_context(cafile=certifi.where())
            with urlopen(request, timeout=20.0, context=context) as response:
                raw = response.read(1_000_000).decode("utf-8", errors="replace")
        except HTTPError as exc:
            detail = exc.read(200_000).decode("utf-8", errors="replace")
            try:
                payload = json.loads(detail)
            except json.JSONDecodeError:
                payload = {}
            message = str(
                payload.get("detail")
                or payload.get("error_description")
                or payload.get("error")
                or detail[:240]
                or f"HTTP {exc.code}"
            )
            raise XOAuthError(f"X API HTTP {exc.code}: {message[:240]}", http_status=exc.code) from exc
        except URLError as exc:
            raise XOAuthError(f"X API 网络不可达：{exc.reason}") from exc
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise XOAuthError("X API 返回了无效 JSON") from exc
        if not isinstance(payload, dict):
            raise XOAuthError("X API 返回格式无效")
        return payload

    @staticmethod
    def _decorate_expiry(payload: dict[str, Any]) -> None:
        try:
            expires_in = max(int(payload.get("expires_in") or 7200), 60)
        except Exception:
            expires_in = 7200
        payload["expires_at"] = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()

    @staticmethod
    def _is_expired(payload: dict[str, Any], *, early_seconds: int = 0) -> bool:
        raw = str(payload.get("expires_at") or "").strip()
        if not raw:
            return bool(payload)
        try:
            expires = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            return expires <= datetime.now(timezone.utc) + timedelta(seconds=early_seconds)
        except ValueError:
            return True


@lru_cache(maxsize=1)
def get_x_oauth_service() -> XOAuthService:
    return XOAuthService()


__all__ = ["XOAuthError", "XOAuthService", "X_READ_SCOPES", "get_x_oauth_service"]
