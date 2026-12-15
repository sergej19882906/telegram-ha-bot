"""Действия над сущностями — вынесены отдельно ради тестируемости (mock-HA)."""

from __future__ import annotations

import logging
from typing import Any, Protocol

from .ha import HomeAssistantClient
from .widgets import fmt_num

log = logging.getLogger(__name__)


class HasHomeAssistant(Protocol):
    """Минимальный интерфейс клиента, нужный действиям."""

    async def state(self, entity_id: str) -> dict[str, Any] | None: ...

    async def call_service(
        self, domain: str, service: str, entity_id: str | list[str] | None = None, **data: Any
    ) -> list[dict[str, Any]]: ...


async def apply_action(ha: HasHomeAssistant, eid: str, action: str, arg: str) -> str:
    """Выполнить действие над сущностью и вернуть текст-уведомление."""
    domain = eid.split(".", 1)[0]
    state = await ha.state(eid)
    if state is None:
        return "⚠️ Устройство не найдено"
    attrs = state.get("attributes") or {}

    if action == "toggle":
        await ha.call_service("homeassistant", "toggle", entity_id=eid)
        return "✅ Переключено"

    if action == "bri":
        if arg[:1] in ("+", "-"):
            if domain == "light":
                raw = attrs.get("brightness")
                cur = round(int(raw) / 255 * 100) if raw is not None else 100
            elif domain == "fan":
                cur = int(attrs.get("percentage") or 0)
            else:
                cur = 0
            new = max(5, min(100, cur + int(arg)))
        else:
            new = max(1, min(100, int(arg)))
        if domain == "light":
            await ha.call_service("light", "turn_on", entity_id=eid, brightness_pct=new)
        elif domain == "fan":
            await ha.call_service("fan", "set_percentage", entity_id=eid, percentage=new)
        else:
            await ha.call_service("homeassistant", "toggle", entity_id=eid)
        return f"✅ Уровень {new}%"

    if action == "ct":
        await ha.call_service("light", "turn_on", entity_id=eid, color_temp_kelvin=int(arg))
        return "✅ Применено"

    if action == "temp":
        tgt = attrs.get("temperature")
        base = float(tgt) if tgt is not None else (attrs.get("current_temperature") or 20.0)
        new = round(base + float(arg), 1)
        await ha.call_service("climate", "set_temperature", entity_id=eid, temperature=new)
        return f"🎯 Цель: {fmt_num(new, '°')}"

    if action == "hvac":
        await ha.call_service("climate", "set_hvac_mode", entity_id=eid, hvac_mode=arg)
        return "✅ Режим изменён"

    if action == "op":
        services = {
            "cover": {"open": "open_cover", "stop": "stop_cover", "close": "close_cover"},
            "media_player": {
                "prev": "media_previous_track", "playpause": "media_play_pause",
                "next": "media_next_track", "voldown": "volume_down",
                "volup": "volume_up", "mute": "volume_mute",
            },
            "vacuum": {"start": "start", "pause": "pause", "home": "return_to_base"},
        }
        service = services.get(domain, {}).get(arg)
        if service is None:
            return "⚠️ Действие не поддерживается"
        await ha.call_service(domain, service, entity_id=eid)
        return "✅ Готово"

    if action == "pos":
        await ha.call_service("cover", "set_cover_position", entity_id=eid, position=int(arg))
        return f"✅ Позиция {arg}%"

    if action == "run":
        if domain == "button":
            await ha.call_service("button", "press", entity_id=eid)
            return "✅ Нажато"
        if domain == "automation":
            await ha.call_service("automation", "trigger", entity_id=eid)
            return "⚡ Автоматизация сработала"
        await ha.call_service(domain, "turn_on", entity_id=eid)
        return "✅ Запущено"

    if action == "lock":
        await ha.call_service("lock", "lock", entity_id=eid)
        return "🔒 Заперто"

    if action == "unlock":
        await ha.call_service("lock", "unlock", entity_id=eid)
        return "🔓 Открыто"

    return "⚠️ Неизвестное действие"


async def turn_off_all(ha: HomeAssistantClient) -> tuple[int, int]:
    """Выключить весь свет и вентиляторы. Возвращает (свет, вентиляторы)."""
    states = await ha.states()
    lights = [
        s.get("entity_id") for s in states
        if s.get("entity_id", "").startswith("light.") and s.get("state") == "on"
    ]
    fans = [
        s.get("entity_id") for s in states
        if s.get("entity_id", "").startswith("fan.") and s.get("state") == "on"
    ]
    if lights:
        await ha.call_service("light", "turn_off", entity_id=lights)
    if fans:
        await ha.call_service("fan", "turn_off", entity_id=fans)
    return len(lights), len(fans)
