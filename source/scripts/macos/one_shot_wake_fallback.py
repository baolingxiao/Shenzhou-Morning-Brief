#!/usr/bin/env python3
"""One-shot volume guard and audible fallback for an armed Morning Brief.

The browser writes an execution receipt after OpenAI Realtime is connected.
Shortly before the wake this watcher restores an audible output volume. Five
minutes after the wake it stays silent when the receipt matches the scheduled
wake; otherwise it restores volume again and plays the local alarm three times.
It never claims that weather or news played when only the alarm fallback ran.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import time


def parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("target time must include a timezone")
    return parsed


def matching_receipt(receipt_path: Path, expected_wake: datetime) -> bool:
    try:
        payload = json.loads(receipt_path.read_text(encoding="utf-8"))
        received = parse_datetime(str(payload["target_at"]))
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return False
    return (
        payload.get("result") == "STARTED"
        and payload.get("playback_mode") == "openai_realtime"
        and abs((received - expected_wake).total_seconds()) < 2
    )


def wait_until(target: datetime) -> None:
    while True:
        remaining = (target - datetime.now(target.tzinfo)).total_seconds()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 30))


def ensure_audible_volume(volume: int) -> bool:
    """Restore a bounded macOS output volume and explicitly clear mute."""

    level = max(1, min(volume, 100))
    result = subprocess.run(
        [
            "/usr/bin/osascript",
            "-e",
            f"set volume output volume {level} without output muted",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def write_outcome(path: Path, payload: dict[str, object]) -> None:
    """Atomically persist fallback state so later audits do not depend on stdout."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wake-at", required=True, type=parse_datetime)
    parser.add_argument("--prepare-at", type=parse_datetime)
    parser.add_argument("--check-at", required=True, type=parse_datetime)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument(
        "--outcome",
        type=Path,
        default=Path("data/run/automatic-wake-fallback-latest.json"),
    )
    parser.add_argument("--audio", required=True, type=Path)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--volume", type=int, default=80)
    args = parser.parse_args()

    if not args.audio.is_file():
        raise SystemExit(f"alarm audio does not exist: {args.audio}")
    if args.prepare_at and args.prepare_at > args.check_at:
        raise SystemExit("prepare time must not be after receipt check time")

    outcome: dict[str, object] = {
        "result": "ARMED",
        "wake_at": args.wake_at.isoformat(),
        "prepare_at": args.prepare_at.isoformat() if args.prepare_at else None,
        "check_at": args.check_at.isoformat(),
        "armed_at": datetime.now(args.wake_at.tzinfo).isoformat(),
        "target_volume": max(1, min(args.volume, 100)),
        "repeat": max(1, min(args.repeat, 5)),
    }
    write_outcome(args.outcome, outcome)

    if args.prepare_at:
        wait_until(args.prepare_at)
        volume_prepared = ensure_audible_volume(args.volume)
        outcome.update({
            "result": "VOLUME_PREPARED" if volume_prepared else "VOLUME_PREPARE_FAILED",
            "volume_prepared": volume_prepared,
            "prepared_at": datetime.now(args.wake_at.tzinfo).isoformat(),
        })
        write_outcome(args.outcome, outcome)
        if volume_prepared:
            print(f"[wake-fallback] Output volume prepared at {args.volume}% and unmuted.", flush=True)
        else:
            print("[wake-fallback] WARNING: could not prepare output volume.", flush=True)

    wait_until(args.check_at)

    if matching_receipt(args.receipt, args.wake_at):
        outcome.update({
            "result": "SUPPRESSED_REALTIME_CONFIRMED",
            "checked_at": datetime.now(args.wake_at.tzinfo).isoformat(),
            "matching_realtime_receipt": True,
            "fallback_played": False,
        })
        write_outcome(args.outcome, outcome)
        print("[wake-fallback] Realtime STARTED receipt verified; backup alarm suppressed.", flush=True)
        return 0

    print("[wake-fallback] No matching Realtime receipt; playing truthful alarm-only fallback.", flush=True)
    volume_restored = ensure_audible_volume(args.volume)
    if not volume_restored:
        print("[wake-fallback] WARNING: could not restore output volume before fallback.", flush=True)
    success = False
    attempts = max(1, min(args.repeat, 5))
    for _ in range(attempts):
        result = subprocess.run(["/usr/bin/afplay", str(args.audio)], check=False)
        success = result.returncode == 0 or success
        time.sleep(2)
    outcome.update({
        "result": "FALLBACK_PLAYED" if success else "FALLBACK_FAILED",
        "checked_at": datetime.now(args.wake_at.tzinfo).isoformat(),
        "matching_realtime_receipt": False,
        "volume_restored": volume_restored,
        "fallback_played": success,
        "play_attempts": attempts,
    })
    write_outcome(args.outcome, outcome)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
