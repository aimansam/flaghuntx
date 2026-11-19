#!/usr/bin/env bash
# Add (or refresh) the every-minute CTFd fetch cron job for this checkout.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LINE="* * * * * $ROOT/scripts/fetch_cron.sh"
TMP="$(mktemp)"
crontab -l 2>/dev/null | grep -v "fetch_cron.sh" > "$TMP" || true
echo "$LINE" >> "$TMP"
crontab "$TMP"
rm -f "$TMP"
echo "Installed cron job:"
echo "  $LINE"
echo "Logs: $ROOT/runs/fetch.log"
