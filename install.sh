#!/usr/bin/env bash
# FlagHuntX installer — zero-config. Just run ./install.sh
#
# Usage:
#   ./install.sh            auto: Docker if available, else a local .venv; sets everything up
#   ./install.sh --docker   force the Docker Compose stack
#   ./install.sh --local    force a local Python .venv (+ host fetch cron if available)
#   ./install.sh --help
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

MODE=auto
for a in "$@"; do case "$a" in
  --docker) MODE=docker ;;
  --local)  MODE=local ;;
  -h|--help) sed -n '2,8p' "$0" | sed 's/^# \?//'; exit 0 ;;
  *) echo "unknown option: $a (try --help)" >&2; exit 2 ;;
esac; done

# config / secrets scaffolding (idempotent)
if [ ! -f .env ]; then cp .env.example .env; echo "• created .env — set DEEPSEEK_API_KEY (and CTFD_* to fetch)"; fi
[ -f config.toml ] || { cp config.example.toml config.toml; echo "• created config.toml"; }

# auto-pick the mode
if [ "$MODE" = auto ]; then
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then MODE=docker; else MODE=local; fi
  echo "• auto-selected mode: $MODE"
fi

if [ "$MODE" = docker ]; then
  command -v docker >/dev/null || { echo "docker not found" >&2; exit 1; }
  echo "• building and starting the Docker stack (dashboard + fetcher)…"
  docker compose up -d --build
  echo "✓ dashboard: http://localhost:8000  (the fetcher service pulls CTFd challenges every minute)"
else
  PY="${PYTHON:-python3}"
  echo "• creating .venv with $("$PY" --version)…"
  "$PY" -m venv .venv
  ./.venv/bin/pip install -U pip -q
  ./.venv/bin/pip install -e . -q
  echo "• installing CTF Python tooling (may take a while)…"
  ./.venv/bin/pip install -q \
    pwntools pycryptodome z3-solver sympy gmpy2 requests pillow volatility3 capstone pyelftools \
    || echo "  ! some CTF libs failed to install (non-fatal)"
  if command -v crontab >/dev/null 2>&1; then
    echo "• installing the every-minute CTFd fetch cron job…"
    bash scripts/install_cron.sh || echo "  ! cron install skipped"
  fi
  echo "✓ installed. Launch the dashboard:"
  echo "    . .venv/bin/activate && flaghuntx      # http://localhost:8000"
fi
