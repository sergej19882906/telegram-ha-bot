"""Тесты веб-панели: вход, роли, API, защита от CSRF.

Запуск: python -X utf8 tests/test_panel.py
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import yarl
from aiohttp.test_utils import TestClient, TestServer

from bot.config import Config
from bot.panel import CONTROLLABLE, Panel
from bot.storage import StateStore

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


class FakeHA:
    """Минимальный клиент HA для панели."""

    def __init__(self):
        self.states_data = [
            {"entity_id": "light.living", "state": "on",
             "attributes": {"friendly_name": "Люстра", "brightness": 128, "supported_color_modes": ["brightness"]}},
            {"entity_id": "light.kitchen", "state": "off",
             "attributes": {"friendly_name": "Свет кухни"}},
            {"entity_id": "sensor.temp", "state": "21.5",
             "attributes": {"friendly_name": "Температура", "device_class": "temperature", "unit": "°C"}},
            {"entity_id": "binary_sensor.leak", "state": "on",
             "attributes": {"friendly_name": "Протечка", "device_class": "moisture"}},
            {"entity_id": "person.anna", "state": "home", "attributes": {"friendly_name": "Анна"}},
            {"entity_id": "light.broken", "state": "unavailable", "attributes": {"friendly_name": "Сломанная"}},
        ]
        self.calls = []

    async def config(self):
        return {"version": "2026.12", "location": {"name": "Дом"}}

    async def states(self):
        return list(self.states_data)

    async def state(self, entity_id):
        for s in self.states_data:
            if s["entity_id"] == entity_id:
                return s
        return None

    async def history(self, entity_id, hours=24):
        return [20.0, 21.0, 21.5]

    async def call_service(self, domain, service, entity_id=None, **data):
        self.calls.append((domain, service, entity_id, data))
        return []

    async def ws_command(self, command: str):
        return []

    async def _request(self, method: str, path: str, ok_404: bool = False):
        return []


def make_panel():
    tmp = Path(tempfile.gettempdir()) / "ha-panel-test"
    tmp.mkdir(parents=True, exist_ok=True)
    cfg = Config(
        bot_token="t", ha_base_url="http://ha", ha_token="h",
        allowed_user_ids=frozenset({1}),
        panel_token="admin-token",
        panel_read_token="read-token",
        macros_file=str(tmp / "macros.json"),
        schedules_file=str(tmp / "schedules.json"),
        alerts_file=str(tmp / "alerts.json"),
    )
    store = StateStore(str(Path(tempfile.gettempdir()) / "ha-panel-test-state.json"))
    store.load()
    ha = FakeHA()
    return Panel(cfg, ha, store), ha, store


async def run() -> None:
    global _checks
    panel, ha, store = make_panel()
    from aiohttp import web

    app = web.Application()
    panel.register(app)
    async with TestClient(TestServer(app)) as client:
        # ── вход ──
        resp = await client.post("/login", json={"token": "wrong"})
        check(resp.status == 401, f"неверный токен — 401: {resp.status}")

        resp = await client.post("/login", json={"token": "admin-token"})
        check(resp.status == 200, f"админ-вход: {resp.status}")
        data = await resp.json()
        check(data["role"] == "admin", f"роль админа: {data}")
        cookies = client.session.cookie_jar.filter_cookies(yarl.URL("http://127.0.0.1"))
        check(cookies.get("ha_panel") is not None, "cookie сессии выставлена")

        resp = await client.get("/api/whoami")
        check((await resp.json())["role"] == "admin", "whoami: админ")

        # ── обзор ──
        resp = await client.get("/api/overview")
        check(resp.status == 200, f"обзор: {resp.status}")
        ov = await resp.json()
        check(ov["lights"] == {"on": 1, "total": 3}, f"свет: {ov['lights']}")
        check(ov["locks"]["total"] == 0, f"замки: {ov['locks']}")
        check(ov["presence"]["home"] == ["Анна"], f"присутствие: {ov['presence']}")
        check(len(ov["alerts"]) == 1, f"тревоги: {ov['alerts']}")
        check(len(ov["problems"]) == 1, f"проблемы: {ov['problems']}")
        check(ov["ha_version"] == "2026.12", "версия HA")

        # ── список устройств ──
        resp = await client.get("/api/entities")
        data = await resp.json()
        check(data["total"] == 6, f"все сущности: {data['total']}")
        resp = await client.get("/api/entities?domain=light")
        data = await resp.json()
        check(data["total"] == 3, f"фильтр по домену: {data['total']}")
        resp = await client.get("/api/entities?q=кухн")
        data = await resp.json()
        check(data["total"] == 1 and data["items"][0]["entity_id"] == "light.kitchen", f"поиск: {data}")
        resp = await client.get("/api/entities?page=2&size=2")
        data = await resp.json()
        check(len(data["items"]) == 2 and data["pages"] == 3, f"постранично: {data['pages']}")

        # ── карточка устройства ──
        resp = await client.get("/api/entity/light.living")
        check(resp.status == 200, f"карточка: {resp.status}")
        det = await resp.json()
        check(det["name"] == "Люстра", f"имя: {det['name']}")
        check(det["attributes"]["brightness"] == 128, "атрибуты")
        check(det["can_control"] is True, "админ может управлять")
        check("toggle" in det["actions"], "доступные действия")

        resp = await client.get("/api/entity/light.living")
        resp = await client.get("/api/entity/nope")
        check(resp.status == 404, f"нет такого устройства — 404: {resp.status}")

        # ── действия ──
        resp = await client.post("/api/entity/light.living/action",
                                 json={"action": "toggle"}, headers={"X-Panel-Request": "1"})
        check(resp.status == 200, f"действие: {resp.status}")
        res = await resp.json()
        check(res["ok"] is True, "ответ действия")
        check(ha.calls and ha.calls[-1][:3] == ("homeassistant", "toggle", "light.living"), f"вызван сервис: {ha.calls}")

        # без CSRF-заголовка — отказ
        resp = await client.post("/api/entity/light.living/action", json={"action": "toggle"})
        check(resp.status == 400, f"без CSRF-заголовка — 400: {resp.status}")

        # неподдерживаемое действие
        resp = await client.post("/api/entity/light.living/action",
                                 json={"action": "hack"}, headers={"X-Panel-Request": "1"})
        check(resp.status == 400, f"неизвестное действие — 400: {resp.status}")

        # ── комнаты ──
        resp = await client.get("/api/rooms")
        check(resp.status == 200, f"комнаты: {resp.status}")
        check("rooms" in (await resp.json()), "список комнат")

        # ── энергия ──
        resp = await client.get("/api/energy")
        check(resp.status == 200, f"энергия: {resp.status}")
        en = await resp.json()
        check("power_w" in en and "consumers" in en, f"данные энергии: {list(en)}")

        # ── журнал ──
        resp = await client.get("/api/logbook?hours=24")
        check(resp.status == 200, f"журнал: {resp.status}")
        check("events" in (await resp.json()), "события журнала")

        # ── сценарии ──
        resp = await client.get("/api/macros")
        check(resp.status == 200, f"сценарии: {resp.status}")
        macros_data = await resp.json()
        check("macros" in macros_data, "список сценариев")
        resp = await client.post("/api/macros/0/run", json={}, headers={"X-Panel-Request": "1"})
        check(resp.status in (200, 404), f"запуск сценария: {resp.status}")
        resp = await client.post("/api/macros/0/run", json={})
        check(resp.status == 400, f"запуск без CSRF — 400: {resp.status}")

        # ── расписание ──
        resp = await client.get("/api/schedules")
        check(resp.status == 200, f"расписание: {resp.status}")
        check("schedules" in (await resp.json()), "список задач")

        # ── пороги ──
        resp = await client.get("/api/thresholds")
        check(resp.status == 200, f"пороги: {resp.status}")
        thr = await resp.json()
        check("thresholds" in thr and thr["can_edit"] is True, "пороги доступны админу")
        resp = await client.post("/api/thresholds",
                                 json={"entity_id": "sensor.temp", "mode": "above", "value": 30},
                                 headers={"X-Panel-Request": "1"})
        check(resp.status == 200, f"установка порога: {resp.status}")
        thr = await (await client.get("/api/thresholds")).json()
        check(any(t["entity_id"] == "sensor.temp" for t in thr["thresholds"]), "порог сохранён")
        resp = await client.post("/api/thresholds",
                                 json={"entity_id": "sensor.temp", "mode": "off"},
                                 headers={"X-Panel-Request": "1"})
        check(resp.status == 200, "порог снят")
        resp = await client.post("/api/thresholds",
                                 json={"entity_id": "sensor.temp", "mode": "above"},
                                 headers={"X-Panel-Request": "1"})
        check(resp.status == 400, f"без значения — 400: {resp.status}")

        # ── настройки ──
        resp = await client.get("/api/settings")
        check(resp.status == 200, f"настройки: {resp.status}")
        st = await resp.json()
        check(st["role"] == "admin", "роль в настройках")
        check("ha_token" not in str(st), "токен HA не отдаётся")
        check("bot_version" in st, "версия бота")

        # ── редактор конфигов ──
        resp = await client.get("/api/config/macros")
        check(resp.status == 200, f"чтение конфига: {resp.status}")
        cfg = await resp.json()
        check("data" in cfg and "can_edit" in cfg, f"структура конфига: {list(cfg)}")
        check(cfg["can_edit"] is True, "админ может редактировать")

        resp = await client.get("/api/config/unknown")
        check(resp.status == 400, f"неизвестный раздел — 400: {resp.status}")

        new_macros = {"macros": [{"name": "Тест", "icon": "⭐",
                                  "steps": [{"domain": "light", "service": "turn_off"}]}]}
        resp = await client.post("/api/config/macros/preview", json={"data": new_macros},
                                 headers={"X-Panel-Request": "1"})
        check(resp.status == 200, f"предпросмотр: {resp.status}")
        prev = await resp.json()
        check(prev["valid"] is True, "предпросмотр: конфиг валиден")
        check(isinstance(prev["changes"], list), "предпросмотр: список изменений")

        resp = await client.post("/api/config/macros/preview",
                                 json={"data": {"macros": [{"name": "", "steps": []}]}},
                                 headers={"X-Panel-Request": "1"})
        prev = await resp.json()
        check(prev["valid"] is False and prev["errors"], "предпросмотр ловит ошибки")

        resp = await client.put("/api/config/macros", json={"data": new_macros},
                                headers={"X-Panel-Request": "1"})
        check(resp.status == 200, f"сохранение: {resp.status}")
        resp = await client.get("/api/config/macros")
        cfg = await resp.json()
        check(cfg["data"]["macros"][0]["name"] == "Тест", "конфиг сохранён")

        resp = await client.put("/api/config/macros", json={"data": {"macros": [{"name": "", "steps": []}]}},
                                headers={"X-Panel-Request": "1"})
        check(resp.status == 400, f"невалидный конфиг не пишется — 400: {resp.status}")
        resp = await client.get("/api/config/macros")
        cfg = await resp.json()
        check(cfg["data"]["macros"][0]["name"] == "Тест", "файл не изменился после отказа")

        resp = await client.put("/api/config/macros", json={"data": new_macros})
        check(resp.status == 400, f"сохранение без CSRF — 400: {resp.status}")

        resp = await client.delete("/api/config/macros/0", headers={"X-Panel-Request": "1"})
        check(resp.status == 200, f"удаление записи: {resp.status}")
        resp = await client.get("/api/config/macros")
        cfg = await resp.json()
        check(not cfg["data"]["macros"], "запись удалена")

        resp = await client.post("/api/config/macros/rollback", json={},
                                 headers={"X-Panel-Request": "1"})
        check(resp.status == 200, f"откат: {resp.status}")
        resp = await client.get("/api/config/macros")
        cfg = await resp.json()
        check(cfg["data"]["macros"], "откат вернул запись")

        # ── статика панели ──
        resp = await client.get("/panel")
        check(resp.status == 200, f"панель отдаётся: {resp.status}")
        html = await resp.text()
        check("Вход в панель" in html and "/api/overview" in html, "страница панели на месте")
        for tab in ("home", "devices", "rooms", "energy", "logbook", "macros", "schedules",
                    "thresholds", "settings"):
            check(f'"{tab}"' in html, f"вкладка {tab} есть в интерфейсе")

        # ── выход ──
        resp = await client.post("/logout", headers={"X-Panel-Request": "1"})
        check(resp.status == 200, "выход")
        resp = await client.get("/api/overview")
        check(resp.status == 401, f"после выхода — 401: {resp.status}")

    # ── роль «просмотр»: читать можно, управлять нельзя ──
    panel2, ha2, _store2 = make_panel()
    app2 = web.Application()
    panel2.register(app2)
    async with TestClient(TestServer(app2)) as client:
        await client.post("/login", json={"token": "read-token"})
        resp = await client.get("/api/whoami")
        check((await resp.json())["role"] == "viewer", "роль наблюдателя")
        resp = await client.get("/api/overview")
        check(resp.status == 200, "наблюдатель читает обзор")
        resp = await client.get("/api/entity/light.living")
        det = await resp.json()
        check(det["can_control"] is False, "наблюдатель не управляет")
        resp = await client.post("/api/entity/light.living/action",
                                 json={"action": "toggle"}, headers={"X-Panel-Request": "1"})
        check(resp.status == 403, f"наблюдатель: действие запрещено — 403: {resp.status}")
        check(not ha2.calls, "сервис не вызван")
        macros_viewer = await (await client.get("/api/macros")).json()
        check(macros_viewer["can_run"] is False, "наблюдатель не запускает сценарии")
        resp = await client.get("/api/config/macros")
        cfg = await resp.json()
        check(cfg["can_edit"] is False, "наблюдатель не редактирует конфиги")
        resp = await client.put("/api/config/macros", json={"data": {"macros": []}},
                                headers={"X-Panel-Request": "1"})
        check(resp.status == 403, f"наблюдатель: правка запрещена — 403: {resp.status}")

    # ── без входа API недоступно ──
    panel3, _ha3, _s3 = make_panel()
    app3 = web.Application()
    panel3.register(app3)
    async with TestClient(TestServer(app3)) as client:
        resp = await client.get("/api/overview")
        check(resp.status == 401, f"без входа — 401: {resp.status}")
        resp = await client.get("/api/entities")
        check(resp.status == 401, "список тоже закрыт")

    # ── карта допустимых действий согласована с ботами ──
    from bot.actions import apply_action  # noqa: F401

    check("toggle" in CONTROLLABLE["light"], "свет умеет toggle")
    check("temp" in CONTROLLABLE["climate"], "климат умеет температуру")
    check("lock" in CONTROLLABLE["lock"], "замок умеет запираться")

    print(f"OK: {_checks} проверок пройдено")


asyncio.run(run())
