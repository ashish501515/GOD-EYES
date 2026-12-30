#!/usr/bin/env bash
set -e

APP_DIR="/Users/ashishanand/Desktop/GODS EYE"
cd "$APP_DIR"

TOKEN_INPUT="${1:-PASTE_YOUR_REAL_TOKEN}"
if [ -z "$TOKEN_INPUT" ] || [ "$TOKEN_INPUT" = "PASTE_YOUR_REAL_TOKEN" ]; then
  echo "Error: Replace PASTE_YOUR_REAL_TOKEN with your actual Upstox access token."
  echo "Usage: ./setup_and_start.sh \"your_real_upstox_token\""
  exit 1
fi

# 1. Write .env with restricted permissions
printf 'UPSTOX_ACCESS_TOKEN="%s"\n' "$TOKEN_INPUT" > "$APP_DIR/.env"
chmod 600 "$APP_DIR/.env"
echo "Saved UPSTOX_ACCESS_TOKEN to $APP_DIR/.env"

# 2. Ensure start_gods_eye.command sources .env cleanly
CMD_FILE="$APP_DIR/start_gods_eye.command"
if [ -f "$CMD_FILE" ]; then
  cp "$CMD_FILE" "$CMD_FILE.bak.$(date +%Y%m%d_%H%M%S)"
  if ! grep -q "set -a" "$CMD_FILE"; then
    python3 - << 'PYEOF'
from pathlib import Path

cmd_path = Path("/Users/ashishanand/Desktop/GODS EYE/start_gods_eye.command")
content = cmd_path.read_text(encoding="utf-8")

env_block = """
set -a
[ -f "/Users/ashishanand/Desktop/GODS EYE/.env" ] && . "/Users/ashishanand/Desktop/GODS EYE/.env"
set +a
"""

if "#!/usr/bin/env bash" in content or "#!/bin/zsh" in content:
    lines = content.splitlines(keepends=True)
    lines.insert(1, env_block)
    cmd_path.write_text("".join(lines), encoding="utf-8")
else:
    cmd_path.write_text("#!/bin/zsh\n" + env_block + content, encoding="utf-8")

cmd_path.chmod(0o755)
print("Updated start_gods_eye.command to load .env")
PYEOF
  else
    chmod 755 "$CMD_FILE"
    echo "start_gods_eye.command already loads environment variables"
  fi
else
  cat << 'CMDEOF' > "$CMD_FILE"
#!/bin/zsh
cd "/Users/ashishanand/Desktop/GODS EYE"
set -a
[ -f "/Users/ashishanand/Desktop/GODS EYE/.env" ] && . "/Users/ashishanand/Desktop/GODS EYE/.env"
set +a

lsof -ti :8001 | xargs kill -9 2>/dev/null || true
open "http://localhost:8001/"
exec uvicorn server:app --host 127.0.0.1 --port 8001 --reload
CMDEOF
  chmod 755 "$CMD_FILE"
  echo "Created start_gods_eye.command"
fi

# 3. Export for current shell and launch
export UPSTOX_ACCESS_TOKEN="$TOKEN_INPUT"
exec "$CMD_FILE"
