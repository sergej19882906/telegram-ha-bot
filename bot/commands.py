"""Команды с аргументами: /on /off /toggle /set /state /room /scene /timer /timers /alloff /help.

Общие помощники разбора имён устройств живут здесь, чтобы и команды,
и естественный язык использовали одну логику поиска.
"""

from __future__ import annotations

from .aliases import match_alias
from .icons import icon
from .widgets import dot, esc, fmt_num, short


def match_entities(
    states: list[dict],
    query: str,
    domains: tuple[str, ...] | None = None,
    aliases: dict[str, list[str]] | None = None,
) -> list[dict]:
    """Найти сущности по имени, entity_id или псевдониму.

    Приоритет: точный псевдоним → точное имя → подстрока имени → подстрока псевдонима.
    """
    q = query.strip().lower()
    candidates = [
        s for s in states
        if not domains or str(s.get("entity_id", "")).split(".", 1)[0] in domains
    ]
    if not q:
        return candidates
    by_id = {str(s.get("entity_id")): s for s in candidates}

    a_exact: list[dict] = []
    a_partial: list[dict] = []
    if aliases:
        exact_ids, partial_ids = match_alias(aliases, q)
        a_exact = [by_id[e] for e in exact_ids if e in by_id]
        a_partial = [by_id[e] for e in partial_ids if e in by_id]

    exact: list[dict] = []
    partial: list[dict] = []
    for s in candidates:
        attrs = s.get("attributes") or {}
        name = str(attrs.get("friendly_name") or "").lower()
        eid = str(s.get("entity_id", "")).lower()
        if name == q or eid == q:
            exact.append(s)
        elif q in name or q in eid:
            partial.append(s)

    if a_exact:
        return a_exact
    if exact:
        return exact
    if partial:
        return partial
    return a_partial


def entity_label(state: dict) -> str:
    """Короткая подпись устройства."""
    attrs = state.get("attributes") or {}
    eid = str(state.get("entity_id", ""))
    name = attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").capitalize()
    return short(str(name), 32)


def state_line(state: dict) -> str:
    """Строка состояния устройства для списка."""
    attrs = state.get("attributes") or {}
    st = str(state.get("state", "unknown"))
    unit = str(attrs.get("unit") or "")
    value = f"{st}{(' ' + unit) if unit else ''}"
    return f"{icon(state)} {esc(entity_label(state))} — {esc(value)} {dot(st)}"


def parse_set_arg(arg: str) -> tuple[str, float] | None:
    """Разобрать значение /set: проценты или температура."""
    raw = arg.strip().replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        return None
    return "pct" if 0 <= value <= 100 and "%" in arg else "value", value


def parse_number(text: str) -> float | None:
    """Число из строки (с поддержкой запятой)."""
    try:
        return float(text.strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def domain_of(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


def device_state_text(state: dict) -> str:
    """Состояние устройства словами (для ответа на команду)."""
    st = str(state.get("state", "unknown"))
    attrs = state.get("attributes") or {}
    unit = str(attrs.get("unit") or "")
    if st in ("on", "off", "open", "closed", "locked", "unlocked", "home", "not_home"):
        return st
    return f"{st}{(' ' + unit) if unit else ''}"


def summarize(states: list[dict], limit: int = 20) -> list[str]:
    """Сводка состояний для /state."""
    lines = [state_line(s) for s in states[:limit]]
    if len(states) > limit:
        lines.append(f"<i>…и ещё {len(states) - limit}</i>")
    return lines


def format_temp(value: float) -> str:
    return fmt_num(value, "°")
