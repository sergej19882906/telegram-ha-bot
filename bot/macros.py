"""Пользовательские макросы: «Доброй ночи» одной кнопкой.

Макросы описываются в macros.json рядом с .env (образец — macros.json.example):

    {
      "macros": [
        {
          "name": "Доброй ночи",
          "icon": "🌙",
          "steps": [
            {"domain": "light", "service": "turn_off"},
            {"domain": "lock", "service": "lock"},
            {"domain": "climate", "service": "set_temperature",
             "entity_id": "climate.ac", "temperature": 22}
          ]
        }
      ]
    }

Шаг без entity_id применяется ко всем сущностям домена.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from .widgets import esc

log = logging.getLogger(__name__)


def load(path: str | Path) -> list[dict[str, Any]]:
    """Прочитать макросы из файла (нет/битый файл — пусто)."""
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
        log.warning("Файл макросов %s повреждён (%s) — игнорируем", p, e)
        return []
    items = data.get("macros") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        steps = item.get("steps")
        if not name or not isinstance(steps, list) or not steps:
            continue
        clean_steps = [s for s in steps if isinstance(s, dict) and s.get("domain") and s.get("service")]
        if not clean_steps:
            continue
        out.append({
            "name": name,
            "icon": str(item.get("icon") or "⭐"),
            "steps": clean_steps,
            "confirm": bool(item.get("confirm", True)),
        })
    return out


def find(macros: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    """Найти макрос по имени (без учёта регистра)."""
    target = name.strip().lower()
    for m in macros:
        if m["name"].lower() == target:
            return m
    return None


def step_text(step: dict[str, Any]) -> str:
    """Человекочитаемое описание шага."""
    domain = str(step.get("domain", ""))
    service = str(step.get("service", ""))
    entity = step.get("entity_id")
    action = {
        "turn_off": "выключить",
        "turn_on": "включить",
        "lock": "запереть",
        "unlock": "открыть",
        "set_temperature": "температура",
        "toggle": "переключить",
        "open_cover": "открыть",
        "close_cover": "закрыть",
        "trigger": "запустить",
    }.get(service, service)
    if entity:
        return f"{action}: {entity}"
    return f"{action}: все «{domain}»"


def describe(macro: dict[str, Any]) -> str:
    """Описание макроса для карточки подтверждения."""
    lines = [f"{macro['icon']} <b>{esc(macro['name'])}</b>", "", "<b>Что будет сделано:</b>"]
    for step in macro["steps"]:
        lines.append(f"• {esc(step_text(step))}")
    return "\n".join(lines)


def summary(macro: dict[str, Any]) -> str:
    """Краткая строка со списком шагов."""
    return ", ".join(step_text(s) for s in macro["steps"])


def macros_text(macros: list[dict[str, Any]]) -> str:
    """Текст раздела макросов."""
    lines = ["⭐ <b>Макросы</b>", ""]
    if not macros:
        lines.append("<i>Макросы не заданы.</i>")
        lines.append("")
        lines.append("Опишите их в файле <code>macros.json</code> рядом с .env —")
        lines.append("образец есть в <code>macros.json.example</code>.")
        return "\n".join(lines)
    for m in macros:
        lines.append(f"{m['icon']} <b>{esc(m['name'])}</b>")
        lines.append(f"<i>{esc(summary(m))}</i>")
        lines.append("")
    return "\n".join(lines)


def collect_targets(states: list[dict], domain: str) -> list[str]:
    """Сущности домена для шага без явного entity_id."""
    return [
        str(s.get("entity_id")) for s in states
        if str(s.get("entity_id", "")).startswith(domain + ".") and s.get("state") not in ("unavailable", "unknown")
    ]


async def run_step(ha: Any, step: dict[str, Any], states: list[dict]) -> tuple[str, bool]:
    """Выполнить шаг макроса. Возвращает (описание, успех)."""
    domain = str(step.get("domain", ""))
    service = str(step.get("service", ""))
    entity = step.get("entity_id")
    data = {k: v for k, v in step.items() if k not in ("domain", "service", "entity_id")}
    if not entity:
        entity = collect_targets(states, domain)
        if not entity:
            return step_text(step), False
    try:
        await ha.call_service(domain, service, entity_id=entity, **data)
    except Exception as e:  # noqa: BLE001 — шаг не должен ронять весь макрос
        log.warning("Шаг макроса %s.%s не выполнен: %s", domain, service, e)
        return step_text(step), False
    return step_text(step), True


async def run_macro(ha: Any, macro: dict[str, Any], states: list[dict]) -> list[tuple[str, bool]]:
    """Выполнить макрос целиком. Возвращает список (шаг, успех)."""
    results: list[tuple[str, bool]] = []
    for step in macro["steps"]:
        results.append(await run_step(ha, step, states))
    return results


def format_result(macro: dict[str, Any], results: list[tuple[str, bool]]) -> str:
    """Итог выполнения макроса."""
    ok = sum(1 for _, good in results if good)
    lines = [f"{macro['icon']} <b>{esc(macro['name'])}</b>", ""]
    for text, good in results:
        mark = "✅" if good else "⚠️"
        lines.append(f"{mark} {esc(text)}")
    lines += ["", f"<i>Выполнено шагов: {ok} из {len(results)}</i>"]
    return "\n".join(lines)
