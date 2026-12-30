#!/bin/zsh

set -a
[ -f "/Users/ashishanand/Desktop/GODS EYE/.env" ] && . "/Users/ashishanand/Desktop/GODS EYE/.env"
set +a
#!/bin/bash
set -e

PROJECT_DIR="/Users/ashishanand/Desktop/GODS EYE"
PORT=8001
URL="http://localhost:${PORT}/"

cd "$PROJECT_DIR"

# Free port 8001 if an old server process is still lingering
lsof -ti :"${PORT}" | xargs kill -9 2>/dev/null || true

# Open the dashboard once port 8001 starts listening
(
  for _ in $(seq 1 30); do
    if curl -s -o /dev/null "$URL"; then
      open "$URL"
      break
    fi
    sleep 0.5
  done
) &

echo "Starting THE GOD'S EYE — OBSERVER on ${URL} ..."
exec uvicorn server:app --reload --port "${PORT}"
