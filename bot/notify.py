"""HTTP-приёмник уведомлений от Home Assistant + сторож и самопроверка.

Home Assistant может слать сообщения боту через rest_command:

    rest_command:
      telegram_notify:
        url: "http://<ip>:8099/notify"
        method: POST
        headers:
          Authorization: Bearer <NOTIFY_TOKEN>
        content_type: application/json
        payload: '{"text": {{ message | tojson }}}'

Сторож (watchdog) периодически проверяет всю цепочку HA → бот → Telegram
и сообщает об обрыве и восстановлении.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any

from aiogram import Bot
from aiohttp import web

from .ha import HomeAssistantClient, token_fingerprint
from .i18n import t

log = logging.getLogger(__name__)

# Максимальный размер тела запроса (редактор конфигов не требует больше)
MAX_BODY_SIZE = 256 * 1024


class NotifyServer:
    """Небольшой HTTP-сервер для приёма уведомлений из HA."""

    def __init__(
        self,
        host: str,
        port: int,
        token: str,
        bot: Bot,
        notify_targets: Any,
        language: str = "ru",
        extra_setup: Any = None,
        on_send: Any = None,
    ) -> None:
        self.host = host
        self.port = port
        self.token = token
        self.bot = bot
        self.notify_targets = notify_targets
        self.language = language
        self.extra_setup = extra_setup
        self.on_send = on_send
        self._runner: web.AppRunner | None = None
        self._last_marker: str | None = None
        self._marker_seen_at: float | None = None
        self._roundtrip: dict[str, Any] = {}

    def build_app(self) -> web.Application:
        """Собрать приложение с маршрутами приёмника (и доп. маршрутами)."""
        app = web.Application(client_max_size=MAX_BODY_SIZE)
        app.router.add_post("/notify", self.handle_notify)
        app.router.add_get("/health", self.handle_health)
        if self.extra_setup is not None:
            self.extra_setup(app)
        return app

    async def start(self) -> None:
        app = self.build_app()
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, self.host, self.port)
        await site.start()
        log.info("Приёмник уведомлений слушает %s:%s/notify", self.host, self.port)

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None

    def register(self, app: web.Application) -> None:
        """Добавить маршруты приёмника в готовое приложение."""
        app.router.add_post("/notify", self.handle_notify)
        app.router.add_get("/health", self.handle_health)

    async def handle_health(self, request: web.Request) -> web.Response:
        return web.json_response({"status": "ok", "marker_seen": self._marker_seen_at})

    async def handle_notify(self, request: web.Request) -> web.Response:
        auth = request.headers.get("Authorization", "")
        if self.token:
            expected = f"Bearer {self.token}"
            if auth.strip() != expected:
                log.warning(
                    "Приёмник: запрос с неверным токеном, отпечаток=%s",
                    token_fingerprint(auth.strip().replace("Bearer ", "")),
                )
                return web.json_response({"ok": False, "error": "invalid token"}, status=401)
        log.debug("Приёмник: запрос от %s", request.remote)
        try:
            payload = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "invalid json"}, status=400)
        if not isinstance(payload, dict) or not payload.get("text"):
            return web.json_response({"ok": False, "error": "no text"}, status=400)

        text = str(payload.get("text"))
        parse_mode = payload.get("parse_mode")
        chat_ids = payload.get("chat_ids")
        marker = payload.get("marker")
        if marker:
            self._last_marker = str(marker)
            self._marker_seen_at = time.time()

        targets = (
            [int(c) for c in chat_ids]
            if isinstance(chat_ids, list)
            else list(self.notify_targets())
        )
        sent = 0
        for chat in targets:
            try:
                await self.bot.send_message(
                    chat, text, parse_mode=parse_mode or "HTML", disable_notification=False
                )
                sent += 1
            except Exception as e:
                log.warning("Не удалось отправить уведомление в чат %s: %s", chat, e)
        if self.on_send is not None:
            try:
                self.on_send(text, source="ha")
            except Exception as e:
                log.warning("Не удалось записать уведомление в журнал: %s", e)
        if marker:
            self._roundtrip[str(marker)] = {"at": time.time(), "sent": sent}
        return web.json_response({"ok": True, "sent": sent})

    def take_roundtrip(self, marker: str) -> dict[str, Any] | None:
        """Забрать результат проверки по маркеру."""
        return self._roundtrip.pop(marker, None)


async def run_watchdog(
    bot: Bot,
    server: NotifyServer,
    ha: HomeAssistantClient,
    interval: float,
    rest_command: str,
    chat_ids: set[int],
    language: str = "ru",
) -> None:
    """Периодически проверять цепочку HA → бот → Telegram."""
    log.info("Сторож уведомлений включён (интервал %.0f с)", interval)
    was_ok = True
    while True:
        await asyncio.sleep(max(60.0, interval))
        marker = uuid.uuid4().hex[:10]
        started = time.monotonic()
        try:
            await ha.call_service("rest_command", rest_command, message=marker)
            deadline = time.time() + 15
            result = None
            while time.time() < deadline:
                result = server.take_roundtrip(marker)
                if result is not None:
                    break
                await asyncio.sleep(0.5)
            if result is None:
                raise TimeoutError("не дождались ответа от HA")
            elapsed = (time.monotonic() - started) * 1000
            if not was_ok:
                await _broadcast(bot, chat_ids, t("watchdog.recovered", language))
                was_ok = True
            log.info("Сторож: цепочка жива, %.0f мс", elapsed)
        except Exception as e:
            log.warning("Сторож: цепочка уведомлений не работает: %s", e)
            if was_ok:
                await _broadcast(bot, chat_ids, t("watchdog.fail", language, error=str(e)))
                was_ok = False


async def _broadcast(bot: Bot, chat_ids: set[int], text: str) -> None:
    for chat in sorted(chat_ids):
        try:
            await bot.send_message(chat, text)
        except Exception:
            pass
