"""Мелкие визуальные помощники: экранирование, точки-статусы, бары, числа, спарклайны."""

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


SPARK_CHARS = "▁▂▃▄▅▆▇█"


def sparkline(values: object, width: int = 24) -> str:
    """Мини-график из числового ряда: ▁▂▄▆█. Пустая строка, если данных мало."""
    if not isinstance(values, (list, tuple)):
        return ""
    vals: list[float] = []
    for v in values:
        try:
            vals.append(float(str(v).replace(",", ".")))
        except (TypeError, ValueError):
            continue
    if len(vals) < 2:
        return ""
    n = len(vals)
    if n <= width:
        pts = vals
    else:
        pts = []
        step = n / width
        for i in range(width):
            a = int(i * step)
            b = max(a + 1, int((i + 1) * step))
            chunk = vals[a:b]
            pts.append(sum(chunk) / len(chunk))
    lo, hi = min(pts), max(pts)
    if hi - lo < 1e-9:
        return SPARK_CHARS[0] * len(pts)
    return "".join(SPARK_CHARS[min(7, int((p - lo) / (hi - lo) * 7.999))] for p in pts)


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
