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


@dataclass(slots=True, frozen=True)
class Config:
    bot_token: str
    ha_base_url: str
    ha_token: str
    allowed_user_ids: frozenset[int]
    view_only_user_ids: frozenset[int] = frozenset()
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
        try:
            watch_interval = float((os.getenv("WATCH_INTERVAL") or "30").strip())
        except ValueError:
            watch_interval = 30.0
        return cls(
            bot_token=bot_token,
            ha_base_url=ha_base_url,
            ha_token=ha_token,
            allowed_user_ids=_parse_ids(os.getenv("ALLOWED_USER_IDS")),
            view_only_user_ids=_parse_ids(os.getenv("VIEW_ONLY_USER_IDS")),
            watch_interval=max(5.0, watch_interval),
            state_file=(os.getenv("STATE_FILE") or "state.json").strip() or "state.json",
            macros_file=(os.getenv("MACROS_FILE") or "macros.json").strip() or "macros.json",
            schedules_file=(os.getenv("SCHEDULES_FILE") or "schedules.json").strip() or "schedules.json",
        )
