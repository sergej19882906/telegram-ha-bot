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


async def fetch_areas(ha: HomeAssistantClient) -> dict[str, dict[str, Any]]:
    """Карта комнат: area_id → {name, entities}.

    Использует публичные REST-эндпоинты HA (area/device/entity registry).
    """
    try:
        areas = await ha._request("GET", "/api/config/area_registry/list", ok_404=True)  # noqa: SLF001
    except Exception as e:
        log.warning("Список зон недоступен: %s", e)
        return {}
    if not isinstance(areas, list):
        return {}

    devices: list[dict] = []
    entities: list[dict] = []
    try:
        devices = await ha._request("GET", "/api/config/device_registry/list", ok_404=True) or []  # noqa: SLF001
    except Exception as e:
        log.warning("Список устройств недоступен: %s", e)
    try:
        entities = await ha._request("GET", "/api/config/entity_registry/list", ok_404=True) or []  # noqa: SLF001
    except Exception as e:
        log.warning("Список сущностей недоступен: %s", e)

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
