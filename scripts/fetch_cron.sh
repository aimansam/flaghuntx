#!/usr/bin/env bash
# Cron entrypoint: fetch new CTFd challenges. Designed to run every minute.
# A flock prevents overlapping runs; output is appended to runs/fetch.log.
#
# Install (every 1 minute):
#   crontab -e
#   * * * * * /ABSOLUTE/PATH/flaghuntx/scripts/fetch_cron.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"

mkdir -p runs
LOCK="runs/fetch.lock"
LOG="runs/fetch.log"

# Non-blocking lock: if a previous fetch is still running, exit quietly.
exec 9>"$LOCK"
if ! flock -n 9; then
  exit 0
fi

{
  echo "=== $(date -u '+%Y-%m-%dT%H:%M:%SZ') fetch ==="
  "$PY" scripts/ctfd_fetch.py --out "${CHALLENGES_DIR:-challenges}" "$@" 2>&1 || echo "fetch failed ($?)"
} >> "$LOG" 2>&1
