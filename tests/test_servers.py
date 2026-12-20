"""Тесты запуска HTTP-серверов: панель на своём порту, приёмник — на своём.

Запуск: python -X utf8 tests/test_servers.py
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

from aiohttp import ClientSession  # noqa: E402

from bot.config import Config
from bot.main import start_http_servers
from bot.notify import NotifyServer
from bot.panel import Panel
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


class FakeHA:
    async def config(self):
        return {"version": "2026.12", "location": {"name": "Дом"}}

    async def states(self):
        return []

    async def state(self, eid):
        return None

    async def history(self, eid, hours=24):
        return []

    async def ws_command(self, command):
        return []

    async def _request(self, method, path, ok_404=False):
        return []


class FakeBot:
    async def send_message(self, chat_id, body, **kwargs):
        return None


def make_cfg(tmp: Path, **kwargs) -> Config:
    return Config(
        bot_token="1:TEST",
        ha_base_url="http://ha",
        ha_token="h",
        allowed_user_ids=frozenset({1}),
        panel_token="pt",
        macros_file=str(tmp / "macros.json"),
        schedules_file=str(tmp / "schedules.json"),
        alerts_file=str(tmp / "alerts.json"),
        **kwargs,
    )


async def main() -> None:
    global _checks
    tmp = Path(tempfile.mkdtemp(prefix="ha-servers-"))

    # ── панель и приёмник на разных портах ──
    panel_port, notify_port = free_port(), free_port()
    cfg = make_cfg(tmp, panel_port=panel_port, panel_host="127.0.0.1",
                   notify_port=notify_port, notify_host="127.0.0.1", notify_token="nt")
    store = StateStore(str(tmp / "state.json"))
    store.load()
    panel = Panel(cfg, FakeHA(), store)
    notify = NotifyServer("127.0.0.1", notify_port, "nt", FakeBot(), lambda: {1}, "ru")
    runners = await start_http_servers(cfg, panel, notify)
    try:
        check(len(runners) == 2, f"поднято серверов: {len(runners)}")
        async with ClientSession() as c:
            r = await c.get(f"http://127.0.0.1:{panel_port}/panel")
            check(r.status == 200, f"панель на своём порту: {r.status}")
            r = await c.get(f"http://127.0.0.1:{panel_port}/health")
            check(r.status == 200, f"health панели: {r.status}")
            r = await c.get(f"http://127.0.0.1:{notify_port}/health")
            check(r.status == 200, f"приёмник на своём порту: {r.status}")
            r = await c.get(f"http://127.0.0.1:{notify_port}/panel")
            check(r.status == 404, f"панели на порту приёмника нет: {r.status}")
    finally:
        for runner in runners:
            await runner.cleanup()

    # ── только панель ──
    only_panel = free_port()
    cfg2 = make_cfg(tmp, panel_port=only_panel, panel_host="127.0.0.1", notify_port=0)
    panel2 = Panel(cfg2, FakeHA(), store)
    runners2 = await start_http_servers(cfg2, panel2, None)
    try:
        check(len(runners2) == 1, f"поднято серверов: {len(runners2)}")
        async with ClientSession() as c:
            r = await c.get(f"http://127.0.0.1:{only_panel}/panel")
            check(r.status == 200, f"панель без приёмника: {r.status}")
    finally:
        for runner in runners2:
            await runner.cleanup()

    # ── оба на одном порту ──
    same = free_port()
    cfg3 = make_cfg(tmp, panel_port=same, panel_host="127.0.0.1",
                   notify_port=same, notify_host="127.0.0.1", notify_token="nt")
    panel3 = Panel(cfg3, FakeHA(), store)
    notify3 = NotifyServer("127.0.0.1", same, "nt", FakeBot(), lambda: {1}, "ru")
    runners3 = await start_http_servers(cfg3, panel3, notify3)
    try:
        check(len(runners3) == 1, f"один сервер на оба: {len(runners3)}")
        async with ClientSession() as c:
            r = await c.get(f"http://127.0.0.1:{same}/panel")
            check(r.status == 200, f"панель на общем порту: {r.status}")
            r = await c.post(f"http://127.0.0.1:{same}/notify",
                             json={"text": "x"}, headers={"Authorization": "Bearer nt"})
            check(r.status == 200, f"приёмник на общем порту: {r.status}")
    finally:
        for runner in runners3:
            await runner.cleanup()

    # ── порт занят: бот не падает, а пишет понятную ошибку ──
    busy = free_port()
    holder = socket.socket()
    holder.bind(("127.0.0.1", busy))
    holder.listen(1)
    cfg4 = make_cfg(tmp, panel_port=busy, panel_host="127.0.0.1", notify_port=0)
    panel4 = Panel(cfg4, FakeHA(), store)
    runners4 = await start_http_servers(cfg4, panel4, None)
    try:
        check(len(runners4) == 0, f"занятый порт не роняет бота: {len(runners4)}")
    finally:
        holder.close()
        for runner in runners4:
            await runner.cleanup()

    # ── панель выключена: серверов нет ──
    cfg5 = make_cfg(tmp, panel_port=0, notify_port=0)
    runners5 = await start_http_servers(cfg5, None, None)
    check(not runners5, "панель выключена — серверов нет")

    print(f"OK: {_checks} проверок пройдено")


asyncio.run(main())
