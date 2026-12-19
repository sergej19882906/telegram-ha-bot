#!/usr/bin/env bash
# Обновление бота одной командой: pull → зависимости → перезапуск → проверка.
# Если бот не поднялся — откат на предыдущий коммит и повторный перезапуск.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

SERVICE="ha-telegram-bot"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-60}"

say() { printf '==> %s\n' "$1"; }

if [ ! -d .git ]; then
  echo "Обновление возможно только для git-репозитория" >&2
  exit 1
fi

OLD_SHA="$(git rev-parse --short HEAD)"
say "Текущая версия: $OLD_SHA"

say "Сохраняю предыдущий коммит для отката"
PREV_SHA="$(git rev-parse --short HEAD@{1} 2>/dev/null || echo "$OLD_SHA")"

say "Забираю изменения"
git pull --ff-only

if [ "$(git rev-parse --short HEAD)" = "$OLD_SHA" ]; then
  say "Новых изменений нет — перезапускаю и выхожу"
else
  say "Обновляю зависимости"
  if [ -x .venv/bin/python ]; then
    ./.venv/bin/python -m pip install -r requirements.lock >/dev/null 2>&1 || \
      ./.venv/bin/python -m pip install -r requirements.txt >/dev/null
  else
    python3 -m pip install -r requirements.txt >/dev/null
  fi
fi

restart() {
  if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files "$SERVICE.service" >/dev/null 2>&1; then
    sudo systemctl restart "$SERVICE"
    return 0
  fi
  if [ -f bot.pid ]; then
    kill "$(cat bot.pid)" 2>/dev/null || true
    sleep 2
    rm -f bot.pid
  fi
  if [ -x .venv/bin/python ]; then
    nohup ./.venv/bin/python -m bot >> logs/bot.log 2>&1 &
    echo $! > bot.pid
    return 0
  fi
  python3 -m bot >> logs/bot.log 2>&1 &
  echo $! > bot.pid
}

say "Перезапускаю бота"
mkdir -p logs
restart || { echo "Не удалось перезапустить" >&2; exit 1; }

say "Проверяю живость (до ${HEALTH_TIMEOUT} с)"
if [ -x .venv/bin/python ]; then
  PY=./.venv/bin/python
else
  PY=python3
fi

OK=0
for _ in $(seq 1 "$HEALTH_TIMEOUT"); do
  sleep 1
  if "$PY" healthcheck.py 120 >/dev/null 2>&1; then
    OK=1
    break
  fi
done

if [ "$OK" = "1" ]; then
  say "Готово, версия $(git rev-parse --short HEAD)"
  exit 0
fi

echo "Бот не ответил на проверку — откатываюсь на $PREV_SHA" >&2
git checkout -q "$PREV_SHA" 2>/dev/null || true
restart || true
for _ in $(seq 1 "$HEALTH_TIMEOUT"); do
  sleep 1
  if "$PY" healthcheck.py 120 >/dev/null 2>&1; then
    echo "Откат выполнен, бот работает на $PREV_SHA" >&2
    exit 1
  fi
done
echo "Откат не помог — смотрите логи: logs/bot.log" >&2
exit 1
