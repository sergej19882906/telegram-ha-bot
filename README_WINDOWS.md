# 🪟 Установка на Windows

Инструкция для Windows 10/11 (x64 и arm64).

## 1. Подготовка

Установите Python 3.11+ с [python.org](https://www.python.org/downloads/windows/)
(при установке отметьте «Add python.exe to PATH»).

Клонирование:

```powershell
git clone https://github.com/sergej19882906/telegram-ha-bot.git
cd telegram-ha-bot
```

## 2. Установка

```bat
scripts\install.bat
```

Скрипт создаст `.venv`, поставит зависимости, создаст `.env` и задачу автозапуска
`TelegramHABot` в планировщике задач (при входе в систему).

## 3. Настройка

```bat
notepad .env
```

Минимум:

```env
TELEGRAM_BOT_TOKEN=123456:AA...
HA_TOKEN=долгосрочный токен из HA
ALLOWED_USER_IDS=ваш Telegram ID
```

### Веб-панель и Mini App (по желанию)

```env
PANEL_PORT=8090
PANEL_HOST=127.0.0.1
PANEL_TOKEN=длинный-случайный-токен
MINI_APP_URL=https://ваш-домен/panel
```

Панель: `http://127.0.0.1:8090/panel`. С `MINI_APP_URL` в Telegram появится кнопка
меню «🏠 Панель» — панель открывается прямо в чате (вход по подписи Telegram).

### Фиксированные версии зависимостей

```bat
.venv\Scripts\python -m pip install -r requirements.lock
```

## 4. Запуск

```bat
scripts\start.bat
scripts\status.bat
scripts\stop.bat
```

Логи пишутся в `logs\bot.log`.

## 5. Готовый бинарник (без Python)

В [Releases](https://github.com/sergej19882906/telegram-ha-bot/releases) есть
`telegram-ha-bot-windows-x64.zip` и `telegram-ha-bot-windows-arm64.zip`.
Распакуйте, положите рядом `.env` и запускайте `telegram-ha-bot.exe` — Python не нужен.

## 6. Удаление

```bat
scripts\uninstall.bat
```

Снимает задачу автозапуска и удаляет виртуальное окружение; `.env`, `state.json`
и логи остаются.

## Служба Windows

Скрипт автозапуска использует планировщик задач — он не требует сторонних
инструментов. Если нужна настоящая служба, используйте
[NSSM](https://nssm.cc/):

```bat
nssm install TelegramHABot "%CD%\.venv\Scripts\python.exe" "-m bot"
nssm set TelegramHABot AppDirectory "%CD%"
nssm start TelegramHABot
```

## Частые проблемы

| Симптом | Причина и решение |
|---|---|
| `python не найден` | Переустановите Python с галочкой «Add to PATH» |
| Бот не запускается | `type logs\bot.log` — смотрите последнюю ошибку |
| `ALLOWED_USER_IDS пуст` | Впишите ID или `ALLOW_ALL_USERS=1` |
| Не открывается порт 8099 | Проверьте `NOTIFY_PORT` и правило брандмауэра Windows |
