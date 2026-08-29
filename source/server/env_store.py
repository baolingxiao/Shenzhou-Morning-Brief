"""Read and write the Morning Brief `.env` without exposing secrets."""

from __future__ import annotations

from pathlib import Path

from neuralpal.config import repo_root, reload_settings
from server.setup_catalog import (
    ALLOWED_SETUP_KEYS,
    SECRET_KEYS,
    SETUP_FIELDS,
    default_env_values,
)


def env_path() -> Path:
    return repo_root() / ".env"


def _parse_env(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, rest = line.partition("=")
        values[key.strip()] = rest.strip()
    return values


def read_env_values() -> dict[str, str]:
    values = default_env_values()
    path = env_path()
    if path.is_file():
        values.update(_parse_env(path.read_text(encoding="utf-8")))
        return values
    example = repo_root() / ".env.example"
    if example.is_file():
        values.update(_parse_env(example.read_text(encoding="utf-8")))
    return values


def _format_value(key: str, value: str) -> str:
    spec = next((item for item in SETUP_FIELDS if item.key == key), None)
    token = str(value).strip()
    if spec is not None and spec.type == "boolean":
        return "true" if token.lower() in {"1", "true", "yes", "on"} else "false"
    return token


def save_env_values(updates: dict[str, str]) -> dict[str, str]:
    current = read_env_values()
    for key, raw in updates.items():
        if key not in ALLOWED_SETUP_KEYS:
            continue
        incoming = "" if raw is None else str(raw)
        if key in SECRET_KEYS and incoming.strip() in {"", "********"}:
            continue
        if incoming.strip() == "__CLEAR__":
            current[key] = ""
            continue
        current[key] = _format_value(key, incoming)

    example = repo_root() / ".env.example"
    template = example.read_text(encoding="utf-8") if example.is_file() else ""
    lines: list[str] = []
    seen: set[str] = set()
    source_lines = template.splitlines() if template else []
    if not source_lines:
        source_lines = [f"{key}=" for key in ALLOWED_SETUP_KEYS]

    for line in source_lines:
        stripped = line.strip()
        if stripped.startswith("#") or "=" not in stripped:
            lines.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        if key not in ALLOWED_SETUP_KEYS:
            lines.append(line)
            continue
        lines.append(f"{key}={current.get(key, '')}")
        seen.add(key)

    for key in ALLOWED_SETUP_KEYS:
        if key not in seen:
            lines.append(f"{key}={current.get(key, '')}")

    path = env_path()
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    reload_settings()
    return read_env_values()
