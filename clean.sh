#!/usr/bin/env bash
# Remove FlagHuntX generated artifacts. Keeps .env, config.toml and challenges/.
#
# Usage:
#   ./clean.sh              full clean: caches, runs/, DB, build metadata, .venv, Docker stack/image
#   ./clean.sh --challenges also delete fetched challenges/
#   ./clean.sh --help
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

DROP_CH=0
for a in "$@"; do case "$a" in
  --challenges) DROP_CH=1 ;;
  -h|--help) sed -n '2,7p' "$0" | sed 's/^# \?//'; exit 0 ;;
  *) echo "unknown option: $a (try --help)" >&2; exit 2 ;;
esac; done

echo "• caches and build metadata…"
find . -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
find . -type d -name '*.egg-info' -prune -exec rm -rf {} + 2>/dev/null || true
rm -rf .pytest_cache build dist
echo "• run outputs and local DB…"
rm -rf runs; rm -f flaghuntx.db
echo "• .venv…"; rm -rf .venv
if command -v docker >/dev/null 2>&1; then
  echo "• Docker stack and image…"
  docker compose down --remove-orphans 2>/dev/null || true
  docker image rm flaghuntx:latest 2>/dev/null || true
fi
if [ "$DROP_CH" = 1 ] && [ -d challenges ]; then rm -rf challenges; echo "• removed challenges/"; fi
kept=".env, config.toml"; [ "$DROP_CH" = 1 ] || kept="$kept, challenges/"
echo "✓ clean (kept $kept)."
