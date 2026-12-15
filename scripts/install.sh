#!/usr/bin/env bash
# Установка бота в текущей папке: виртуальное окружение, зависимости, .env, systemd-сервис.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

echo "==> Установка в $DIR"

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || { echo "Не найден $PY"; exit 1; }

echo "==> Создаю виртуальное окружение"
"$PY" -m venv .venv
./.venv/bin/python -m pip install --upgrade pip >/dev/null
./.venv/bin/python -m pip install -r requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  echo "==> Создан .env — заполните TELEGRAM_BOT_TOKEN, HA_TOKEN и ALLOWED_USER_IDS"
else
  echo "==> .env уже существует, не трогаю"
fi

mkdir -p logs

if command -v systemctl >/dev/null 2>&1; then
  echo "==> Устанавливаю systemd-сервис"
  sudo cp scripts/ha-bot.service /etc/systemd/system/ha-telegram-bot.service
  sudo sed -i "s|%WORKDIR%|$DIR|g; s|%USER%|$USER|g" /etc/systemd/system/ha-telegram-bot.service
  sudo systemctl daemon-reload
  sudo systemctl enable ha-telegram-bot
  echo "==> Готово: sudo systemctl start ha-telegram-bot"
else
  echo "==> systemd недоступен. Запуск вручную: ./scripts/start.sh"
fi

echo
echo "Проверка: ./scripts/status.sh"
