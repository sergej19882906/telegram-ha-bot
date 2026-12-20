"""Точка входа: сборка диспетчера и запуск polling."""

from __future__ import annotations

import asyncio
import logging
import logging.handlers
import time
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, MenuButtonWebApp, WebAppInfo
from aiohttp import web

from . import callbacks as cbx
from . import notify as notify_mod
from . import panel as panel_mod
from . import timers, watcher
from .config import Config
from .ha import HomeAssistantClient, HomeAssistantError
from .handlers import commands_router, router
from .storage import StateStore
from .watcher import run_watcher

log = logging.getLogger("bot")

START_TIME = time.monotonic()


async def _health_response(request: web.Request) -> web.Response:
    """Проверка живости для панели и внешних мониторингов."""
    return web.json_response({"status": "ok"})


async def start_http_servers(
    cfg: Config,
    panel: Any,
    notify_server: Any,
) -> list[Any]:
    """Поднять HTTP-серверы: приёмник уведомлений и веб-панель.

    Панель всегда слушает свой порт (PANEL_PORT) — иначе она оказывалась бы
    на порту приёмника, и документированный адрес не работал бы.
    """
    runners: list[Any] = []
    panel_port = cfg.panel_port
    notify_port = cfg.notify_port

    async def serve(app: Any, host: str, port: int, what: str) -> None:
        """Поднять приложение на порту с внятной ошибкой, если порт занят."""
        runner = web.AppRunner(app, access_log=None)
        try:
            await runner.setup()
            site = web.TCPSite(runner, host, port)
            await site.start()
        except OSError as e:
            await runner.cleanup()
            log.error(
                "Не удалось занять порт %s для %s: %s. "
                "Укажите другой порт в .env и перезапустите бота.",
                port,
                what,
                e,
            )
            return
        runners.append(runner)
        log.info("%s слушает %s:%s", what, host, port)

    if notify_port and panel_port and notify_port != panel_port:
        # панель и приёмник — на разных портах
        if notify_server is not None:
            await serve(notify_server.build_app(), cfg.notify_host, notify_port, "Приёмник уведомлений")
        panel_app = web.Application(client_max_size=notify_mod.MAX_BODY_SIZE)
        if panel is not None:
            panel.register(panel_app)
        panel_app.router.add_get("/health", _health_response)
        await serve(panel_app, cfg.panel_host, panel_port, "Веб-панель")
    elif notify_port or panel_port:
        # один сервер на оба маршрута
        app = web.Application(client_max_size=notify_mod.MAX_BODY_SIZE)
        if notify_server is not None:
            notify_server.register(app)
        if panel is not None:
            panel.register(app)
        if notify_port:
            host, port = cfg.notify_host, notify_port
            what = "Приёмник уведомлений и веб-панель"
        else:
            host, port = cfg.panel_host, panel_port
            what = "Веб-панель"
            app.router.add_get("/health", _health_response)
        await serve(app, host, port, what)

    if panel_port:
        log.info(
            "Веб-панель: http://%s:%s/panel — вход по токену из PANEL_TOKEN",
            cfg.panel_host,
            panel_port,
        )
        if cfg.panel_host in ("127.0.0.1", "localhost"):
            log.info(
                "Панель доступна только с этой машины. Чтобы открыть с телефона или из "
                "Home Assistant, укажите PANEL_HOST=0.0.0.0 (и лучше закройте панель "
                "обратным прокси с HTTPS)."
            )
    return runners


