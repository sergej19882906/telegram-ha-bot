#!/usr/bin/env bash
# Остановка бота, запущенного через start.sh.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

if [ ! -f bot.pid ]; then
  echo "Бот не запущен (нет bot.pid)"
  exit 0
fi

PID="$(cat bot.pid)"
if kill -0 "$PID" 2>/dev/null; then
  kill "$PID"
  sleep 2
  kill -9 "$PID" 2>/dev/null || true
  echo "Остановлен (PID $PID)"
else
  echo "Процесс $PID не найден"
fi
rm -f bot.pid
