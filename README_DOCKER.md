# 🐳 Запуск в Docker

## Быстрый старт

```bash
git clone https://github.com/sergej19882906/telegram-ha-bot.git
cd telegram-ha-bot
cp .env.example .env
nano .env      # заполните TELEGRAM_BOT_TOKEN, HA_TOKEN, ALLOWED_USER_IDS
docker compose up -d --build
```

Логи:

```bash
docker compose logs -f
```

Остановка:

```bash
docker compose down
```

## Готовый образ (без сборки)

Образ multi-arch: `linux/amd64` и `linux/arm64` — подходит и для Raspberry Pi.

```bash
docker run -d --name ha-telegram-bot --restart unless-stopped \
  --env-file .env \
  -v ha-bot-state:/data \
  -e STATE_FILE=/data/state.json \
  -p 8099:8099 \
  ghcr.io/sergej19882906/telegram-ha-bot:latest
```

Теги: `latest`, `main`, `1.10.0`, `1.10`, `sha-<commit>`.

## Веб-панель в контейнере

Панель слушает порт 8090 — пробросьте его и задайте токен:

```env
PANEL_PORT=8090
PANEL_HOST=0.0.0.0
PANEL_TOKEN=длинный-случайный-токен
```

```bash
docker run -d --name ha-telegram-bot --restart unless-stopped \
  --env-file .env \
  -v ha-bot-state:/data \
  -e STATE_FILE=/data/state.json \
  -p 8099:8099 -p 8090:8090 \
  ghcr.io/sergej19882906/telegram-ha-bot:latest
```

Панель: `http://<ip>:8090/panel`. Внутри контейнера `PANEL_HOST` должен быть
`0.0.0.0`, иначе порт не откроется наружу.

Для Mini App укажите публичный HTTPS-адрес в `MINI_APP_URL` — тогда панель
открывается прямо в чате Telegram.

> Если публикуете панель наружу, поставьте перед ней reverse proxy с HTTPS и
> ограничьте доступ токеном.

## Состояние и тома

| Что | Где |
|---|---|
| `state.json` (кнопки, подписки, язык) | том `bot-state`, путь `/data/state.json` |
| `.env` | передаётся через `--env-file`, не копируется в образ |
| макросы и расписание | монтируйте `macros.json` и `schedules.json` в `/data` |

Пример с дополнительными файлами:

```bash
docker run -d --name ha-telegram-bot --restart unless-stopped \
  --env-file .env \
  -v ha-bot-state:/data \
  -v "$(pwd)/macros.json:/data/macros.json" \
  -v "$(pwd)/schedules.json:/data/schedules.json" \
  -e STATE_FILE=/data/state.json \
  -e MACROS_FILE=/data/macros.json \
  -e SCHEDULES_FILE=/data/schedules.json \
  -p 8099:8099 \
  ghcr.io/sergej19882906/telegram-ha-bot:latest
```

## Приёмник уведомлений

Порт 8099 внутри контейнера пробрасывается на хост. В Home Assistant:

```yaml
rest_command:
  telegram_notify:
    url: "http://<ip-хоста>:8099/notify"
    method: POST
    headers:
      Authorization: Bearer <NOTIFY_TOKEN>
    content_type: application/json
    payload: '{"text": {{ message | tojson }}}'
```

## Проверка состояния

В образ встроен HEALTHCHECK — он смотрит свежесть heartbeat в `state.json`:

```bash
docker inspect --format '{{.State.Health.Status}}' ha-telegram-bot
```

Вручную:

```bash
docker exec ha-telegram-bot python healthcheck.py 180
```

## Сборка своего образа

```bash
docker build -t telegram-ha-bot:local .
docker run --rm -it --env-file .env telegram-ha-bot:local
```

Образ ставит зависимости из `requirements.txt`. Для воспроизводимой сборки
замените его на `requirements.lock` (зафиксированные версии) — в `Dockerfile`
это одна строка `RUN pip install -r requirements.lock`.

## Частые проблемы

| Симптом | Причина и решение |
|---|---|
| Бот сразу выходит | `docker compose logs` — чаще всего пуст `ALLOWED_USER_IDS` |
| Уведомления из HA не приходят | порт 8099 не проброшен или неверный `NOTIFY_TOKEN` |
| После перезапуска пропали подписки | не смонтирован том `/data` |
