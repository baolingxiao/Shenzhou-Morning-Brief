#!/usr/bin/env python3
"""Build a reproducible, secret-free Morning Brief source snapshot."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
import shutil
import tempfile


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = ROOT / "open_source" / "morning_brief"

SOURCE_FILES = (
    ".env.example",
    "vite.config.ts",
    "docs/FUNCTION_REGISTRY.md",
    "docs/Project_Documentation/03_FEATURES.md",
    "docs/Project_Documentation/04_USER_GUIDE.md",
    "docs/phase4/PHASE4_REGRESSION.md",
    "docs/phase4/PHASE4_TEST_REPORT.md",
    "neuralpal/config/settings.py",
    "neuralpal/execution_receipts.py",
    "neuralpal/llm/llm_router.py",
    "neuralpal/proactive/domain.py",
    "neuralpal/proactive/events.py",
    "neuralpal/proactive/human_state.py",
    "neuralpal/proactive/metrics.py",
    "neuralpal/proactive/morning_brief.py",
    "neuralpal/proactive/news_topics.py",
    "neuralpal/proactive/notifications.py",
    "neuralpal/proactive/orchestrator.py",
    "neuralpal/proactive/podcast.py",
    "neuralpal/proactive/policy.py",
    "neuralpal/proactive/providers.py",
    "neuralpal/proactive/runtime.py",
    "neuralpal/proactive/social_news.py",
    "neuralpal/proactive/weather.py",
    "neuralpal/proactive/x_oauth.py",
    "neuralpal/shenzhou/scheduler.py",
    "neuralpal/topic_radar/morning_news_rules.py",
    "scripts/export_morning_brief_open_source.py",
    "scripts/macos/one_shot_wake_fallback.py",
    "scripts/phase4_proactive_fourteen_day_simulation.py",
    "scripts/phase4_proactive_uat.py",
    "server/proactive_routes.py",
    "server/realtime_prompt.py",
    "server/realtime_service.py",
    "server/realtime_turn_detection.py",
    "server/x_routes.py",
    "src/components/life/NewsPodcastPlayer.tsx",
    "src/components/life/ProactiveDailyPanel.tsx",
    "src/components/life/__tests__/ProactiveDailyPanel.test.tsx",
    "src/hooks/__tests__/useRealtimeVoice.test.tsx",
    "src/hooks/__tests__/useWakeAlarm.test.ts",
    "src/hooks/useRealtimeVoice.ts",
    "src/hooks/useWakeAlarm.ts",
    "src/lib/lifeApi.ts",
    "src/lib/newsTopics.ts",
    "tests/life_loop/test_phase4_proactive_engine.py",
    "tests/life_loop/test_proactive_api.py",
    "tests/test_morning_brief_export.py",
    "tests/test_one_shot_wake_fallback.py",
    "tests/test_realtime_prompt.py",
    "tests/test_realtime_service.py",
    "tests/test_social_news.py",
    "tests/test_weather.py",
    "tests/test_x_oauth.py",
    "tests/test_x_routes.py",
)

FIRMWARE_ROOT = ROOT / "firmware" / "web-removed"
FIRMWARE_EXCLUDED_PARTS = {
    "build",
    "managed_components",
    "sdkconfig",
    "sdkconfig.old",
    "dependencies.lock",
    ".gitignore",
}

FORBIDDEN_BASENAMES = {
    ".env",
    "sdkconfig",
    "sdkconfig.old",
    "client_secret.json",
    "oauth_token.json",
}
FORBIDDEN_SUFFIXES = {".bin", ".elf", ".map", ".db", ".sqlite", ".sqlite3"}
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"xox[baprs]-[0-9A-Za-z-]{12,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


def _copy_file(relative: str, destination: Path) -> None:
    source = ROOT / relative
    if not source.is_file():
        raise FileNotFoundError(f"required export file missing: {relative}")
    target = destination / "source" / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def _copy_firmware(destination: Path) -> None:
    if not FIRMWARE_ROOT.is_dir():
        return
    for source in sorted(FIRMWARE_ROOT.rglob("*")):
        if not source.is_file():
            continue
        relative = source.relative_to(FIRMWARE_ROOT)
        if any(part in FIRMWARE_EXCLUDED_PARTS for part in relative.parts):
            continue
        target = destination / "source" / "firmware" / "box3" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _copy_templates(destination: Path) -> None:
    if not TEMPLATE_DIR.is_dir():
        return
    for source in sorted(TEMPLATE_DIR.iterdir()):
        if source.is_file():
            shutil.copy2(source, destination / source.name)


def _audit(destination: Path) -> list[Path]:
    files = sorted(path for path in destination.rglob("*") if path.is_file())
    violations: list[str] = []
    for path in files:
        relative = path.relative_to(destination)
        if path.name in FORBIDDEN_BASENAMES or path.suffix.casefold() in FORBIDDEN_SUFFIXES:
            violations.append(f"forbidden file: {relative}")
            continue
        if path.name == ".env.example":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                violations.append(f"possible credential in {relative}: {pattern.pattern}")
    if violations:
        raise RuntimeError("secret audit failed:\n" + "\n".join(violations))
    return files


def _write_manifest(destination: Path, files: list[Path]) -> None:
    rows: list[str] = []
    for path in files:
        relative = path.relative_to(destination)
        if relative.name == "MANIFEST.sha256":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(f"{digest}  {relative.as_posix()}")
    (destination / "MANIFEST.sha256").write_text("\n".join(rows) + "\n", encoding="utf-8")


def export(target: Path) -> Path:
    target = target.expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}-", dir=target.parent))
    try:
        _copy_templates(staging)
        for relative in SOURCE_FILES:
            _copy_file(relative, staging)
        _copy_firmware(staging)
        files = _audit(staging)
        _write_manifest(staging, files)
        _audit(staging)

        if target.exists():
            backup = target.with_name(f"{target.name}.previous")
            if backup.exists():
                timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                backup = target.with_name(f"{target.name}.previous-{timestamp}")
            target.rename(backup)
        staging.rename(target)
        return target
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "target",
        nargs="?",
        default=str(Path.home() / "Desktop" / "Shenzhou-Morning-Brief-OpenSource"),
    )
    args = parser.parse_args()
    result = export(Path(args.target))
    print(result)


if __name__ == "__main__":
    main()
