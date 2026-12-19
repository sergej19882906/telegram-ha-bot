"""Тесты v1.10.0: история, журнал уведомлений, Mini App, устойчивость к битому конфигу.

Запуск: python -X utf8 tests/test_v110.py
"""

import asyncio
import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from bot.config import Config
from bot.panel import Panel
from bot.storage import StateStore

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


BOT_TOKEN = "123456:TESTBOTTOKEN"


class FakeHA:
    def __init__(self):
        self.states_data = [
            {"entity_id": "sensor.temp", "state": "21.5",
             "attributes": {"friendly_name": "Температура", "device_class": "temperature", "unit": "°C"}},
            {"entity_id": "sensor.hum", "state": "55",
             "attributes": {"friendly_name": "Влажность", "device_class": "humidity", "unit": "%"}},
            {"entity_id": "sensor.text", "state": "не число",
             "attributes": {"friendly_name": "Текст"}},
            {"entity_id": "light.a", "state": "on", "attributes": {"friendly_name": "Люстра"}},
        ]

    async def config(self):
        return {"version": "2026.12", "location": {"name": "Дом"}}

    async def states(self):
        return list(self.states_data)

    async def state(self, eid):
        for s in self.states_data:
            if s["entity_id"] == eid:
                return s
        return None

    async def history(self, eid, hours=24):
        return [20.0, 21.0, 21.5, 22.0]

    async def ws_command(self, command):
        return []

    async def _request(self, method, path, ok_404=False):
        return []


def make_panel(tmp: Path, **kwargs):
    cfg = Config(
        bot_token=BOT_TOKEN,
        ha_base_url="http://ha",
        ha_token="h",
        allowed_user_ids=frozenset({111}),
        view_only_user_ids=frozenset({222}),
        panel_token="admin-token",
        panel_read_token="read-token",
        macros_file=str(tmp / "macros.json"),
        schedules_file=str(tmp / "schedules.json"),
        alerts_file=str(tmp / "alerts.json"),
        **kwargs,
    )
    store = StateStore(str(tmp / "state.json"))
    store.load()
    return Panel(cfg, FakeHA(), store), store


def miniapp_init_data(user_id: int, bot_token: str = BOT_TOKEN) -> str:
    """Собрать корректный initData с подписью Telegram."""
    pairs = {
        "auth_date": str(int(time.time())),
        "query_id": "AAH_test",
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
    }
    check_string = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return "&".join(f"{k}={quote(v, safe='')}" for k, v in pairs.items()) + f"&hash={digest}"


async def main() -> None:
    global _checks
    tmp = Path(tempfile.mkdtemp(prefix="ha-v110-"))
    panel, store = make_panel(tmp)
    app = web.Application()
    panel.register(app)

    async with TestClient(TestServer(app)) as client:
        # ── вход админом ──
        resp = await client.post("/login", json={"token": "admin-token"})
        check(resp.status == 200, f"вход админом: {resp.status}")

        # ── история ──
        resp = await client.get("/api/history?hours=24")
        check(resp.status == 200, f"история: {resp.status}")
        hist = await resp.json()
        names = [i["name"] for i in hist["items"]]
        check("Температура" in names, f"температура в истории: {names}")
        check("Текст" not in names, "нечисловой датчик исключён")
        item = next(i for i in hist["items"] if i["name"] == "Температура")
        check(len(item["values"]) == 4, "ряд значений")
        check(item["min"] == 20.0 and item["max"] == 22.0, "минимум и максимум")
        check(item["avg"] == 21.12, f"среднее: {item['avg']}")
        check(item["unit"] == "°C", "единицы измерения")

        # ── журнал уведомлений ──
        resp = await client.get("/api/notifications")
        check(resp.status == 200, f"журнал уведомлений: {resp.status}")
        notes = await resp.json()
        check(notes["items"] == [], "журнал пуст на старте")
        store.add_notification("Тестовое уведомление", source="bot", chat_id=111)
        store.flush()
        resp = await client.get("/api/notifications")
        notes = await resp.json()
        check(len(notes["items"]) == 1, f"уведомление записано: {len(notes['items'])}")
        check(notes["items"][0]["text"] == "Тестовое уведомление", "текст уведомления")
        check(notes["items"][0]["source"] == "bot", "источник")

        # ── Mini App: корректный initData ──
        resp = await client.post("/api/miniapp", json={"initData": miniapp_init_data(111)})
        check(resp.status == 200, f"Mini App вход: {resp.status}")
        data = await resp.json()
        check(data["role"] == "admin", f"роль по Telegram ID: {data}")

        # ── Mini App: подделанная подпись ──
        resp = await client.post("/api/miniapp", json={"initData": miniapp_init_data(111, "wrong-token")})
        check(resp.status == 401, f"поддельная подпись — 401: {resp.status}")

        # ── Mini App: чужой пользователь ──
        resp = await client.post("/api/miniapp", json={"initData": miniapp_init_data(999)})
        check(resp.status == 403, f"чужой пользователь — 403: {resp.status}")

        # ── Mini App: пустой initData ──
        resp = await client.post("/api/miniapp", json={"initData": ""})
        check(resp.status == 401, f"пустой initData — 401: {resp.status}")

        # ── роль «просмотр» не может править ──
        resp = await client.post("/logout", headers={"X-Panel-Request": "1"})
        await client.post("/login", json={"token": "read-token"})
        resp = await client.get("/api/history")
        check(resp.status == 200, "наблюдатель читает историю")
        resp = await client.put("/api/config/macros", json={"data": {"macros": []}},
                                headers={"X-Panel-Request": "1"})
        check(resp.status == 403, f"наблюдатель не правит: {resp.status}")

    # ── бот продолжает работать при битом macros.json ──
    panel2, store2 = make_panel(tmp)
    (tmp / "macros.json").write_text("{это не json", encoding="utf-8")
    app2 = web.Application()
    panel2.register(app2)
    async with TestClient(TestServer(app2)) as client:
        await client.post("/login", json={"token": "admin-token"})
        resp = await client.get("/api/macros")
        check(resp.status == 200, f"битый macros.json не роняет раздел: {resp.status}")
        resp = await client.get("/api/overview")
        check(resp.status == 200, "обзор работает при битом macros.json")
        resp = await client.get("/api/config/macros")
        check(resp.status == 400, f"редактор честно сообщает о битом файле: {resp.status}")

    # ── буфер уведомлений ограничен ──
    store3 = StateStore(str(tmp / "state3.json"))
    store3.load()
    for i in range(250):
        store3.add_notification(f"сообщение {i}")
    check(len(store3.get_notifications(1000)) <= 200, "буфер уведомлений ограничен")

    # ── карточка для HA лежит рядом с панелью ──
    card = Path(__file__).resolve().parent.parent / "bot" / "webui" / "telegram-ha-panel.js"
    check(card.exists(), "JS-карточка для HA на месте")
    check("custom:telegram-ha-panel" in card.read_text(encoding="utf-8"), "карточка регистрируется")

    print(f"OK: {_checks} проверок пройдено")


asyncio.run(main())
