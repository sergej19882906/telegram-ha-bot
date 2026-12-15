"""Расписание: cron-задачи, которые бот выполняет сам.

Формат schedules.json рядом с .env (образец — schedules.json.example):

    {
      "schedules": [
        {
          "name": "Свет в кухне утром",
          "cron": "0 7 * * 1-5",
          "steps": [{"domain": "light", "service": "turn_on", "entity_id": "light.kitchen"}],
          "notify": true
        }
      ]
    }

Поддерживается стандартная 5-полевая запись cron: минуты часы день месяц день-недели.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .widgets import esc

log = logging.getLogger(__name__)

FIELDS = (
    ("minute", 0, 59),
    ("hour", 0, 23),
    ("day", 1, 31),
    ("month", 1, 12),
    ("weekday", 0, 6),
)

WEEKDAY_NAMES = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
MONTH_NAMES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def parse_field(spec: str, low: int, high: int, names: dict[str, int] | None = None) -> set[int]:
    """Разобрать одно поле cron: *, */N, a-b, a-b/N, список."""
    values: set[int] = set()
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        step = 1
        if "/" in chunk:
            chunk, step_s = chunk.split("/", 1)
            try:
                step = int(step_s)
            except ValueError:
                continue
            if step <= 0:
                continue
        start: int | None
        end: int | None
        if chunk == "*":
            start, end = low, high
        elif "-" in chunk.lstrip("-"):
            a, _, b = chunk.partition("-")
            start = _num(a, names)
            end = _num(b, names)
            if start is None or end is None:
                continue
        else:
            start = _num(chunk, names)
            if start is None:
                continue
            end = start if "/" not in chunk else high
        if start is None or end is None:
            continue
        if start > end:
            continue
        values.update(range(start, end + 1, step))
    return {v for v in values if low <= v <= high}


def _num(text: str, names: dict[str, int] | None) -> int | None:
    text = text.strip().lower()
    if names and text in names:
        return names[text]
    try:
        return int(text)
    except ValueError:
        return None


class CronSpec:
    """Разобранное cron-выражение."""

    def __init__(self, expression: str) -> None:
        self.expression = expression.strip()
        parts = self.expression.split()
        if len(parts) != 5:
            raise ValueError(f"Нужно 5 полей cron, получено {len(parts)}: {expression!r}")
        self.minutes = parse_field(parts[0], 0, 59)
        self.hours = parse_field(parts[1], 0, 23)
        self.days = parse_field(parts[2], 1, 31)
        self.months = parse_field(parts[3], 1, 12, MONTH_NAMES)
        self.weekdays = parse_field(parts[4], 0, 6, WEEKDAY_NAMES)
        # cron: 0 и 7 — это воскресенье
        if 7 in self.weekdays:
            self.weekdays.add(0)
        if not (self.minutes and self.hours and self.days and self.months and self.weekdays):
            raise ValueError(f"Пустое поле в cron-выражении: {expression!r}")

    def matches(self, moment: datetime) -> bool:
        """Подходит ли момент под расписание (стандартная семантика cron)."""
        if moment.minute not in self.minutes:
            return False
        if moment.hour not in self.hours:
            return False
        if moment.month not in self.months:
            return False
        # день недели: 0 = понедельник в datetime, в cron 0 = воскресенье
        cron_dow = (moment.weekday() + 1) % 7
        day_ok = moment.day in self.days
        dow_ok = cron_dow in self.weekdays
        dom_restricted = self.days != set(range(1, 32))
        dow_restricted = self.weekdays != set(range(7))
        if dom_restricted and dow_restricted:
            # оба поля ограничены — срабатывает по любому из них
            return day_ok or dow_ok
        # одно из полей «*» — работает второе
        return day_ok and dow_ok

    def next_run(self, after: datetime) -> datetime | None:
        """Следующее срабатывание после указанного момента."""
        moment = (after + timedelta(minutes=1)).replace(second=0, microsecond=0)
        for _ in range(366 * 24 * 60):
            if self.matches(moment):
                return moment
            moment += timedelta(minutes=1)
        return None

    def describe(self) -> str:
        """Человекочитаемое описание расписания."""
        minute = "каждую минуту" if self.minutes == set(range(60)) else f"в {_mins(self.minutes)} мин"
        hour = "каждый час" if self.hours == set(range(24)) else f"в {_hours(self.hours)}"
        dow = ""
        if self.weekdays == set(range(7)):
            dow = " ежедневно"
        elif self.weekdays == {0, 1, 2, 3, 4}:
            dow = " по будням"
        elif self.weekdays == {5, 6}:
            dow = " по выходным"
        return f"{minute} {hour}{dow}"


def _mins(values: set[int]) -> str:
    if len(values) == 1:
        return str(next(iter(values)))
    return "минуты " + ",".join(str(v) for v in sorted(values))


def _hours(values: set[int]) -> str:
    if len(values) == 1:
        return f"{next(iter(values)):02d}:00"
    return "часы " + ",".join(f"{v:02d}:00" for v in sorted(values))


def load(path: str | Path) -> list[dict[str, Any]]:
    """Прочитать расписание из файла."""
    p = Path(path)
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as e:
        log.warning("Не удалось прочитать %s: %s", p, e)
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        log.warning("Файл расписания %s повреждён (%s) — игнорируем", p, e)
        return []
    items = data.get("schedules") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        steps = item.get("steps")
        if not isinstance(steps, list) or not steps:
            continue
        try:
            cron = CronSpec(str(item.get("cron", "")))
        except ValueError as e:
            log.warning("Некорректное расписание %r: %s", item.get("cron"), e)
            continue
        out.append({
            "name": str(item.get("name") or "Без названия"),
            "icon": str(item.get("icon") or "🕐"),
            "cron": cron,
            "steps": [s for s in steps if isinstance(s, dict) and s.get("domain") and s.get("service")],
            "notify": bool(item.get("notify", True)),
        })
    return out


def schedules_text(schedules: list[dict[str, Any]], now: datetime | None = None) -> str:
    """Текст раздела расписания."""
    moment = now or datetime.now()
    lines = ["🕐 <b>Расписание</b>", ""]
    if not schedules:
        lines.append("<i>Задачи не заданы.</i>")
        lines.append("")
        lines.append("Опишите их в файле <code>schedules.json</code> рядом с .env —")
        lines.append("образец есть в <code>schedules.json.example</code>.")
        return "\n".join(lines)
    for s in schedules:
        nxt = s["cron"].next_run(moment)
        lines.append(f"{s['icon']} <b>{esc(s['name'])}</b>")
        lines.append(f"<i>{esc(s['cron'].describe())} · {esc(s['cron'].expression)}</i>")
        if nxt:
            lines.append(f"📅 Ближайший запуск: <b>{nxt.strftime('%d.%m %H:%M')}</b>")
        steps = ", ".join(str(st.get("service")) for st in s["steps"])
        lines.append(f"<i>{esc(steps)}</i>")
        lines.append("")
    return "\n".join(lines)
