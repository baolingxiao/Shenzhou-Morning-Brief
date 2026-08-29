"""Issue ephemeral OpenAI Realtime tokens for the browser."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from server.auth_session import AuthSession, require_auth_session
from server.realtime_service import create_realtime_session


router = APIRouter(prefix="/api/realtime", tags=["realtime"])


class RealtimeSessionRequest(BaseModel):
    sessionId: str = Field(default="local-user", min_length=1, max_length=160)
    characterId: str = Field(default="default", max_length=80)
    mode: str = Field(default="voice_chat", max_length=40)


@router.post("/session")
def realtime_session(
    payload: RealtimeSessionRequest,
    _: AuthSession = Depends(require_auth_session),
) -> dict[str, object]:
    try:
        result = create_realtime_session(
            character_id=payload.characterId,
            session_id=payload.sessionId,
            mode=payload.mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        "client_secret": result.client_secret,
        "model": result.model,
        "voice": result.voice,
        "expires_at": result.expires_at,
        "session_id": result.session_id,
        "renew_after_seconds": result.renew_after_seconds,
    }
