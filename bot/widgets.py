"""Мелкие визуальные помощники: экранирование, точки-статусы, бары, числа."""

from __future__ import annotations

import html


def esc(text: object) -> str:
    """Экранирование для HTML parse mode."""
    return html.escape(str(text), quote=False)


_GREEN = {
    "on", "open", "unlocked", "playing", "cleaning", "home",
    "heat", "cool", "auto", "heat_cool", "dry", "fan_only",
    "heating", "cooling", "drying",
}
_WHITE = {
    "off", "closed", "locked", "idle", "standby", "docked", "paused",
    "disarmed", "returning", "locking", "unlocking", "opening", "closing",
    "arming", "disarming", "buffering",
}
_RED = {"triggered", "problem", "error"}
_WARN = {"unavailable", "unknown"}


def dot(state: str) -> str:
    """Цветная точка состояния: 🟢 включено, ⚪ выключено, 🟠 недоступно."""
    if state in _GREEN:
        return "🟢"
    if state in _RED:
        return "🔴"
    if state in _WARN:
        return "🟠"
    return "⚪"


def bar(value: object, vmin: float, vmax: float, width: int = 10) -> str:
    """Текстовый прогресс-бар ▰▰▰▰▱▱▱."""
    try:
        v = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return ""
    v = min(max(v, vmin), vmax)
    if vmax <= vmin:
        return "▱" * width
    filled = round((v - vmin) / (vmax - vmin) * width)
    return "▰" * filled + "▱" * (width - filled)


def fmt_num(value: object, suffix: str = "") -> str:
    """21.0 → «21», 21.5 → «21.5», мусор → «—»."""
    try:
        f = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return "—"
    if f == int(f):
        return f"{int(f)}{suffix}"
    return f"{f:.1f}".rstrip("0").rstrip(".") + suffix


def short(text: object, limit: int = 30) -> str:
    """Обрезка длинных названий для кнопок."""
    s = str(text)
    if len(s) <= limit:
        return s
    return s[: max(1, limit - 1)].rstrip() + "…"


def fmt_uptime(seconds: float) -> str:
    s = int(seconds)
    hours, s = divmod(s, 3600)
    minutes, _ = divmod(s, 60)
    if hours:
        return f"{hours} ч {minutes} мин"
    if minutes:
        return f"{minutes} мин"
    return f"{s} сек"
