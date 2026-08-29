#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [ ! -f .env ]; then
  cp .env.example .env
fi
. "$ROOT/.venv/bin/activate" 2>/dev/null || true
PORT="${NEURALPAL_BACKEND_PORT:-8766}"
if [ -f .env ]; then
  PORT="$(awk -F= '/^NEURALPAL_BACKEND_PORT=/{print $2; exit}' .env)"
  PORT="${PORT:-8766}"
fi
export PYTHONPATH="$ROOT/source"
exec python3 -m uvicorn server.main:app --app-dir "$ROOT/source" --reload --host 127.0.0.1 --port "$PORT"
