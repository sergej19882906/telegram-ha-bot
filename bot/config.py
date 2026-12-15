"""Конфигурация бота: читается из файла .env (см. .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(slots=True, frozen=True)
class Config:
    bot_token: str
    ha_base_url: str
    ha_token: str
    allowed_user_ids: frozenset[int]
    request_timeout: float = 10.0
    state_refresh_delay: float = 0.4  # пауза перед перечитыванием состояния после действия
    watch_interval: float = 30.0      # период опроса слежения, сек
    state_file: str = "state.json"    # файл состояния рядом с .env

    @classmethod
    def load(cls) -> "Config":
        load_dotenv()
        bot_token = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
        ha_base_url = (os.getenv("HA_BASE_URL") or "http://homeassistant.local:8123").strip().rstrip("/")
        ha_token = (os.getenv("HA_TOKEN") or "").strip()
        raw_ids = (os.getenv("ALLOWED_USER_IDS") or "").replace(";", ",")
        allowed = frozenset(
            int(chunk)
            for chunk in raw_ids.replace(" ", "").split(",")
            if chunk and chunk.lstrip("-").isdigit()
        )
        try:
            watch_interval = float((os.getenv("WATCH_INTERVAL") or "30").strip())
        except ValueError:
            watch_interval = 30.0
        return cls(
            bot_token=bot_token,
            ha_base_url=ha_base_url,
            ha_token=ha_token,
            allowed_user_ids=allowed,
            watch_interval=max(5.0, watch_interval),
            state_file=(os.getenv("STATE_FILE") or "state.json").strip() or "state.json",
        )
