"""Точка входа: сборка диспетчера и запуск polling."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from . import callbacks as cbx
from . import timers, watcher
from .config import Config
from .ha import HomeAssistantClient, HomeAssistantError
from .handlers import router
from .storage import StateStore
from .watcher import run_watcher

log = logging.getLogger("bot")


async def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    return dp


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    cfg = Config.load()
    if not cfg.bot_token:
        raise SystemExit("❌ Не задан TELEGRAM_BOT_TOKEN — заполните файл .env (см. .env.example)")
    if not cfg.ha_token:
        raise SystemExit("❌ Не задан HA_TOKEN — создайте долгосрочный токен в Home Assistant и впишите его в .env")

    ha = HomeAssistantClient(cfg.ha_base_url, cfg.ha_token, timeout=cfg.request_timeout)

    store = StateStore(cfg.state_file)
    store.load()
    store.ensure_file()
    cbx.init_store(store)
    watcher.init_store(store)
    timers.init_store(store)

    try:
        await ha.ping()
        log.info("Home Assistant отвечает: %s", cfg.ha_base_url)
    except HomeAssistantError as e:
        log.warning("Home Assistant пока не отвечает (%s) — продолжаю, соединение будет повторяться", e)

    bot = Bot(
        cfg.bot_token,
        default=DefaultBotProperties(
            parse_mode=ParseMode.HTML,
            link_preview_is_disabled=True,
        ),
    )
    await bot.set_my_commands([
        BotCommand(command="start", description="🏠 Главное меню"),
        BotCommand(command="search", description="🔍 Поиск устройств"),
        BotCommand(command="status", description="⚙️ Статус системы"),
    ])

    dp = await build_dispatcher()
    watch_task = asyncio.create_task(
        run_watcher(bot, ha, cfg.watch_interval, cfg.schedules_file)
    )
    log.info("Бот запущен, ожидание сообщений…")
    try:
        await dp.start_polling(bot, cfg=cfg, ha=ha, store=store)
    finally:
        watch_task.cancel()
        store.flush()
        await ha.close()
        try:
            await bot.session.close()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
