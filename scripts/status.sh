#!/usr/bin/env bash
# Статус бота: процесс, systemd-сервис и свежесть heartbeat.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

if [ -f bot.pid ] && kill -0 "$(cat bot.pid)" 2>/dev/null; then
  echo "Процесс: запущен (PID $(cat bot.pid))"
else
  echo "Процесс: не запущен"
fi

if command -v systemctl >/dev/null 2>&1; then
  systemctl is-active ha-telegram-bot 2>/dev/null | sed 's/^/Сервис: /' || true
fi

if [ -x .venv/bin/python ]; then
  ./.venv/bin/python healthcheck.py || true
fi
