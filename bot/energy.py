"""Энергия: текущее потребление и расход за сутки.

Источники:
  * /api/states — мгновенная мощность (device_class=power) и счётчики (energy);
  * /api/history/statistics/period — суммы за период и почасовой ряд для спарклайна.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from .ha import HomeAssistantClient
from .widgets import bar, fmt_num, sparkline

log = logging.getLogger(__name__)


def _num(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def collect(states: list[dict]) -> tuple[list[dict], list[dict]]:
    """Разделить датчики на счётчики энергии и датчики мощности."""
    energy: list[dict] = []
    power: list[dict] = []
    for s in states:
        attrs = s.get("attributes") or {}
        dc = attrs.get("device_class")
        if dc == "energy":
            energy.append(s)
        elif dc == "power":
            power.append(s)
    return energy, power


def current_power(power_sensors: list[dict]) -> tuple[float, list[dict]]:
    """Суммарная мощность (Вт) и список потребителей по убыванию."""
    rows: list[dict] = []
    total = 0.0
    for s in power_sensors:
        v = _num(s.get("state"))
        if v is None:
            continue
        unit = (s.get("attributes") or {}).get("unit") or "Вт"
        rows.append({"state": s, "value": v, "unit": unit})
        total += v
    rows.sort(key=lambda r: r["value"], reverse=True)
    return total, rows


async def statistics(
    ha: HomeAssistantClient,
    entity_ids: list[str],
    hours: int = 24,
) -> list[dict]:
    """Почасовые buckets статистики по перечисленным сущностям."""
    if not entity_ids:
        return []
    start = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
    query = "&".join(f"filter_entity_id={eid}" for eid in entity_ids)
    path = f"/api/history/statistics/period/{start}?period=hour&{query}"
    try:
        data = await ha._request("GET", path, ok_404=True)  # noqa: SLF001 — внутренний API-вызов
    except Exception as e:
        log.warning("Статистика недоступна: %s", e)
        return []
    return data if isinstance(data, list) else []


def _bucket_value(bucket: dict, field: str = "mean") -> float:
    """Сумма одного поля bucket по всем сущностям."""
    total = 0.0
    for stat in bucket.values():
        if not isinstance(stat, dict):
            continue
        v = stat.get(field)
        if v is None:
            continue
        try:
            total += float(v)
        except (TypeError, ValueError):
            continue
    return total


def daily_consumption(energy_sensors: list[dict], stats: list[dict]) -> float:
    """Расход за сутки, кВт·ч (по счётчикам total_increasing)."""
    if not energy_sensors or not stats:
        return 0.0
    wanted = {s.get("entity_id") for s in energy_sensors}
    per_entity: dict[str, float] = {}
    for bucket in stats:
        for eid, stat in bucket.items():
            if eid not in wanted or not isinstance(stat, dict):
                continue
            v = stat.get("sum")
            if v is None:
                continue
            try:
                per_entity[eid] = max(per_entity.get(eid, 0.0), float(v))
            except (TypeError, ValueError):
                continue
    return sum(per_entity.values())


def power_series(power_sensors: list[dict], stats: list[dict]) -> list[float]:
    """Почасовой ряд суммарной мощности — для спарклайна."""
    if not power_sensors or not stats:
        return []
    wanted = {s.get("entity_id") for s in power_sensors}
    series: list[float] = []
    for bucket in stats:
        total = 0.0
        found = False
        for eid, stat in bucket.items():
            if eid not in wanted or not isinstance(stat, dict):
                continue
            v = stat.get("mean")
            if v is None:
                continue
            try:
                total += float(v)
                found = True
            except (TypeError, ValueError):
                continue
        if found:
            series.append(total)
    return series


async def summary(ha: HomeAssistantClient) -> dict[str, Any]:
    """Сводка по энергии для веб-панели (без Telegram-текста)."""
    states = await ha.states()
    energy_sensors, power_sensors = collect(states)
    ids = [
        str(s["entity_id"]) for s in (energy_sensors + power_sensors) if s.get("entity_id")
    ]
    stats = await statistics(ha, ids, hours=24)
    total, rows = current_power(power_sensors)
    kwh = daily_consumption(energy_sensors, stats)
    series = power_series(power_sensors, stats)
    consumers = [
        {
            "entity_id": r["state"].get("entity_id"),
            "name": (r["state"].get("attributes") or {}).get("friendly_name")
            or r["state"].get("entity_id"),
            "value": round(r["value"], 1),
            "unit": r["unit"],
        }
        for r in rows[:10]
    ]
    return {
        "power_w": round(total, 1),
        "today_kwh": round(kwh, 2),
        "series": [round(v, 1) for v in series],
        "consumers": consumers,
        "has_power_sensors": bool(power_sensors),
        "has_energy_sensors": bool(energy_sensors),
    }


def energy_text(
    states: list[dict],
    stats: list[dict],
) -> str:
    """Текст карточки энергии."""
    """Текст карточки энергии."""
    energy_sensors, power_sensors = collect(states)
    total, rows = current_power(power_sensors)
    kwh = daily_consumption(energy_sensors, stats)
    series = power_series(power_sensors, stats)

    lines = ["⚡ <b>Энергия</b>", ""]
    if total:
        lines.append(f"🔌 Сейчас: <b>{fmt_num(total)} Вт</b>")
    elif power_sensors:
        lines.append("🔌 Сейчас: <b>0 Вт</b>")
    else:
        lines.append("🔌 <i>Нет датчиков мощности</i>")

    if kwh:
        lines.append(f"🔋 За сутки: <b>{fmt_num(kwh, ' кВт·ч')}</b>")
    if series and len(series) >= 2:
        sp = sparkline(series)
        if sp:
            lines.append(f"📈 24 ч: <code>{sp}</code>")
            lines.append(f"<i>пик {fmt_num(max(series))} Вт · минимум {fmt_num(min(series))} Вт</i>")

    if rows:
        lines += ["", "<b>Потребители сейчас:</b>"]
        peak = max(r["value"] for r in rows) or 1.0
        for r in rows[:8]:
            name = (r["state"].get("attributes") or {}).get("friendly_name") or r["state"].get("entity_id")
            lines.append(
                f"• {bar(r['value'], 0, peak, 8)} <b>{fmt_num(r['value'])}</b> {r['unit']} — {name}"
            )
    elif not energy_sensors:
        lines += ["", "<i>Добавьте в Home Assistant датчики мощности или энергии,</i>",
                  "<i>чтобы видеть статистику потребления.</i>"]
    return "\n".join(lines)
