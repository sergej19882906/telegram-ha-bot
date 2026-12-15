"""Повторяемые вызовы Home Assistant с дедлайном и задержкой.

Идемпотентные операции (включение, выключение, изменение яркости) можно
повторять при временной ошибке; неидемпотентные — нет.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

log = logging.getLogger(__name__)

T = TypeVar("T")

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class RetryError(Exception):
    """Все попытки исчерпаны."""


async def with_retry(
    func: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    delay: float = 0.7,
    backoff: float = 1.8,
    retry_on: tuple[type[BaseException], ...] = (OSError, TimeoutError),
) -> T:
    """Выполнить func с повторами при временных ошибках."""
    last: BaseException | None = None
    wait = delay
    for attempt in range(1, attempts + 1):
        try:
            return await func()
        except retry_on as e:
            last = e
            if attempt >= attempts:
                break
            log.warning("Повтор %d/%d после ошибки %s", attempt, attempts, e)
            await asyncio.sleep(wait)
            wait *= backoff
    raise RetryError(f"Не удалось выполнить запрос за {attempts} попыток: {last}") from last


def dedupe_key(text: str) -> str:
    """Ключ для подавления повторяющихся ошибок в фоновом цикле."""
    return text.strip()[:200]
