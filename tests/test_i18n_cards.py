"""Тесты этапа 2: полнота i18n, английские карточки, fallback комнат.

Запуск: python -X utf8 tests/test_i18n_cards.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot import i18n
from bot.cards import binary_label, entity_text, label, threshold_text
from bot.rooms import rooms_from_suggested

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


# ── полнота словарей ──
ru = i18n.STRINGS["ru"]
en = i18n.STRINGS["en"]
check(set(ru) == set(en), f"наборы ключей совпадают: только в ru {sorted(set(ru) - set(en))}")
check(all(isinstance(v, str) and v.strip() for v in ru.values()), "все значения ru непустые")
check(all(isinstance(v, str) and v.strip() for v in en.values()), "все значения en непустые")
check(len(ru) > 120, f"ключей достаточно: {len(ru)}")

# все ключи, используемые в коде, существуют
import pathlib  # noqa: E402
import re  # noqa: E402

root = pathlib.Path(__file__).resolve().parent.parent / "bot"
used: set[str] = set()
for f in root.glob("*.py"):
    src = f.read_text(encoding="utf-8")
    used.update(re.findall(r'i18n\.t\(\s*"([\w.]+)"', src))
    used.update(re.findall(r'i18n\.t\(\s*f"([^"{]+)"', src))
missing = sorted(k for k in used if k and not k.startswith(("state.", "binary.", "climate.", "hvac.", "weather.", "vacuum.")) and k not in ru)
check(not missing, f"все используемые ключи есть: {missing}")

# ключи с подстановками — одинаковые плейсхолдеры в обоих языках
import string  # noqa: E402

fmt = string.Formatter()
bad = []
for key, ru_val in ru.items():
    en_val = en.get(key, "")
    ru_fields = {f for _, f, _, _ in fmt.parse(ru_val) if f}
    en_fields = {f for _, f, _, _ in fmt.parse(en_val) if f}
    if ru_fields != en_fields:
        bad.append((key, sorted(ru_fields), sorted(en_fields)))
check(not bad, f"плейсхолдеры совпадают: {bad[:5]}")

# ── карточка на английском ──
light = {
    "entity_id": "light.living",
    "state": "on",
    "attributes": {"friendly_name": "Living lamp", "brightness": 128},
}
text_en = entity_text(light, lang="en")
check("Brightness" in text_en and "50%" in text_en, f"английская карточка света: {text_en}")
check("Включён" not in text_en and "Яркость" not in text_en, "русских подписей не осталось")

switch = {
    "entity_id": "switch.plug",
    "state": "off",
    "attributes": {"friendly_name": "Plug"},
}
check("Off" in entity_text(switch, lang="en"), "выключенная розетка по-английски")

binary = {
    "entity_id": "binary_sensor.door",
    "state": "on",
    "attributes": {"friendly_name": "Door", "device_class": "door"},
}
check("Open" in entity_text(binary, lang="en"), "бинарный датчик по-английски")
check("Открыта" not in entity_text(binary, lang="en"), "русских подписей нет")

climate = {
    "entity_id": "climate.ac",
    "state": "heat",
    "attributes": {"friendly_name": "AC", "current_temperature": 22, "temperature": 24,
                   "hvac_action": "heating"},
}
txt = entity_text(climate, lang="en")
check("Mode" in txt and "Heat" in txt and "Target" in txt, f"климат по-английски: {txt}")
check("Режим" not in txt, "русских подписей климата нет")

media = {
    "entity_id": "media_player.tv",
    "state": "playing",
    "attributes": {"friendly_name": "TV", "volume_level": 0.3},
}
check("Playing" in entity_text(media, lang="en"), "медиаплеер по-английски")

# ── подписи состояний ──
check(label("on", "en") == "on", "состояние on по-английски")
check(label("on", "ru") == "вкл", "состояние on по-русски")
check(label("unknown", "en") == "unknown", "состояние unknown")
check(binary_label("door", True, "en") == "🚪 Open", "бинарная подпись по-английски")
check(binary_label("unknown_class", True, "en") == "🟢 Active", "запасная бинарная подпись")
check(binary_label("door", False, "ru") == "🚪 Закрыта", "бинарная подпись по-русски")

# ── пороги ──
spec = {"above": 26.0, "below": 18.0}
check("above" in threshold_text(spec, "en"), f"порог по-английски: {threshold_text(spec, 'en')}")
check("выше" in threshold_text(spec, "ru"), f"порог по-русски: {threshold_text(spec, 'ru')}")
check("not set" in threshold_text({}, "en"), "пустой порог по-английски")

# ── fallback комнат по suggested_area ──
states = [
    {"entity_id": "light.a", "state": "on",
     "attributes": {"friendly_name": "Свет кухни", "suggested_area": "Kitchen"}},
    {"entity_id": "light.b", "state": "off",
     "attributes": {"friendly_name": "Свет спальни", "suggested_area": "Bedroom"}},
    {"entity_id": "light.c", "state": "on", "attributes": {"friendly_name": "Без зоны"}},
]
rooms = rooms_from_suggested(states)
check(len(rooms) == 2, f"две группы: {[r['name'] for r in rooms]}")
check(rooms[0]["name"] == "Bedroom", "группы отсортированы по имени")
check(len(rooms[0]["items"]) == 1, "в группе одно устройство")
check(rooms_from_suggested([]) == [], "пустой список")

print(f"OK: {_checks} проверок пройдено")
