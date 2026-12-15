"""Проверка живости бота для Docker HEALTHCHECK и для мониторинга.

Читает state.json и сравнивает heartbeat с текущим временем:
если бот не обновлял его дольше N секунд — считаем, что он завис.

Запуск: python healthcheck.py [timeout_seconds]
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def main() -> int:
    timeout = float(sys.argv[1]) if len(sys.argv) > 1 else 180.0
    state_file = Path(os.getenv("STATE_FILE") or "state.json")
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"healthcheck: не удалось прочитать {state_file}: {e}")
        return 1
    heartbeat = data.get("heartbeat")
    try:
        beat = float(heartbeat)
    except (TypeError, ValueError):
        print("healthcheck: heartbeat отсутствует")
        return 1
    age = time.time() - beat
    if age > timeout:
        print(f"healthcheck: heartbeat устарел ({age:.0f} с > {timeout:.0f} с)")
        return 1
    print(f"healthcheck: OK (heartbeat {age:.0f} с назад)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
