"""Журнал событий Home Assistant (/api/logbook)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from .ha import HomeAssistantClient
from .widgets import esc, short

log = logging.getLogger(__name__)

# фильтры журнала: ключ → (подпись, домены, классы бинарных датчиков)
FILTERS: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "all": ("Все", (), ()),
    "doors": ("🚪 Двери", ("binary_sensor", "cover"),
              ("door", "garage_door", "opening", "window")),
    "motion": ("🏃 Движение", ("binary_sensor",),
               ("motion", "occupancy", "presence", "moving")),
    "light": ("💡 Свет", ("light",), ()),
    "security": ("🔐 Безопасность", ("lock", "alarm_control_panel", "binary_sensor"),
                 ("smoke", "gas", "carbon_monoxide", "moisture", "safety", "tamper", "problem")),
    "climate": ("🌡 Климат", ("climate",), ()),
}

PAGE_SIZE = 8


async def fetch(
    ha: HomeAssistantClient,
    hours: int = 24,
    entity: str | None = None,
) -> list[dict[str, Any]]:
    """События за последние N часов."""
    start = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
    path = f"/api/logbook/{start}"
    if entity:
        path += f"?entity={entity}"
    try:
        data = await ha._request("GET", path, ok_404=True)  # noqa: SLF001 — внутренний API-вызов
    except Exception as e:
        log.warning("Журнал недоступен: %s", e)
        return []
    if not isinstance(data, list):
        return []
    rows = [e for e in data if isinstance(e, dict)]
    rows.reverse()  # HA отдаёт от новых к старым
    return rows


def filter_events(
    rows: list[dict],
    key: str,
    classes: dict[str, str] | None = None,
) -> list[dict]:
    """Отфильтровать события по ключу фильтра.

    classes — карта entity_id → device_class для бинарных датчиков
    (берётся из /api/states), чтобы «двери» и «движение» не пересекались.
    """
    spec = FILTERS.get(key)
    if not spec or not spec[1]:
        return rows
    domains, wanted_classes = spec[1], spec[2]
    out = []
    for r in rows:
        eid = str(r.get("entity_id", ""))
        domain = eid.split(".", 1)[0] if "." in eid else ""
        if domain not in domains:
            continue
        if domain == "binary_sensor" and wanted_classes:
            dc = (classes or {}).get(eid)
            if dc is not None and dc not in wanted_classes:
                continue
        out.append(r)
    return out


def _when(raw: Any) -> str:
    text = str(raw or "")
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%d.%m %H:%M")
    except ValueError:
        return text[:16].replace("T", " ")


def _event_icon(row: dict) -> str:
    eid = str(row.get("entity_id", ""))
    state = str(row.get("state", ""))
    domain = eid.split(".", 1)[0] if "." in eid else ""
    if domain == "binary_sensor":
        return "🚪" if state == "on" else "🚪"
    if domain == "cover":
        return "🪟"
    if domain == "light":
        return "💡"
    if domain == "lock":
        return "🔒"
    if domain == "climate":
        return "🌡"
    return "•"


def logbook_text(rows: list[dict], key: str, page: int = 1) -> str:
    """Текст карточки журнала."""
    title = FILTERS.get(key, FILTERS["all"])[0]
    pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(1, page), pages)
    chunk = rows[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]

    lines = [f"📜 <b>Журнал событий</b> · {title}", ""]
    if not chunk:
        lines.append("<i>За последние сутки событий не найдено.</i>")
        return "\n".join(lines)
    for r in chunk:
        name = short(r.get("name") or r.get("entity_id", "—"), 30)
        state = r.get("state")
        state_txt = f" → {esc(state)}" if state else ""
        lines.append(f"{_event_icon(r)} <b>{esc(name)}</b>{state_txt}")
        lines.append(f"<i>{esc(_when(r.get('when')))}</i>")
    lines.append("")
    lines.append(f"<i>Событий: {len(rows)} · стр. {page}/{pages}</i>")
    return "\n".join(lines)


async def summary(ha: HomeAssistantClient, hours: int = 24) -> dict[str, Any]:
    """События журнала для веб-панели (без Telegram-текста)."""
    rows = await fetch(ha, hours=hours)
    events = [
        {
            "when": str(r.get("when", "")),
            "name": str(r.get("name") or r.get("entity_id", "")),
            "entity_id": str(r.get("entity_id", "")),
            "state": str(r.get("state") or ""),
            "domain": str(r.get("entity_id", "")).split(".", 1)[0],
        }
        for r in rows
    ]
    return {"events": events, "total": len(events), "hours": hours}
