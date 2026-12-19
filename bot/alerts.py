"""Пороговые алерты: «температура выше 26°», «протечка», реакция на событие.

Пороги задаются двумя способами:
  * кнопками в карточке датчика (готовые пресеты по device_class);
  * файлом alerts.json рядом с .env — для нестандартных значений и реакций.

Пример alerts.json:
    {
      "sensor.living_room_temp": {"above": 26, "below": 18, "label": "В гостиной"},
      "switch.water_pump": {"action": {"domain": "switch", "service": "turn_off",
                                        "entity_id": "switch.water_pump"}}
    }
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from . import i18n
from .widgets import fmt_num

log = logging.getLogger(__name__)

# Готовые пороги по device_class: (подпись, above, below)
PRESETS: dict[str, tuple[str, float | None, float | None]] = {
    "temperature": ("🌡 Температура", 26.0, 18.0),
    "humidity": ("💧 Влажность", 70.0, 30.0),
    "battery": ("🔋 Батарея", None, 20.0),
    "power": ("⚡ Мощность", 2000.0, None),
    "illuminance": ("☀️ Освещённость", 1500.0, None),
    "carbon_dioxide": ("🌬 CO₂", 1200.0, None),
}

# Домены, где «on» — всегда тревожное событие
CRITICAL_BINARY_CLASSES = {
    "moisture", "gas", "smoke", "carbon_monoxide", "safety", "tamper",
}

CRITICAL_LABELS: dict[str, str] = {
    "moisture": "💧 Протечка!",
    "gas": "☠️ Утечка газа!",
    "smoke": "🚨 Задымление!",
    "carbon_monoxide": "☠️ Угарный газ!",
    "safety": "⚠️ Опасность!",
    "tamper": "🔧 Попытка вскрытия!",
}


def presets_for(device_class: str | None) -> list[tuple[str, float | None, float | None]]:
    """Пресеты порогов для карточки датчика."""
    if not device_class:
        return []
    if device_class in PRESETS:
        title, above, below = PRESETS[device_class]
        return [(title, above, below)]
    return []


def load_file(path: str | Path) -> dict[str, dict[str, Any]]:
    """Прочитать alerts.json (нет файла или битый — пустые настройки)."""
    p = Path(path)
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as e:
        log.warning("Не удалось прочитать %s: %s", p, e)
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        log.warning("Файл %s повреждён (%s) — игнорируем", p, e)
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def is_critical(state: dict) -> bool:
    """Критический бинарный датчик (протечка, дым, газ)."""
    if state.get("entity_id", "").split(".", 1)[0] != "binary_sensor":
        return False
    dc = (state.get("attributes") or {}).get("device_class")
    return dc in CRITICAL_BINARY_CLASSES


def critical_text(state: dict) -> str:
    """Текст тревожного уведомления."""
    dc = (state.get("attributes") or {}).get("device_class")
    name = (state.get("attributes") or {}).get("friendly_name") or state.get("entity_id", "")
    label = CRITICAL_LABELS.get(dc or "", "⚠️ Тревога!")
    return f"{label}\n<b>{name}</b>"


def threshold_text(spec: dict[str, Any], lang: str = "ru") -> str:
    """Человекочитаемое описание порога."""
    parts: list[str] = []
    if spec.get("above") is not None:
        parts.append(f"{i18n.t('card.above', lang)} {fmt_num(spec['above'])}")
    if spec.get("below") is not None:
        parts.append(f"{i18n.t('card.below', lang)} {fmt_num(spec['below'])}")
    return ", ".join(parts) if parts else i18n.t("card.not_set", lang)


def margin(value: float) -> float:
    """Гистерезис, чтобы порог не «дребезжал» на границе."""
    return max(0.5, abs(value) * 0.02)


def check_numeric(
    value: float,
    spec: dict[str, Any],
    breached: bool | None,
) -> bool | None:
    """Проверить число против порога.

    Возвращает True, если порог нарушен (и раньше не был нарушен),
    False — если значение вернулось в норму, None — без изменений.
    """
    above = spec.get("above")
    below = spec.get("below")
    over = above is not None and value > float(above)
    under = below is not None and value < float(below)
    now = over or under
    if breached is None:
        return now
    if now and not breached:
        return True
    if breached and not now:
        return False
    # внутри «зоны» порога: перевооружение при явном возврате за границу
    if breached and over and above is not None and value <= float(above) - margin(float(above)):
        return False
    if breached and under and below is not None and value >= float(below) + margin(float(below)):
        return False
    return None


def describe_breach(value: float, spec: dict[str, Any]) -> str:
    """Что именно нарушено."""
    above = spec.get("above")
    below = spec.get("below")
    if above is not None and value > float(above):
        return f"выше порога {fmt_num(above)}"
    if below is not None and value < float(below):
        return f"ниже порога {fmt_num(below)}"
    return "порог нарушен"
