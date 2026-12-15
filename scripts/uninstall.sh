#!/usr/bin/env bash
# Удаление сервиса systemd и виртуального окружения (файлы проекта не трогаем).
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

if command -v systemctl >/dev/null 2>&1; then
  sudo systemctl stop ha-telegram-bot 2>/dev/null || true
  sudo systemctl disable ha-telegram-bot 2>/dev/null || true
  sudo rm -f /etc/systemd/system/ha-telegram-bot.service
  sudo systemctl daemon-reload
  echo "Сервис systemd удалён"
fi

if [ -f bot.pid ]; then
  kill "$(cat bot.pid)" 2>/dev/null || true
  rm -f bot.pid
fi

rm -rf .venv
echo "Виртуальное окружение удалено. Файлы (.env, state.json, логи) оставлены."
