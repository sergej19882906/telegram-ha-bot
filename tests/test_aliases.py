"""Тесты псевдонимов устройств и нижнего меню.

Запуск: python -X utf8 tests/test_aliases.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot import commands, nlp
from bot.aliases import build_aliases, clear_cache, match_alias, stem

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


DEVICES = [
    {"id": "dev1", "name_by_user": "Розетка рабочего стола"},
    {"id": "dev2", "aliases": ["Прихожая"]},
]
ENTITIES = [
    {"entity_id": "light.kitchen", "name": "Свет кухни", "original_name": "Light 1",
     "aliases": ["кухня"], "device_id": "dev1"},
    {"entity_id": "switch.desk", "name": "", "original_name": "Socket 2",
     "aliases": [], "device_id": "dev1"},
    {"entity_id": "light.hall", "aliases": [], "device_id": "dev2"},
    {"entity_id": "sensor.temp", "aliases": ["температура кухни"], "device_id": None},
]

aliases = build_aliases(DEVICES, ENTITIES)

# ── сборка карты ──
check("light.kitchen" in aliases, f"псевдоним сущности: {aliases}")
check("кухня" in aliases["light.kitchen"], "псевдоним из entity_registry")
check("Свет кухни" in aliases["light.kitchen"], "своё имя (name != original_name)")
check("Розетка рабочего стола" in aliases["switch.desk"], "псевдоним устройства (name_by_user)")
check("Прихожая" in aliases["light.hall"], "псевдоним устройства (aliases)")
check("температура кухни" in aliases["sensor.temp"], "псевдоним без устройства")

# ── точное и частичное совпадение ──
exact, partial = match_alias(aliases, "кухня")
check(exact == ["light.kitchen"], f"точный псевдоним: {exact}")
check(not partial, "точный совпал — частичных нет")
exact, partial = match_alias(aliases, "кухн")
check(exact == [] and "light.kitchen" in partial, f"частичное совпадение по корню: {partial}")
exact, partial = match_alias(aliases, "свет кухни")
check(exact == ["light.kitchen"], f"регистр не важен: {exact}")
exact, partial = match_alias(aliases, "чего нет")
check(exact == [] and partial == [], "нет совпадений")
exact, partial = match_alias({}, "кухня")
check(exact == [] and partial == [], "пустая карта")

# ── стеммер ──
check(stem("кухня") == stem("кухню"), "стеммер срезает окончание")
check(stem("ЛЮСТРА") == "люстр", f"стеммер в нижнем регистре: {stem('ЛЮСТРА')}")
check(stem("свет") == "свет", "короткое слово не режется")

# ── интеграция с поиском команд ──
states = [
    {"entity_id": "light.kitchen", "state": "on", "attributes": {"friendly_name": "Свет кухни 1"}},
    {"entity_id": "light.hall", "state": "off", "attributes": {"friendly_name": "Свет прихожей"}},
]
found = commands.match_entities(states, "кухня", aliases=aliases)
check(len(found) == 1 and found[0]["entity_id"] == "light.kitchen", f"псевдоним важнее имени: {found}")
found = commands.match_entities(states, "прихожая", aliases=aliases)
check(len(found) == 1 and found[0]["entity_id"] == "light.hall", f"псевдоним устройства: {found}")
found = commands.match_entities(states, "свет кухни", aliases=aliases)
check(len(found) == 1, "точное имя всё ещё работает")

# ── интеграция с естественным языком ──
parsed = nlp.parse("включи кухню")
check(parsed and parsed["intent"] == "on", f"разбор команды: {parsed}")
check(parsed["domain"] is None, "домен не угадывается — работает псевдоним")
resolved = nlp.resolve(states, parsed, aliases=aliases)
check(len(resolved) == 1 and resolved[0]["entity_id"] == "light.kitchen",
      f"псевдоним в естественном языке: {[s['entity_id'] for s in resolved]}")

# псевдоним работает, даже когда домен определён верно
parsed2 = nlp.parse("включи свет на кухне")
resolved2 = nlp.resolve(states, parsed2, aliases=aliases)
check(len(resolved2) == 1 and resolved2[0]["entity_id"] == "light.kitchen",
      f"псевдоним с уточнением: {[s['entity_id'] for s in resolved2]}")

# ── нижнее меню ──
from bot.keyboards import main_reply_kb  # noqa: E402

kb = main_reply_kb("ru")
labels = [b.text for row in kb.keyboard for b in row]
check(len(labels) == 6, f"шесть кнопок: {labels}")
check(len(set(labels)) == 6, "кнопки не повторяются")
check(any("Помощь" in t for t in labels), f"есть помощь: {labels}")
kb_en = main_reply_kb("en")
labels_en = [b.text for row in kb_en.keyboard for b in row]
check(labels_en != labels, "английские подписи отличаются")
check(any("Help" in t for t in labels_en), f"есть Help: {labels_en}")

clear_cache()

print(f"OK: {_checks} проверок пройдено")
