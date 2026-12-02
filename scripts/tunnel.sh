#!/usr/bin/env bash
# Publiczny link https do GDApki z tego komputera (Cloudflare Quick Tunnel – bez konta, za darmo).
# Uruchom z katalogu repo:  bash scripts/tunnel.sh
# - startuje serwer (jeśli jeszcze nie działa na :8000) i tunel; link https://….trycloudflare.com pojawi się niżej
# - mikrofon (asystent głosowy) działa, bo strona jest po https; klucz ElevenLabs zostaje na tym komputerze
# - komputer musi być włączony; po restarcie skryptu link jest inny; Ctrl+C zamyka tunel (i serwer, jeśli go uruchomił)
set -euo pipefail
cd "$(dirname "$0")/.."

CF="$(command -v cloudflared || true)"
if [ -z "$CF" ]; then
  CF="$HOME/.local/bin/cloudflared"
  if [ ! -x "$CF" ]; then
    echo "Pobieram cloudflared (oficjalne wydanie Cloudflare) do $CF …"
    mkdir -p "$HOME/.local/bin"
    arch="$(uname -m)"; case "$arch" in x86_64) a=amd64;; aarch64|arm64) a=arm64;; *) a=386;; esac
    curl -sSL -o "$CF" "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$a"
    chmod +x "$CF"
  fi
fi

PY=".venv/bin/python"; [ -x "$PY" ] || PY="python3"
SERVER_PID=""
if ! curl -s -o /dev/null "http://localhost:8000/api/meta"; then
  echo "Startuję serwer na :8000 …"
  "$PY" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 > /tmp/gdapka-server.log 2>&1 &
  SERVER_PID=$!
  for _ in $(seq 60); do curl -s -o /dev/null "http://localhost:8000/api/meta" && break; sleep 1; done
fi
trap '[ -n "$SERVER_PID" ] && kill "$SERVER_PID" 2>/dev/null || true' EXIT

echo "Otwieram tunel – link https://….trycloudflare.com pojawi się za chwilę (pierwsze wejście może potrwać ~15 s):"
"$CF" tunnel --no-autoupdate --url http://localhost:8000 2>&1 | grep --line-buffered -oE "https://[a-z0-9-]+\.trycloudflare\.com|ERR.*"
