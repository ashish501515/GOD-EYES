#!/bin/zsh
set -e
cd "/Users/ashishanand/Desktop/GODS EYE"
NEW_TOKEN="${1:-}"
[[ -z "$NEW_TOKEN" ]] && read -s "NEW_TOKEN?Paste fresh UPSTOX_ACCESS_TOKEN: " && echo ""
export NEW_TOKEN=$(printf "%s" "$NEW_TOKEN" | tr -d "[:space:]")
[[ -z "$NEW_TOKEN" ]] && { echo "Empty token."; exit 1; }
python3 -c "import os; from pathlib import Path; p=Path(\".env\"); t=os.environ[\"NEW_TOKEN\"]; lines=[l for l in (p.read_text().splitlines() if p.exists() else []) if not l.startswith(\"UPSTOX_ACCESS_TOKEN=\")]; lines.append(f\"UPSTOX_ACCESS_TOKEN=\\\"{t}\\\"\"); p.write_text(\"\\n\".join(lines)+\"\\n\")"
chmod 600 .env
CODE=$(curl -s -o /dev/null -w "%{http_code}" -H "Accept: application/json" -H "Authorization: Bearer $NEW_TOKEN" "https://api.upstox.com/v2/market-quote/quotes?instrument_key=NSE_EQ%7CINE117A01022")
echo "Upstox HTTP: $CODE"
[[ "$CODE" == "200" ]] && exec ./start_gods_eye.command
