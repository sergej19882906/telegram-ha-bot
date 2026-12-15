"""Тесты комнат: WebSocket-путь, запасной REST и диагностика ошибок.

Запуск: python -X utf8 tests/test_rooms.py
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot import rooms
from bot.cards import rooms_text
from bot.ha import HomeAssistantError

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


AREAS = [{"area_id": "kitchen", "name": "Кухня"}]
DEVICES = [{"id": "dev1", "area_id": "kitchen"}]
ENTITIES = [
    {"entity_id": "light.k1", "area_id": None, "device_id": "dev1"},
    {"entity_id": "sensor.k2", "area_id": "kitchen", "device_id": None},
    {"entity_id": "light.disabled", "area_id": "kitchen", "disabled_by": "user"},
    {"entity_id": "domain.weird", "area_id": "kitchen"},
]
STATES = [
    {"entity_id": "light.k1", "state": "on", "attributes": {"friendly_name": "Свет кухни"}},
    {"entity_id": "sensor.k2", "state": "21", "attributes": {"friendly_name": "Температура"}},
]


class FakeHA:
    """Мок клиента HA: WebSocket или REST, на выбор."""

    def __init__(self, ws_ok: bool = True, rest_ok: bool = True):
        self.ws_ok = ws_ok
        self.rest_ok = rest_ok
        self.ws_calls: list[str] = []
        self.rest_calls: list[str] = []

    async def ws_command(self, command: str):
        self.ws_calls.append(command)
        if not self.ws_ok:
            raise HomeAssistantError("WebSocket: команда не выполнена")
        return {
            "config/area_registry/list": AREAS,
            "config/device_registry/list": DEVICES,
            "config/entity_registry/list": ENTITIES,
        }.get(command, [])

    async def _request(self, method: str, path: str, ok_404: bool = False):
        self.rest_calls.append(path)
        if not self.rest_ok:
            raise HomeAssistantError("REST недоступен")
        return {
            "/api/config/area_registry/list": AREAS,
            "/api/config/device_registry/list": DEVICES,
            "/api/config/entity_registry/list": ENTITIES,
        }.get(path, [])

    async def states(self):
        return list(STATES)


# ── основной путь: WebSocket ──
ha = FakeHA(ws_ok=True)
items, error = asyncio.run(rooms.load_rooms(ha))
check(error == "", f"без ошибок: {error}")
check(len(ha.ws_calls) == 3, f"три команды WebSocket: {ha.ws_calls}")
check(not ha.rest_calls, "REST не использовался")
check(len(items) == 1, f"одна комната: {len(items)}")
check(items[0]["name"] == "Кухня", "имя комнаты")
check(len(items[0]["items"]) == 2, f"устройства комнаты: {items[0]['items']}")
eids = [i["entity_id"] for i in items[0]["items"]]
check("light.k1" in eids and "sensor.k2" in eids, f"сущности из зоны и с устройства: {eids}")
check("light.disabled" not in eids, "отключённые сущности исключены")
check("domain.weird" not in eids, "неинтересные домены исключены")

# ── запасной путь: WebSocket недоступен, работает REST ──
ha2 = FakeHA(ws_ok=False, rest_ok=True)
items2, error2 = asyncio.run(rooms.load_rooms(ha2))
check(error2 == "", f"REST-путь без ошибок: {error2}")
check(len(ha2.rest_calls) == 3, f"три REST-запроса: {ha2.rest_calls}")
check(len(items2) == 1 and items2[0]["name"] == "Кухня", "комната найдена через REST")

# ── оба пути недоступны: показываем причину ──
ha3 = FakeHA(ws_ok=False, rest_ok=False)
items3, error3 = asyncio.run(rooms.load_rooms(ha3))
check(items3 == [], "без данных")
check("не удалось получить реестры" in error3, f"причина показана: {error3}")
body = rooms_text(items3, "ru", error3)
check("не удалось получить реестры" in body, "ошибка в тексте экрана")
check("зоны" in body.lower() or "Зоны" in body, "есть подсказка про зоны")

# ── зон нет вовсе ──
ha4 = FakeHA(ws_ok=True)


async def _empty_ws(command):
    return []


ha4.ws_command = _empty_ws
items4, error4 = asyncio.run(rooms.load_rooms(ha4))
check(items4 == [] and error4 == "", "зон нет — без ошибки")
body = rooms_text(items4, "ru", error4)
check("нет зон" in body.lower(), f"понятное сообщение: {body}")

# ── карточка комнаты ──
from bot.cards import room_text  # noqa: E402

room = {"name": "Кухня", "icon": "🍳", "items": [{"name": "Свет кухни", "state": "on"}]}
txt = room_text(room, "ru")
check("Кухня" in txt and "Свет кухни" in txt, f"карточка комнаты: {txt}")

print(f"OK: {_checks} проверок пройдено")
