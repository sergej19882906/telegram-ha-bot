# 📁 Структура проекта

```
telegram-ha-bot/
├── bot/                     # основной код
│   ├── __main__.py          # запуск через `python -m bot`
│   ├── __init__.py          # версия пакета
│   ├── main.py              # точка входа: конфиг, диспетчер, фоновые задачи
│   ├── config.py            # чтение .env, роли, лимиты
│   ├── ha.py                # REST-клиент Home Assistant (с retry для идемпотентных вызовов)
│   ├── handlers.py          # команды меню, callback-кнопки, роли, естественный язык
│   ├── commands.py          # команды с аргументами: /on /off /set /state …
│   ├── cards.py             # тексты карточек устройств и экранов
│   ├── keyboards.py         # inline-клавиатуры
│   ├── icons.py             # эмодзи-иконки по домену и device_class
│   ├── sections.py          # разделы меню и их домены
│   ├── callbacks.py         # компактные callback_data (≤64 байт) + реестр токенов
│   ├── storage.py           # состояние в state.json (атомарная запись)
│   ├── watcher.py           # фоновый цикл: слежение, пороги, таймеры, присутствие, расписание
│   ├── alerts.py            # пороги, тревоги, авто-реакции
│   ├── timers.py            # таймеры отключения
│   ├── energy.py            # энергия и статистика потребления
│   ├── logbook.py           # журнал событий
│   ├── presence.py          # присутствие людей
│   ├── macros.py            # пользовательские макросы
│   ├── schedules.py         # cron-расписание
│   ├── nlp.py               # разбор команд на естественном языке
│   ├── calendar.py          # календарь Home Assistant
│   ├── rooms.py             # комнаты из area_registry
│   ├── aliases.py           # псевдонимы устройств из реестра HA
│   ├── notify.py            # HTTP-приёмник /notify и сторож уведомлений
│   ├── panel.py             # веб-панель: роли, JSON API, статика
│   ├── config_editor.py     # редактор конфигов: валидация, бэкап, откат
│   ├── i18n.py              # строки интерфейса ru/en
│   ├── text.py              # разбивка длинных сообщений под лимит Telegram
│   ├── retry.py             # повторяемые вызовы с backoff
│   └── widgets.py           # бары, точки, форматирование, спарклайны
├── launcher.py              # точка входа для PyInstaller
├── healthcheck.py           # проверка живости (Docker HEALTHCHECK)
├── bot/webui/               # веб-панель: index.html и карточка для HA
├── scripts/                 # install/start/stop/status/deploy/uninstall (sh и bat) + systemd-юнит
├── tests/                   # автотесты без сети и токенов
│   ├── test_render.py       # тексты и клавиатуры
│   ├── test_storage.py      # сохранение состояния
│   ├── test_actions.py      # действия над устройствами (mock HA)
│   ├── test_features.py     # пороги, таймеры, энергия, журнал
│   ├── test_advanced.py     # cron, NLP, роли, макросы, присутствие, календарь
│   ├── test_v15.py          # разбивка текста, i18n, комнаты, /notify, retry
│   ├── test_rooms.py        # комнаты: WebSocket, REST, диагностика
│   ├── test_presence_notify.py # переключатель уведомлений о присутствии
│   ├── test_aliases.py      # псевдонимы устройств и нижнее меню
│   ├── test_scripts.py      # эксплуатационные скрипты и healthcheck
│   ├── test_i18n_cards.py   # полнота i18n и английские карточки
│   ├── test_misc.py         # одиночный ALLOWED_USER_ID, отпечаток токена
│   ├── test_panel.py        # веб-панель: роли, API, CSRF
│   ├── test_panel_integration.py # /notify и /panel на одном порту
│   ├── test_config_editor.py # валидация, запись, бэкап, откат
│   ├── test_v110.py        # история, журнал уведомлений, Mini App
│   ├── test_servers.py     # порты панели и приёмника уведомлений
│   ├── test_docs.py        # соответствие документации коду
│   └── smoke_dispatcher.py  # сборка диспетчера
├── .github/workflows/
│   ├── tests.yml            # CI: ruff, mypy, тесты (Python 3.12 и 3.13)
│   ├── build.yml            # сборка бинарников PyInstaller (4 варианта)
│   └── docker.yml           # multi-arch образ в GHCR
├── Dockerfile · docker-compose.yml
├── requirements.txt · requirements.lock · requirements-dev.txt
├── pyproject.toml           # настройки ruff и mypy
├── alerts.json.example · macros.json.example · schedules.json.example
├── .env.example
├── docs/                    # инструкции (например, карточка панели для HA)
├── README.md                # основная инструкция
├── README_LINUX.md · README_WINDOWS.md · README_DOCKER.md
├── UPDATE_NOTES.md          # история изменений
└── LICENSE                  # MIT
```

## Потоки данных

1. **Telegram → бот**: `handlers.py` (меню и кнопки) и `commands.py` (команды с аргументами).
2. **Бот → Home Assistant**: `ha.py` — единственный клиент REST API; идемпотентные вызовы
   повторяются при временной ошибке (`retry.py`).
3. **Home Assistant → бот**: два пути — опрос (`watcher.py`, раз в `WATCH_INTERVAL`) и
   push через HTTP-приёмник (`notify.py`), который может вызывать любая автоматизация HA.
4. **Состояние**: `storage.py` пишет `state.json` атомарно; в нём реестр кнопок,
   подписки, пороги, таймеры, языки и heartbeat.
