"""Smoke-проверка сборки диспетчера и Bot-объекта (без сети).

Запуск: python -X utf8 tests/smoke_dispatcher.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import asyncio

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from bot.ha import HomeAssistantClient
from bot.main import build_dispatcher


async def go() -> None:
    ha = HomeAssistantClient("http://localhost:8123", "tok")
    dp = await build_dispatcher()
    assert dp.sub_routers, "роутер не подключён"
    bot = Bot("123456:TEST", default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    print(f"smoke OK: роутеров={len(dp.sub_routers)}, объект Bot создан")
    try:
        await bot.session.close()
    except Exception:
        pass
    await ha.close()


asyncio.run(go())
