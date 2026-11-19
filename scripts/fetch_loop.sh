#!/usr/bin/env bash
# Containerised equivalent of the every-minute cron job: run the CTFd fetch on a loop.
# Used as the `fetcher` service entrypoint in docker-compose.yml.
set -u
cd /app
INTERVAL="${FETCH_INTERVAL:-60}"

echo "fetcher: starting (interval ${INTERVAL}s, out=${CHALLENGES_DIR:-challenges})"
while true; do
  if [ -z "${CTFD_URL:-}" ] || [ -z "${CTFD_TOKEN:-}" ]; then
    echo "fetcher: CTFD_URL/CTFD_TOKEN not set; idling"
  else
    ./scripts/fetch_cron.sh || true
  fi
  sleep "$INTERVAL"
done
