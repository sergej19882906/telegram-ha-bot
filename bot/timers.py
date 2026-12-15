"""Таймеры отключения: «выключить свет через 30 минут».

Таймеры живут в state.json и срабатывают по абсолютному времени, поэтому
переживают перезапуск бота: после рестарта просроченный таймер выполнится сразу.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from .storage import StateStore

log = logging.getLogger(__name__)

DEFAULT_MINUTES = (5, 15, 30, 60)

_store: StateStore | None = None
# активные таймеры: timer_id -> {"entity_id", "minutes", "at", "chats", "label"}
timers: dict[str, dict[str, Any]] = {}


def init_store(store: StateStore | None) -> None:
    """Подключить хранилище и восстановить таймеры."""
    global _store
    _store = store
    timers.clear()
    if store is None:
        return
    restored = 0
    for timer_id, spec in store.get_timers().items():
        if "at" not in spec:
            continue
        timers[timer_id] = spec
        restored += 1
    if restored:
        log.info("Восстановлено таймеров: %d", restored)


def _persist() -> None:
    if _store is None:
        return
    for timer_id, spec in list(timers.items()):
        _store.set_timer(timer_id, spec)
    for timer_id in list(_store.get_timers().keys()):
        if timer_id not in timers:
            _store.remove_timer(timer_id)
    _store.flush()


def schedule(
    entity_id: str,
    minutes: int,
    chat_id: int,
    label: str = "",
    service: str = "turn_off",
    domain: str = "",
) -> str:
    """Запланировать отключение; возвращает id таймера."""
    timer_id = uuid.uuid4().hex[:10]
    timers[timer_id] = {
        "entity_id": entity_id,
        "minutes": int(minutes),
        "at": time.time() + int(minutes) * 60,
        "chats": [int(chat_id)],
        "label": label,
        "service": service,
        "domain": domain,
    }
    _persist()
    return timer_id


def cancel(timer_id: str) -> bool:
    """Отменить таймер."""
    if timer_id not in timers:
        return False
    del timers[timer_id]
    _persist()
    return True


def for_entity(entity_id: str) -> list[dict[str, Any]]:
    """Активные таймеры по сущности."""
    return [t for t in timers.values() if t.get("entity_id") == entity_id]


def pending(now: float | None = None) -> list[tuple[str, dict[str, Any]]]:
    """Таймеры, время которых наступило."""
    ts = now if now is not None else time.time()
    return [(tid, t) for tid, t in timers.items() if float(t.get("at", 0)) <= ts]


def remaining(timer: dict[str, Any], now: float | None = None) -> int:
    """Сколько секунд осталось (не меньше нуля)."""
    ts = now if now is not None else time.time()
    return max(0, int(float(timer.get("at", 0)) - ts))


def fmt_remaining(timer: dict[str, Any], now: float | None = None) -> str:
    """Остаток времени человеческим языком."""
    secs = remaining(timer, now)
    if secs < 60:
        return "меньше минуты"
    mins = secs // 60
    if mins < 60:
        return f"{mins} мин"
    hours, mins = divmod(mins, 60)
    return f"{hours} ч {mins} мин"
