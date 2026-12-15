"""Календарь Home Assistant (/api/calendars)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from .ha import HomeAssistantClient
from .widgets import esc, short

log = logging.getLogger(__name__)

RANGES: dict[str, tuple[str, int]] = {
    "today": ("Сегодня", 0),
    "week": ("Неделя", 7),
    "month": ("Месяц", 30),
}


async def fetch_calendars(ha: HomeAssistantClient) -> list[dict[str, Any]]:
    """Список календарей HA."""
    try:
        data = await ha._request("GET", "/api/calendars", ok_404=True)  # noqa: SLF001
    except Exception as e:
        log.warning("Список календарей недоступен: %s", e)
        return []
    if not isinstance(data, list):
        return []
    return [c for c in data if isinstance(c, dict)]


async def fetch_events(
    ha: HomeAssistantClient,
    calendar_id: str,
    start: datetime,
    end: datetime,
) -> list[dict[str, Any]]:
    """События календаря за период."""
    path = (
        f"/api/calendars/{calendar_id}"
        f"?start={start.isoformat()}&end={end.isoformat()}"
    )
    try:
        data = await ha._request("GET", path, ok_404=True)  # noqa: SLF001
    except Exception as e:
        log.warning("События календаря %s недоступны: %s", calendar_id, e)
        return []
    if not isinstance(data, list):
        return []
    return [e for e in data if isinstance(e, dict)]


def _parse_dt(raw: Any) -> datetime | None:
    """Разобрать дату события и привести к локальному времени без tzinfo."""
    if not raw:
        return None
    text = str(raw).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def normalize(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Привести события к единому виду и отсортировать по времени."""
    out: list[dict[str, Any]] = []
    for e in events:
        start = _parse_dt(e.get("start"))
        end = _parse_dt(e.get("end"))
        out.append({
            "summary": str(e.get("summary") or e.get("description") or "Без названия"),
            "start": start,
            "end": end,
            "all_day": bool(e.get("all_day")),
            "location": str(e.get("location") or ""),
            "description": str(e.get("description") or ""),
        })
    out.sort(key=lambda x: (x["start"] is None, x["start"] or datetime.max))
    return out


def calendar_text(
    events_by_calendar: dict[str, list[dict[str, Any]]],
    range_key: str,
    now: datetime | None = None,
) -> str:
    """Текст карточки календаря."""
    title, _days = RANGES.get(range_key, RANGES["today"])
    lines = [f"📅 <b>Календарь</b> · {title}", ""]
    if not events_by_calendar:
        lines.append("<i>В Home Assistant нет календарей</i>")
        lines.append("")
        lines.append("<i>Добавьте календарь в HA: Настройки → Панели → Журнал событий → Календари.</i>")
        return "\n".join(lines)

    total = sum(len(v) for v in events_by_calendar.values())
    if total == 0:
        lines.append("<i>В выбранном периоде событий нет.</i>")
        return "\n".join(lines)

    last_day = None
    for cal_name, events in events_by_calendar.items():
        if not events:
            continue
        lines.append(f"<b>{esc(cal_name)}</b>")
        for e in events:
            day = e["start"].strftime("%d.%m") if e["start"] else "—"
            if day != last_day:
                lines.append(f"<i>{day}</i>")
                last_day = day
            if e["all_day"]:
                time_txt = "весь день"
            elif e["start"]:
                time_txt = e["start"].strftime("%H:%M")
                if e["end"]:
                    time_txt += f"–{e['end'].strftime('%H:%M')}"
            else:
                time_txt = "—"
            extra = f" — {esc(short(e['location'], 24))}" if e.get("location") else ""
            lines.append(f"• {esc(time_txt)} <b>{esc(short(e['summary'], 40))}</b>{extra}")
        lines.append("")
    lines.append(f"<i>Событий: {total}</i>")
    return "\n".join(lines)


def period(range_key: str, now: datetime | None = None) -> tuple[datetime, datetime]:
    """Период для выбранного диапазона."""
    moment = now or datetime.now()
    _, days = RANGES.get(range_key, RANGES["today"])
    start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=days + 1)
