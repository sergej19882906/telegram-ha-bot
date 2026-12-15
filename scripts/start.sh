#!/usr/bin/env bash
# Запуск бота в фоне (nohup) с логированием в logs/bot.log.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"
mkdir -p logs

if [ ! -x .venv/bin/python ]; then
  echo "Сначала выполните ./scripts/install.sh"
  exit 1
fi

if [ -f bot.pid ] && kill -0 "$(cat bot.pid)" 2>/dev/null; then
  echo "Бот уже запущен (PID $(cat bot.pid))"
  exit 0
fi

nohup ./.venv/bin/python -m bot >> logs/bot.log 2>&1 &
echo $! > bot.pid
echo "Запущен, PID $(cat bot.pid). Логи: logs/bot.log"
