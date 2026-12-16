"""Присутствие людей: кто дома, кто ушёл, уведомления о приходе/уходе."""

from __future__ import annotations

import logging
from typing import Any

from .widgets import esc, fmt_uptime, short

log = logging.getLogger(__name__)

HOME_STATES = {"home", "home_"}
AWAY_STATES = {"not_home"}


def from_state(state: dict) -> dict[str, Any]:
    """Собрать запись о человеке из состояния сущности."""
    eid = str(state.get("entity_id", ""))
    attrs = state.get("attributes") or {}
    return {
        "entity_id": eid,
        "domain": eid.split(".", 1)[0] if "." in eid else "",
        "name": attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").capitalize(),
        "state": str(state.get("state", "unknown")),
        "last_changed": attrs.get("last_changed") or "",
        "source": attrs.get("source_type") or "",
        "latitude": attrs.get("latitude"),
        "longitude": attrs.get("longitude"),
        "device_trackers": attrs.get("device_trackers") or [],
    }


def collect(states: list[dict]) -> list[dict]:
    """Люди (person) и трекеры (device_tracker) с их состоянием."""
    people: list[dict] = []
    for s in states:
        eid = str(s.get("entity_id", ""))
        domain = eid.split(".", 1)[0]
        if domain not in ("person", "device_tracker"):
            continue
        attrs = s.get("attributes") or {}
        people.append({
            "entity_id": eid,
            "domain": domain,
            "name": attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").capitalize(),
            "state": str(s.get("state", "unknown")),
            "last_changed": attrs.get("last_changed") or "",
            "source": attrs.get("source_type") or "",
            "latitude": attrs.get("latitude"),
            "longitude": attrs.get("longitude"),
            "device_trackers": attrs.get("device_trackers") or [],
        })
    people.sort(key=lambda p: (p["state"] not in HOME_STATES, p["name"].lower()))
    return people


def is_home(person: dict) -> bool:
    return person.get("state") in HOME_STATES


def presence_text(states: list[dict]) -> str:
    """Сводка: кто дома."""
    people = collect(states)
    lines = ["👥 <b>Присутствие</b>", ""]
    if not people:
        lines.append("<i>В Home Assistant нет сущностей person/device_tracker.</i>")
        return "\n".join(lines)
    home = [p for p in people if is_home(p)]
    away = [p for p in people if not is_home(p)]
    if home:
        lines.append(f"🏠 <b>Дома:</b> {', '.join(esc(p['name']) for p in home)}")
    else:
        lines.append("🏠 <b>Дома:</b> никого")
    if away:
        lines.append(f"🚶 <b>Нет дома:</b> {', '.join(esc(p['name']) for p in away)}")
    persons = [p for p in people if p["domain"] == "person"]
    trackers = [p for p in people if p["domain"] != "person"]
    if not persons:
        lines += [
            "",
            "<i>Сущностей <code>person</code> в Home Assistant нет — есть только трекеры "
            "устройств (MAC-адреса роутера). Уведомления о приходе и уходе по ним "
            "не приходят; включить можно переменной <code>PRESENCE_NOTIFY=1</code>.</i>",
        ]
    elif trackers:
        lines += ["", f"<i>Трекеров устройств: {len(trackers)} (уведомлений по ним нет)</i>"]
    return "\n".join(lines)


def person_text(person: dict, states: list[dict]) -> str:
    """Карточка человека."""
    lines = [f"👤 <b>{esc(person['name'])}</b>", ""]
    if is_home(person):
        lines.append("🏠 <b>Дома</b>")
    else:
        lines.append("🚶 <b>Вне дома</b>")
    lc = str(person.get("last_changed") or "")
    if lc:
        lines.append(f"🕒 Последнее изменение: {esc(lc[:16].replace('T', ' '))}")
    if person.get("source"):
        lines.append(f"📡 Источник: {esc(str(person['source']))}")
    trackers = person.get("device_trackers") or []
    if trackers:
        lines.append("")
        lines.append("<b>Устройства:</b>")
        by_id = {str(s.get("entity_id")): s for s in states}
        for tid in trackers:
            st = by_id.get(str(tid))
            if not st:
                continue
            tname = (st.get("attributes") or {}).get("friendly_name") or tid
            lines.append(f"• {esc(str(tname))} — <i>{esc(str(st.get('state', '?')))}</i>")
    return "\n".join(lines)


def change_text(old_state: str, new_state: str, name: str) -> str:
    """Текст уведомления о смене присутствия."""
    if new_state in HOME_STATES:
        return f"🏠 <b>{esc(short(name, 40))}</b> пришёл(а) домой"
    if new_state in AWAY_STATES:
        return f"🚶 <b>{esc(short(name, 40))}</b> ушёл(а) из дома"
    return f"👤 <b>{esc(short(name, 40))}</b>: {esc(old_state)} → {esc(new_state)}"


def away_for(entity_id: str, now: float, last_seen: dict[str, float]) -> str:
    """Сколько времени нет дома (по последнему зафиксированному моменту)."""
    ts = last_seen.get(entity_id)
    if ts is None:
        return "—"
    return fmt_uptime(max(0.0, now - ts))
