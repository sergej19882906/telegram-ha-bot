"""Комнаты Home Assistant: area_registry + device_registry + entity_registry."""

from __future__ import annotations

import logging
from typing import Any

from .ha import HomeAssistantClient

log = logging.getLogger(__name__)

# Домены, которые интересны в комнатах
INTERESTING_DOMAINS = (
    "light", "switch", "input_boolean", "fan", "cover", "climate",
    "media_player", "sensor", "binary_sensor", "lock", "automation",
    "scene", "script", "vacuum", "water_heater", "humidifier",
)

AREA_ICONS = {
    # русские названия
    "кухн": "🍳", "гостин": "🛋", "спальн": "🛏", "ванн": "🚿", "прихож": "🚪",
    "коридор": "🚪", "кабинет": "💻", "гараж": "🚗", "сад": "🌿", "балкон": "🌇",
    "детск": "🧸", "гост": "🛏", "шкаф": "🚪", "кладов": "📦",
    # английские названия
    "living": "🛋", "room": "🛋", "kitchen": "🍳", "bedroom": "🛏",
    "bath": "🚿", "bathroom": "🚿", "hall": "🚪", "corridor": "🚪",
    "office": "💻", "garage": "🚗", "garden": "🌿", "balcony": "🌇",
    "children": "🧸", "guest": "🛏", "wardrobe": "🚪",
}


def area_icon(name: str) -> str:
    """Иконка комнаты по названию."""
    low = name.lower()
    for key, icon in AREA_ICONS.items():
        if key in low:
            return icon
    return "🏠"


async def fetch_registries(ha: HomeAssistantClient) -> tuple[list, list, list, str]:
    """Получить реестры зон, устройств и сущностей.

    Сначала пробуем WebSocket API (работает во всех версиях HA), затем —
    REST-эндпоинты. Возвращаем также текст ошибки, чтобы пользователь видел
    причину, а не пустой список.
    """
    ws_commands = (
        "config/area_registry/list",
        "config/device_registry/list",
        "config/entity_registry/list",
    )
    try:
        areas = await ha.ws_command(ws_commands[0])
        devices = await ha.ws_command(ws_commands[1])
        entities = await ha.ws_command(ws_commands[2])
        return list(areas or []), list(devices or []), list(entities or []), ""
    except Exception as ws_error:
        log.info("WebSocket-реестры недоступны (%s), пробую REST", ws_error)
        ws_reason = str(ws_error)

    rest_paths = (
        "/api/config/area_registry/list",
        "/api/config/device_registry/list",
        "/api/config/entity_registry/list",
    )
    result: list[list] = []
    for path in rest_paths:
        try:
            data = await ha._request("GET", path, ok_404=True)  # noqa: SLF001
            result.append(list(data) if isinstance(data, list) else [])
        except Exception as e:
            log.warning("REST-реестр %s недоступен: %s", path, e)
            result.append([])
    if not any(result):
        return [], [], [], f"не удалось получить реестры HA: {ws_reason}"
    return result[0], result[1], result[2], ""


async def fetch_areas(ha: HomeAssistantClient) -> dict[str, dict[str, Any]]:
    """Карта комнат: area_id → {name, entities}."""
    areas, devices, entities, error = await fetch_registries(ha)
    return _build_areas(areas, devices, entities)


def _build_areas(
    areas: list,
    devices: list,
    entities: list,
) -> dict[str, dict[str, Any]]:
    """Собрать карту «зона → сущности» из реестров."""
    device_area = {
        str(d.get("id")): str(d.get("area_id"))
        for d in devices
        if isinstance(d, dict) and d.get("area_id")
    }

    result: dict[str, dict[str, Any]] = {}
    for a in areas:
        if not isinstance(a, dict):
            continue
        area_id = str(a.get("area_id") or a.get("id") or "")
        if not area_id:
            continue
        result[area_id] = {
            "area_id": area_id,
            "name": str(a.get("name") or area_id),
            "entities": [],
        }

    for ent in entities:
        if not isinstance(ent, dict):
            continue
        eid = str(ent.get("entity_id") or "")
        if not eid or eid.split(".", 1)[0] not in INTERESTING_DOMAINS:
            continue
        if ent.get("disabled_by"):
            continue
        raw_area = ent.get("area_id") or device_area.get(str(ent.get("device_id")))
        if not raw_area:
            continue
        area = result.get(str(raw_area))
        if area is not None:
            area["entities"].append(eid)
    return result


async def load_rooms(ha: HomeAssistantClient) -> tuple[list[dict[str, Any]], str]:
    """Список комнат и текст ошибки (пустой, если всё в порядке)."""
    areas, devices, entities, error = await fetch_registries(ha)
    if error:
        return [], error
    mapping = _build_areas(areas, devices, entities)
    states = await ha.states()
    rooms = rooms_list(mapping, states)
    if rooms:
        return rooms, ""
    # запасной путь: группировка по атрибуту suggested_area (HA подставляет
    # предполагаемую комнату для новых устройств)
    fallback = rooms_from_suggested(states)
    if fallback:
        return fallback, ""
    return [], ""


def rooms_from_suggested(states: list[dict]) -> list[dict[str, Any]]:
    """Сгруппировать устройства по атрибуту suggested_area (если зон нет)."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for s in states:
        attrs = s.get("attributes") or {}
        area = str(attrs.get("suggested_area") or "").strip()
        if not area:
            continue
        eid = str(s.get("entity_id", ""))
        if not eid:
            continue
        groups.setdefault(area, []).append({
            "entity_id": eid,
            "name": attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").capitalize(),
            "state": str(s.get("state", "unknown")),
        })
    out: list[dict[str, Any]] = [
        {"area_id": name.lower(), "name": name, "icon": area_icon(name), "items": items}
        for name, items in groups.items()
    ]
    out.sort(key=lambda r: r["name"].lower())
    return out


def rooms_list(areas: dict[str, dict[str, Any]], states: list[dict]) -> list[dict[str, Any]]:
    """Список комнат с числом устройств и их состояниями."""
    by_id = {str(s.get("entity_id")): s for s in states}
    out: list[dict[str, Any]] = []
    for area in areas.values():
        items = []
        for eid in area.get("entities", []):
            st = by_id.get(eid)
            if not st:
                continue
            attrs = st.get("attributes") or {}
            items.append({
                "entity_id": eid,
                "name": attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").capitalize(),
                "state": str(st.get("state", "unknown")),
            })
        if not items:
            continue
        out.append({
            "area_id": area["area_id"],
            "name": area["name"],
            "icon": area_icon(area["name"]),
            "items": items,
        })
    out.sort(key=lambda r: r["name"].lower())
    return out


def find_room(rooms: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """Найти комнаты по подстроке названия."""
    q = query.strip().lower()
    if not q:
        return []
    exact = [r for r in rooms if r["name"].lower() == q]
    if exact:
        return exact
    return [r for r in rooms if q in r["name"].lower()]
