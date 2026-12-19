"""Конфигурация бота: читается из файла .env (см. .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


def _parse_ids(raw: str | None) -> frozenset[int]:
    """Список Telegram ID из строки через запятую или точку с запятой."""
    text = (raw or "").replace(";", ",")
    return frozenset(
        int(chunk)
        for chunk in text.replace(" ", "").split(",")
        if chunk and chunk.lstrip("-").isdigit()
    )


def _parse_allowed_users() -> frozenset[int]:
    """Доступные Telegram ID.

    Основной способ — список в ALLOWED_USER_IDS. Для одиночного пользователя
    поддерживается и короткая запись ALLOWED_USER_ID.
    """
    users = set(_parse_ids(os.getenv("ALLOWED_USER_IDS")))
    single = (os.getenv("ALLOWED_USER_ID") or "").strip()
    if single and single.lstrip("-").isdigit():
        users.add(int(single))
    return frozenset(users)


def _parse_float(raw: str | None, default: float) -> float:
    try:
        return float((raw or "").strip())
    except ValueError:
        return default


@dataclass(slots=True, frozen=True)
class Config:
    bot_token: str
    ha_base_url: str
    ha_token: str
    allowed_user_ids: frozenset[int]
    view_only_user_ids: frozenset[int] = frozenset()
    allow_all_users: bool = False
    default_lang: str = "ru"
    alerts_file: str = "alerts.json"   # пользовательские пороги и авто-реакции
    alert_chat_ids: frozenset[int] = frozenset()  # получатели тревожных уведомлений
    presence_notify: bool = False      # уведомления о приходе/уходе (по умолчанию выкл)
    notify_host: str = "0.0.0.0"
    notify_port: int = 0
    notify_token: str = ""
    watchdog_interval: float = 0.0
    watchdog_command: str = ""
    panel_host: str = "127.0.0.1"   # веб-панель по умолчанию только локально
    panel_port: int = 0             # 0 = панель выключена
    panel_token: str = ""           # админ-токен панели
    panel_read_token: str = ""      # токен только для просмотра
    mini_app_url: str = ""          # публичный HTTPS-адрес панели для Mini App
    log_file: str = ""
    request_timeout: float = 10.0
    state_refresh_delay: float = 0.4  # пауза перед перечитыванием состояния после действия
    watch_interval: float = 30.0      # период опроса слежения, сек
    state_file: str = "state.json"    # файл состояния рядом с .env
    macros_file: str = "macros.json"  # пользовательские макросы
    schedules_file: str = "schedules.json"  # cron-расписание

    @classmethod
    def load(cls) -> Config:
        load_dotenv()
        bot_token = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
        ha_base_url = (os.getenv("HA_BASE_URL") or "http://homeassistant.local:8123").strip().rstrip("/")
        ha_token = (os.getenv("HA_TOKEN") or "").strip()
        lang = (os.getenv("DEFAULT_LANG") or "ru").strip().lower()[:2]
        if lang not in ("ru", "en"):
            lang = "ru"
        return cls(
            bot_token=bot_token,
            ha_base_url=ha_base_url,
            ha_token=ha_token,
            allowed_user_ids=_parse_allowed_users(),
            view_only_user_ids=_parse_ids(os.getenv("VIEW_ONLY_USER_IDS")),
            allow_all_users=(os.getenv("ALLOW_ALL_USERS") or "").strip() in ("1", "true", "yes", "on"),
            default_lang=lang,
            alerts_file=(os.getenv("ALERTS_FILE") or "alerts.json").strip() or "alerts.json",
            alert_chat_ids=_parse_ids(os.getenv("ALERT_CHAT_IDS")),
            presence_notify=(os.getenv("PRESENCE_NOTIFY") or "").strip().lower()
            in ("1", "true", "yes", "on"),
            notify_host=(os.getenv("NOTIFY_HOST") or "0.0.0.0").strip(),
            notify_port=int(_parse_float(os.getenv("NOTIFY_PORT"), 0)),
            notify_token=(os.getenv("NOTIFY_TOKEN") or "").strip(),
            watchdog_interval=_parse_float(os.getenv("NOTIFY_WATCHDOG_INTERVAL"), 0.0),
            watchdog_command=(os.getenv("NOTIFY_WATCHDOG_COMMAND") or "").strip(),
            panel_host=(os.getenv("PANEL_HOST") or "127.0.0.1").strip(),
            panel_port=int(_parse_float(os.getenv("PANEL_PORT"), 0)),
            panel_token=(os.getenv("PANEL_TOKEN") or "").strip(),
            panel_read_token=(os.getenv("PANEL_READ_TOKEN") or "").strip(),
            mini_app_url=(os.getenv("MINI_APP_URL") or "").strip(),
            log_file=(os.getenv("LOG_FILE") or "").strip(),
            request_timeout=_parse_float(os.getenv("HA_TIMEOUT"), 10.0),
            watch_interval=max(5.0, _parse_float(os.getenv("WATCH_INTERVAL"), 30.0)),
            state_file=(os.getenv("STATE_FILE") or "state.json").strip() or "state.json",
            macros_file=(os.getenv("MACROS_FILE") or "macros.json").strip() or "macros.json",
            schedules_file=(os.getenv("SCHEDULES_FILE") or "schedules.json").strip() or "schedules.json",
        )
