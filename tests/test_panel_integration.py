"""Интеграционная проверка: /notify и /panel на одном порту.

Запуск: python -X utf8 tests/test_panel_integration.py
"""

import asyncio
import os
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from aiohttp import (  # noqa: E402
    ClientSession,
    CookieJar,
    web,  # noqa: E402
)

from bot.config import Config  # noqa: E402
from bot.notify import NotifyServer  # noqa: E402
from bot.panel import Panel  # noqa: E402
from bot.storage import StateStore  # noqa: E402

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class FakeBot:
    def __init__(self) -> None:
        self.sent: list[tuple] = []

    async def send_message(self, chat_id, body, **kwargs):
        self.sent.append((chat_id, body))


class FakeHA:
    async def config(self):
        return {"version": "2026.12", "location": {"name": "Дом"}}

    async def states(self):
        return [
            {"entity_id": "light.a", "state": "on", "attributes": {"friendly_name": "Люстра"}},
            {"entity_id": "person.anna", "state": "home", "attributes": {"friendly_name": "Анна"}},
        ]

    async def state(self, eid):
        for s in await self.states():
            if s["entity_id"] == eid:
                return s
        return None

    async def history(self, eid, hours=24):
        return [1.0, 2.0]


async def main() -> None:
    port = free_port()
    cfg = Config(
        bot_token="t", ha_base_url="http://ha", ha_token="h",
        allowed_user_ids=frozenset({1}),
        notify_port=port, notify_token="nt",
        panel_token="pt", panel_read_token="rt",
    )
    store = StateStore(str(Path(tempfile.gettempdir()) / "ha-panel-integration.json"))
    store.load()
    panel = Panel(cfg, FakeHA(), store)
    fake_bot = FakeBot()
    server = NotifyServer(
        "127.0.0.1", port, "nt", fake_bot, lambda: {1}, "ru",
        extra_setup=panel.register,
    )
    await server.start()
    base = f"http://127.0.0.1:{port}"
    try:
        # браузеры принимают cookie для IP-адресов, aiohttp — только с unsafe=True
        jar = CookieJar(unsafe=True)
        async with ClientSession(cookie_jar=jar) as c:
            r = await c.get(f"{base}/health")
            check(r.status == 200, f"/health: {r.status}")

            r = await c.get(f"{base}/panel")
            html = await r.text()
            check(r.status == 200 and "Вход в панель" in html, f"/panel: {r.status}")

            r = await c.post(f"{base}/login", json={"token": "pt"})
            check(r.status == 200, f"/login: {r.status}")

            r = await c.get(f"{base}/api/overview")
            data = await r.json()
            check(r.status == 200, f"/api/overview: {r.status}")
            check(data["lights"]["on"] == 1, f"свет: {data['lights']}")
            check(data["presence"]["home"] == ["Анна"], f"присутствие: {data['presence']}")

            r = await c.post(f"{base}/notify", json={"text": "тест"},
                             headers={"Authorization": "Bearer nt"})
            check(r.status == 200, f"/notify: {r.status}")
            check(fake_bot.sent and fake_bot.sent[-1][1] == "тест", "сообщение доставлено")

            r = await c.post(f"{base}/notify", json={"text": "тест"},
                             headers={"Authorization": "Bearer bad"})
            check(r.status == 401, f"/notify с чужим токеном: {r.status}")

            # ── панель живёт на своём порту, приёмник — на своём ──
            panel_port = free_port()
            notify_port = free_port()
            panel_app = web.Application()
            panel.register(panel_app)
            notify_server = NotifyServer(
                "127.0.0.1", notify_port, "nt", FakeBot(), lambda: {1}, "ru",
            )
            notify_app = notify_server.build_app()
            panel_runner = web.AppRunner(panel_app)
            await panel_runner.setup()
            await web.TCPSite(panel_runner, "127.0.0.1", panel_port).start()
            notify_runner = web.AppRunner(notify_app)
            await notify_runner.setup()
            await web.TCPSite(notify_runner, "127.0.0.1", notify_port).start()
            try:
                async with ClientSession(cookie_jar=CookieJar(unsafe=True)) as c2:
                    r = await c2.get(f"http://127.0.0.1:{panel_port}/panel")
                    check(r.status == 200, f"панель на своём порту {panel_port}: {r.status}")
                    r = await c2.get(f"http://127.0.0.1:{notify_port}/health")
                    check(r.status == 200, f"приёмник на своём порту {notify_port}: {r.status}")
                    r = await c2.get(f"http://127.0.0.1:{notify_port}/panel")
                    check(r.status == 404, f"панели на порту приёмника нет: {r.status}")
            finally:
                await panel_runner.cleanup()
                await notify_runner.cleanup()
    finally:
        await server.stop()

    print(f"OK: {_checks} проверок пройдено")


asyncio.run(main())
