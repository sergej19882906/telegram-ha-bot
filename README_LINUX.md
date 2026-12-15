# 🐧 Установка на Linux (systemd)

Инструкция для Raspberry Pi OS, Ubuntu, Debian и других дистрибутивов.

## 1. Подготовка

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git
```

Клонирование и переход в папку:

```bash
git clone https://github.com/sergej19882906/telegram-ha-bot.git
cd telegram-ha-bot
```

## 2. Установка

```bash
./scripts/install.sh
```

Скрипт создаст виртуальное окружение `.venv`, поставит зависимости, создаст `.env`
из `.env.example` и зарегистрирует systemd-сервис `ha-telegram-bot`.

## 3. Настройка

Заполните `.env`:

```bash
nano .env
```

Минимум нужно три значения:

```env
TELEGRAM_BOT_TOKEN=123456:AA...
HA_TOKEN=долгосрочный токен из HA
ALLOWED_USER_IDS=ваш Telegram ID
```

Узнать свой Telegram ID можно у @userinfobot или из сообщения об ошибке доступа.

## 4. Запуск

```bash
sudo systemctl start ha-telegram-bot
sudo systemctl status ha-telegram-bot
```

Логи:

```bash
journalctl -u ha-telegram-bot -f          # в реальном времени
journalctl -u ha-telegram-bot --since today
```

## 5. Ручной запуск без systemd

```bash
./scripts/start.sh      # в фоне, логи в logs/bot.log
./scripts/status.sh     # статус и heartbeat
./scripts/stop.sh
```

## 6. Удаление

```bash
./scripts/uninstall.sh
```

Сервис и виртуальное окружение удаляются, `.env`, `state.json` и логи остаются.

## Raspberry Pi

- Соберите arm64-версию из [Releases](https://github.com/sergej19882906/telegram-ha-bot/releases)
  или запустите Docker-образ (multi-arch).
- Нужен 64-разрядный Raspberry Pi OS (Bookworm и новее) — бинарник собран под glibc 2.35.
- Для автозапуска используйте systemd-инструкцию выше.

## Частые проблемы

| Симптом | Причина и решение |
|---|---|
| `ALLOWED_USER_IDS пуст — бот не запустится` | Впишите свой ID или `ALLOW_ALL_USERS=1` |
| `401` от Home Assistant | Токен истёк — создайте новый долгосрочный токен |
| Бот стартует и сразу падает | `sudo journalctl -u ha-telegram-bot -n 50` |
| Не приходят уведомления из HA | Проверьте `NOTIFY_PORT`, `NOTIFY_TOKEN` и доступность порта с HA |
