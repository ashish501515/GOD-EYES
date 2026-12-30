#!/bin/zsh
set -u

PROJECT_DIR="/Users/ashishanand/Desktop/GODS EYE"
ENV_FILE="$PROJECT_DIR/.env"
LOG_FILE="/tmp/gods_eye_8001.log"
URL="http://127.0.0.1:8001/"

cd "$PROJECT_DIR" || exit 1

echo "=== GODS EYE — Daily Upstox Token ==="
printf "Paste today's UPSTOX_ACCESS_TOKEN (or press Enter to reuse .env): "
read -rs NEW_TOKEN
echo ""

NEW_TOKEN="$(printf '%s' "$NEW_TOKEN" | tr -d '\r\n' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"

if [ -z "$NEW_TOKEN" ]; then
  if [ -f "$ENV_FILE" ]; then
    NEW_TOKEN="$(awk -F= '/^UPSTOX_ACCESS_TOKEN=/{sub(/^UPSTOX_ACCESS_TOKEN=/,""); print; exit}' "$ENV_FILE")"
  fi
fi

if [ -z "$NEW_TOKEN" ]; then
  echo "No token provided and none found in .env. Exiting."
  read -r "?Press Enter to close..."
  exit 1
fi

python3 - "$ENV_FILE" "$NEW_TOKEN" << 'PY'
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
token = sys.argv[2].strip()
lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
out = [ln for ln in lines if not ln.startswith("UPSTOX_ACCESS_TOKEN=")]
out.append(f"UPSTOX_ACCESS_TOKEN={token}")
env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY

echo "Saved UPSTOX_ACCESS_TOKEN to .env. Restarting server on :8001..."
lsof -ti:8001 | xargs kill -9 2>/dev/null || true

set -a
[ -f "$ENV_FILE" ] && . "$ENV_FILE"
set +a
export UPSTOX_ACCESS_TOKEN="$NEW_TOKEN"

nohup python3 server.py > "$LOG_FILE" 2>&1 &
sleep 2

echo "Endpoint status:"
curl -s -o /dev/null -w "  snapshot:%{http_code} candles:%{http_code} expiries:%{http_code} chain:%{http_code} movers:%{http_code}\n" \
  "http://127.0.0.1:8001/api/market-snapshot" \
  "http://127.0.0.1:8001/api/candles?symbol=NIFTY&interval=15minute" \
  "http://127.0.0.1:8001/api/expiries?index=NIFTY" \
  "http://127.0.0.1:8001/api/option-chain?index=NIFTY" \
  "http://127.0.0.1:8001/api/fno-movers"

open "$URL"
echo "Logs: $LOG_FILE"
