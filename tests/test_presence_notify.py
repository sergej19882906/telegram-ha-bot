"""Тесты переключателя уведомлений о присутствии.

Запуск: python -X utf8 tests/test_presence_notify.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot.config import Config
from bot.watcher import presence_targets

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


STATES = [
    {"entity_id": "person.anna", "state": "home", "attributes": {"friendly_name": "Анна"}},
    {"entity_id": "person.boris", "state": "not_home", "attributes": {"friendly_name": "Борис"}},
    {"entity_id": "device_tracker.phone", "state": "home", "attributes": {"friendly_name": "Телефон"}},
    {"entity_id": "device_tracker.car", "state": "home", "attributes": {"friendly_name": "Машина"}},
    {"entity_id": "light.kitchen", "state": "on", "attributes": {}},
]

# ── по умолчанию выключено ──
os.environ.pop("PRESENCE_NOTIFY", None)
os.environ["TELEGRAM_BOT_TOKEN"] = "t"
cfg = Config.load()
check(cfg.presence_notify is False, "по умолчанию уведомления о присутствии выключены")

# ── включается единицей ──
os.environ["PRESENCE_NOTIFY"] = "1"
check(Config.load().presence_notify is True, "PRESENCE_NOTIFY=1 включает уведомления")
os.environ["PRESENCE_NOTIFY"] = "true"
check(Config.load().presence_notify is True, "PRESENCE_NOTIFY=true включает уведомления")
os.environ["PRESENCE_NOTIFY"] = "0"
check(Config.load().presence_notify is False, "PRESENCE_NOTIFY=0 выключает")
os.environ["PRESENCE_NOTIFY"] = ""
check(Config.load().presence_notify is False, "пустое значение — выключено")
os.environ.pop("PRESENCE_NOTIFY", None)

# ── уведомляем только по person, трекеры игнорируются ──
targets = presence_targets(STATES)
names = sorted(p["name"] for p in targets)
check(names == ["Анна", "Борис"], f"только person: {names}")
check(all(p["domain"] == "person" for p in targets), "трекеры устройств исключены")
check(presence_targets([]) == [], "пустой список")

# ── раздел «👥 Люди» продолжает показывать всех ──
from bot.presence import collect  # noqa: E402

all_people = collect(STATES)
check(len(all_people) == 4, f"в разделе видны и трекеры: {len(all_people)}")

print(f"OK: {_checks} проверок пройдено")
