#!/usr/bin/env bash
# One command: venv, deps, ingest (WIOD, ports, countries), checks, start server on 127.0.0.1:8115.
# ./run.sh --check  does everything except start the server.
set -euo pipefail
cd "$(dirname "$0")"

CHECK_ONLY=0
[[ "${1:-}" == "--check" ]] && CHECK_ONLY=1

# Load .env (PORT, WITS_YEARS) without overriding the caller's environment.
if [[ -f .env ]]; then
  set -a; source <(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' .env); set +a
fi
PORT="${PORT:-8115}"

# Keep heavy, generated folders out of iCloud Drive sync: the real folder is NAME.nosync
# (iCloud skips names ending in .nosync) and NAME is a symlink to it. An existing real
# folder is left as it is.
nosync_dir() {
  local name="$1"
  if [[ -L "$name" ]]; then
    mkdir -p "$(readlink "$name")"
  elif [[ ! -e "$name" ]]; then
    mkdir -p "$name.nosync"
    ln -s "$name.nosync" "$name"
  fi
}
nosync_dir .venv
nosync_dir data
nosync_dir logs

if [[ ! -x .venv/bin/python ]]; then
  if ! command -v uv >/dev/null 2>&1; then
    echo "ERROR: uv is not installed and .venv is missing. Install uv (https://docs.astral.sh/uv/) and re-run." >&2
    exit 1
  fi
  echo "[run] creating .venv with uv (Python 3.12)"
  uv venv --python 3.12 --allow-existing .venv
fi

# Install requirements only when they changed since the last install.
STAMP=.venv/.requirements.sha
HASH="$(shasum -a 256 requirements.txt | cut -d' ' -f1)"
if [[ ! -f "$STAMP" || "$(cat "$STAMP")" != "$HASH" ]]; then
  echo "[run] installing requirements"
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python .venv/bin/python -r requirements.txt
  else
    .venv/bin/python -m pip install -r requirements.txt
  fi
  echo "$HASH" > "$STAMP"
else
  echo "[run] requirements up to date"
fi

mkdir -p data/raw data/processed logs

# Disk check: the project needs well under 200 MB; require 500 MB free.
FREE_KB="$(df -k . | awk 'NR==2 {print $4}')"
if (( FREE_KB < 512000 )); then
  echo "ERROR: only $((FREE_KB / 1024)) MB free on this disk; need at least 500 MB." >&2
  exit 1
fi
echo "[run] free disk: $((FREE_KB / 1024)) MB"

# Ingest. WIOD failure is fatal; ports and countries failures are recorded and the app starts anyway.
.venv/bin/python -m backend.ingest all

# Port check.
if .venv/bin/python - "$PORT" <<'PY'
import socket, sys
s = socket.socket()
try:
    s.bind(("127.0.0.1", int(sys.argv[1])))
except OSError:
    sys.exit(1)
PY
then
  echo "[run] port $PORT is free"
else
  echo "ERROR: port $PORT is already in use. Stop the other process or set PORT in .env." >&2
  exit 1
fi

if [[ ! -f frontend/index.html ]]; then
  echo "[run] note: frontend/index.html is missing; / will return a placeholder line"
fi

if (( CHECK_ONLY )); then
  echo "[run] --check passed"
  exit 0
fi

echo "[run] serving http://127.0.0.1:$PORT"
exec .venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port "$PORT"
