"""Homepage API configuration routes aligned with `.env.example`."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from server.env_store import read_env_values, save_env_values
from server.setup_catalog import (
    SETUP_FIELDS,
    SETUP_GROUPS,
    X_SETUP_GUIDE,
    public_field_state,
)


router = APIRouter(prefix="/api/v1/setup", tags=["setup"])


class SetupSaveRequest(BaseModel):
    values: dict[str, str] = Field(default_factory=dict)


def _status_payload() -> dict[str, Any]:
    env = read_env_values()
    fields = [public_field_state(spec, env.get(spec.key, "")) for spec in SETUP_FIELDS]
    doubao_ready = bool(str(env.get("DOUBAO_API_KEY") or "").strip())
    openai_ready = bool(str(env.get("OPENAI_API_KEY") or "").strip())
    x_oauth_ready = bool(
        str(env.get("X_OAUTH2_CLIENT_ID") or "").strip()
        and str(env.get("X_OAUTH2_CLIENT_SECRET") or "").strip()
    )
    x_bearer_ready = bool(str(env.get("X_API_BEARER_TOKEN") or "").strip())
    return {
        "groups": list(SETUP_GROUPS),
        "fields": fields,
        "x_guide": X_SETUP_GUIDE,
        "ready": {
            "doubao": doubao_ready,
            "openai": openai_ready,
            "x": x_oauth_ready or x_bearer_ready,
            "brief": doubao_ready,
            "playback": openai_ready,
        },
        "restart_required_keys": ["NEURALPAL_BACKEND_PORT"],
    }


@router.get("")
def get_setup() -> dict[str, Any]:
    return _status_payload()


@router.put("")
def put_setup(payload: SetupSaveRequest) -> dict[str, Any]:
    unknown = sorted(key for key in payload.values if key not in {field.key for field in SETUP_FIELDS})
    if unknown:
        raise HTTPException(status_code=400, detail=f"unsupported setup keys: {', '.join(unknown)}")
    save_env_values(payload.values)
    result = _status_payload()
    result["saved"] = True
    return result