def setup_logging(log_file: str = "") -> None:
    """Настроить логи в консоль и (опционально) в файл с ротацией."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file:
        try:
            path = Path(log_file).expanduser().resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            handlers.append(
                logging.handlers.RotatingFileHandler(
                    str(path), maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
                )
            )
        except OSError as e:
            logging.getLogger("bot").warning("Не удалось открыть файл логов %s: %s", log_file, e)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True,
    )


async def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    dp.include_router(commands_router)
    return dp


def _known_chats(store: StateStore, cfg: Config) -> set[int]:
    """Чаты для уведомлений: известные + явный список ALERT_CHAT_IDS."""
    chats = set(store.get_chats())
    chats.update(cfg.alert_chat_ids)
    return chats


async def main() -> None:
    cfg = Config.load()
    setup_logging(cfg.log_file)

    if not cfg.bot_token:
        raise SystemExit("❌ Не задан TELEGRAM_BOT_TOKEN — заполните файл .env (см. .env.example)")
    if not cfg.ha_token:
        raise SystemExit("❌ Не задан HA_TOKEN — создайте долгосрочный токен в Home Assistant и впишите его в .env")
    if not cfg.allowed_user_ids and not cfg.view_only_user_ids and not cfg.allow_all_users:
        raise SystemExit(
            "❌ ALLOWED_USER_IDS пуст — бот не запустится, чтобы дом не оказался под управлением "
            "любого, кто напишет боту.\n"
            "   Впишите свой Telegram ID в .env или явно разрешите всех: ALLOW_ALL_USERS=1"
        )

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
    dp = await build_dispatcher()
    if cfg.mini_app_url:
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="🏠 Панель",
                    web_app=WebAppInfo(url=cfg.mini_app_url),
                )
            )
            log.info("Mini App включён: %s", cfg.mini_app_url)
        except Exception as e:
            log.warning("Не удалось включить кнопку меню Mini App: %s", e)
    watch_task = asyncio.create_task(
        run_watcher(
            bot,
            ha,
            cfg.watch_interval,
            cfg.schedules_file,
            store,
            cfg.alerts_file,
            set(cfg.alert_chat_ids),
            cfg.presence_notify,
        )
    )

    notify_server = None
    panel = None
    runners: list[Any] = []
    panel_port = cfg.panel_port
    notify_port = cfg.notify_port

    if panel_port:
        panel = panel_mod.Panel(cfg, ha, store)
    if notify_port:
        notify_server = notify_mod.NotifyServer(
            cfg.notify_host,
            notify_port,
            cfg.notify_token,
            bot,
            lambda: _known_chats(store, cfg),
            cfg.default_lang,
            on_send=lambda text, source="ha": store.add_notification(text, source=source),
        )

    runners = await start_http_servers(cfg, panel, notify_server)
    log.info("Запущено HTTP-серверов: %d", len(runners))
    if not panel_port:
        log.info(
            "Веб-панель выключена (PANEL_PORT=0). Чтобы включить: укажите PANEL_PORT "
            "и PANEL_TOKEN в .env и перезапустите бота."
        )

    # Команды в меню Telegram — необязательный шаг: если сеть недоступна,
    # бот должен всё равно поднять панель и продолжить работу.
    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="🏠 Главное меню"),
            BotCommand(command="search", description="🔍 Поиск устройств"),
            BotCommand(command="state", description="📋 Состояние устройств"),
            BotCommand(command="status", description="⚙️ Статус системы"),
            BotCommand(command="help", description="ℹ️ Список команд"),
        ])
    except Exception as e:
        log.warning("Не удалось обновить список команд Telegram: %s", e)

    watchdog_task = None
    if cfg.watchdog_interval and cfg.watchdog_command and notify_server is not None:
        watchdog_task = asyncio.create_task(
            notify_mod.run_watchdog(
                bot,
                notify_server,
                ha,
                cfg.watchdog_interval,
                cfg.watchdog_command,
                _known_chats(store, cfg),
                cfg.default_lang,
            )
        )
    elif cfg.watchdog_interval and not cfg.watchdog_command:
        log.warning("NOTIFY_WATCHDOG_INTERVAL задан без NOTIFY_WATCHDOG_COMMAND — сторож выключен")

    log.info("Бот запущен, ожидание сообщений…")
    try:
        await dp.start_polling(bot, cfg=cfg, ha=ha, store=store)
    finally:
        watch_task.cancel()
        if watchdog_task is not None:
            watchdog_task.cancel()
        for runner in runners:
            await runner.cleanup()
        if notify_server is not None:
            await notify_server.stop()
        store.set_heartbeat(0.0)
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
