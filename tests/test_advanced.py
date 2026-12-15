"""Тесты блока 5–10: присутствие, макросы, роли, расписание, NLP, календарь.

Запуск: python -X utf8 tests/test_advanced.py
"""

import asyncio
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot import calendar, macros, nlp, presence, schedules
from bot.config import _parse_ids

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


class FakeHA:
    def __init__(self, states=None):
        self._states = states or {}
        self.calls = []

    async def state(self, entity_id):
        return self._states.get(entity_id)

    async def states(self):
        return list(self._states.values())

    async def call_service(self, domain, service, entity_id=None, **data):
        self.calls.append((domain, service, entity_id, data))
        return []


def awaitable_states(fake):
    """Состояния из мока (синхронный доступ к внутреннему словарю)."""
    return list(fake._states.values())


# ──────────────── роли ────────────────
check(_parse_ids("111,222") == frozenset({111, 222}), "список ID через запятую")
check(_parse_ids("111;222") == frozenset({111, 222}), "список ID через точку с запятой")
check(_parse_ids("") == frozenset(), "пустой список")
check(_parse_ids("111, ,abc") == frozenset({111}), "мусорные значения пропускаются")

# ──────────────── присутствие ────────────────
states = [
    {"entity_id": "person.anna", "state": "home",
     "attributes": {"friendly_name": "Анна", "source_type": "gps",
                    "device_trackers": ["device_tracker.phone"]}},
    {"entity_id": "person.boris", "state": "not_home",
     "attributes": {"friendly_name": "Борис", "source_type": "router"}},
    {"entity_id": "device_tracker.phone", "state": "home",
     "attributes": {"friendly_name": "Телефон"}},
    {"entity_id": "light.x", "state": "on", "attributes": {}},
]
people = presence.collect(states)
check(len(people) == 3, f"собрано людей/трекеров: {len(people)}")
by_name = {p["name"]: p for p in people}
check(presence.is_home(by_name["Анна"]) is True, "Анна дома")
check(presence.is_home(by_name["Борис"]) is False, "Борис вне дома")
check(people[0]["name"] == "Анна", "дома — в начале списка")
txt = presence.presence_text(states)
check("Анна" in txt and "Борис" in txt, f"текст присутствия: {txt}")
check("Дома" in txt, "раздел «дома»")
check("Анна" in presence.person_text(by_name["Анна"], states), "карточка человека")
check("Телефон" in presence.person_text(by_name["Анна"], states), "устройства человека")
check("пришёл" in presence.change_text("not_home", "home", "Анна"), "уведомление о приходе")
check("ушёл" in presence.change_text("home", "not_home", "Анна"), "уведомление об уходе")
one = presence.from_state(states[0])
check(one["name"] == "Анна" and one["state"] == "home", "from_state")

# ──────────────── расписание (cron) ────────────────
spec = schedules.CronSpec("0 7 * * 1-5")
check(spec.matches(datetime(2026, 12, 14, 7, 0)), "будни в 07:00")
check(not spec.matches(datetime(2026, 12, 13, 7, 0)), "в воскресенье не срабатывает")
check(not spec.matches(datetime(2026, 12, 14, 8, 0)), "в другой час не срабатывает")
nxt = spec.next_run(datetime(2026, 12, 14, 7, 30))
check(nxt == datetime(2026, 12, 15, 7, 0), f"следующий запуск: {nxt}")

every15 = schedules.CronSpec("*/15 * * * *")
check(every15.matches(datetime(2026, 12, 14, 10, 15)), "каждые 15 минут")
check(not every15.matches(datetime(2026, 12, 14, 10, 16)), "не кратно 15")
check(every15.next_run(datetime(2026, 12, 14, 10, 1)) == datetime(2026, 12, 14, 10, 15), "следующий каждые 15 мин")

daily = schedules.CronSpec("30 22 * * *")
check(daily.matches(datetime(2026, 12, 14, 22, 30)), "ежедневно в 22:30")
check(daily.describe(), f"описание: {daily.describe()}")

try:
    schedules.CronSpec("не cron")
    raise AssertionError("должно было бросить исключение")
except ValueError:
    check(True, "некорректный cron отклонён")

# ──────────────── макросы ────────────────
tmpdir = Path(tempfile.mkdtemp(prefix="ha-bot-adv-"))
try:
    macro_file = tmpdir / "macros.json"
    macro_file.write_text(json.dumps({
        "macros": [
            {"name": "Доброй ночи", "icon": "🌙", "steps": [
                {"domain": "light", "service": "turn_off"},
                {"domain": "lock", "service": "lock"},
                {"domain": "climate", "service": "set_temperature",
                 "entity_id": "climate.ac", "temperature": 22},
            ]},
            {"name": "Плохой", "steps": []},
        ]
    }), encoding="utf-8")
    items = macros.load(macro_file)
    check(len(items) == 1, f"загружен только корректный макрос: {len(items)}")
    check(items[0]["name"] == "Доброй ночи", "имя макроса")
    check(macros.find(items, "доброй ночи") is not None, "поиск без учёта регистра")
    check(macros.find(items, "нет такого") is None, "нет такого макроса")
    check("выключить" in macros.summary(items[0]), f"сводка шагов: {macros.summary(items[0])}")
    check("Доброй ночи" in macros.macros_text(items), "текст раздела")
    check("макросы не заданы" in macros.macros_text([]).lower(), "пустой раздел")
    check(macros.load(tmpdir / "нет.json") == [], "нет файла — пусто")

    bad = tmpdir / "bad.json"
    bad.write_text("{ошибка", encoding="utf-8")
    check(macros.load(bad) == [], "битый файл — пусто")

    # выполнение макроса
    ha = FakeHA({
        "light.a": {"entity_id": "light.a", "state": "on", "attributes": {}},
        "light.b": {"entity_id": "light.b", "state": "off", "attributes": {}},
        "lock.front": {"entity_id": "lock.front", "state": "unlocked", "attributes": {}},
        "climate.ac": {"entity_id": "climate.ac", "state": "heat", "attributes": {}},
    })
    results = asyncio.run(macros.run_macro(ha, items[0], awaitable_states(ha)))
    check(len(results) == 3, f"выполнено шагов: {len(results)}")
    check(all(good for _, good in results), f"все шаги успешны: {results}")
    light_call = next(c for c in ha.calls if c[0] == "light")
    check(light_call[2] == ["light.a", "light.b"],
          f"шаг без entity_id действует на весь домен: {light_call[2]}")
    check(any(c[0] == "lock" and c[1] == "lock" for c in ha.calls), "замок запёрт")
    temp_call = next(c for c in ha.calls if c[0] == "climate")
    check(temp_call[3].get("temperature") == 22, f"температура передана: {temp_call[3]}")

    # пустой шаг — устройств нет
    ha2 = FakeHA({})
    results2 = asyncio.run(macros.run_macro(ha2, items[0], []))
    check(any(not good for _, good in results2), "шаг без устройств — неуспех")
finally:
    shutil.rmtree(tmpdir, ignore_errors=True)

# ──────────────── естественный язык ────────────────
p = nlp.parse("включи свет")
check(p and p["intent"] == "on" and p["domain"] == "light", f"включи свет: {p}")
p = nlp.parse("выключи свет в гостиной")
check(p and p["intent"] == "off" and p["domain"] == "light", f"выключить с уточнением: {p}")
check(p and p["query"] == "гостиной", f"извлечён запрос: {p and p['query']}")
p = nlp.parse("яркость 60")
check(p and p["intent"] == "brightness" and p["value"] == 60, f"яркость: {p}")
p = nlp.parse("свет 40%")
check(p and p["intent"] == "brightness" and p["value"] == 40, f"процент: {p}")
p = nlp.parse("температура 23")
check(p and p["intent"] == "temperature" and p["value"] == 23.0, f"температура: {p}")
p = nlp.parse("открой шторы")
check(p and p["intent"] == "open" and p["domain"] == "cover", f"открыть шторы: {p}")
p = nlp.parse("закрой жалюзи")
check(p and p["intent"] == "close", f"закрыть жалюзи: {p}")
p = nlp.parse("запри дверь")
check(p and p["intent"] == "lock" and p["domain"] == "lock", f"запереть: {p}")
p = nlp.parse("что с домом")
check(p and p["intent"] == "status", f"статус дома: {p}")
check(nlp.parse("привет") is None, "непонятная фраза — None")
check(nlp.parse("") is None, "пустая фраза — None")

ha_states = [
    {"entity_id": "light.living", "state": "on",
     "attributes": {"friendly_name": "Люстра гостиной"}},
    {"entity_id": "light.kitchen", "state": "off",
     "attributes": {"friendly_name": "Свет кухни"}},
]
matches = nlp.resolve(ha_states, nlp.parse("включи свет в гостиной"))
check(len(matches) == 1 and matches[0]["entity_id"] == "light.living",
      f"уточнение сузило выбор: {[m['entity_id'] for m in matches]}")
matches = nlp.resolve(ha_states, nlp.parse("выключи свет"))
check(len(matches) == 2, f"без уточнения — оба: {len(matches)}")

# ──────────────── календарь ────────────────
events = [
    {"summary": "Встреча", "start": "2026-12-15T10:00:00+00:00", "end": "2026-12-15T11:00:00+00:00"},
    {"summary": "Отпуск", "start": "2026-12-16", "end": "2026-12-20", "all_day": True},
    {"summary": "День рождения", "start": "2026-12-15T18:00:00+00:00", "location": "Дом"},
]
norm = calendar.normalize(events)
check(len(norm) == 3, "события нормализованы")
check(norm[0]["summary"] == "Встреча", "сортировка по времени")
check(norm[1]["summary"] == "День рождения", f"второе по времени: {norm[1]['summary']}")
by_summary = {e["summary"]: e for e in norm}
check(by_summary["Отпуск"]["all_day"] is True, "событие на весь день")
check(by_summary["Отпуск"]["start"].day == 16, "дата события на весь день")
txt = calendar.calendar_text({"Личный": norm}, "week")
check("Встреча" in txt and "Отпуск" in txt, f"текст календаря: {txt}")
check("Дом" in txt, "место события")
check("событий не найдено" in calendar.calendar_text({}, "today").lower()
      or "нет календарей" in calendar.calendar_text({}, "today").lower(),
      "пустой календарь")
start, end = calendar.period("today", datetime(2026, 12, 15, 10, 0))
check(start.hour == 0 and start.day == 15, f"период дня: {start}")
_, end_week = calendar.period("week", datetime(2026, 12, 15, 10, 0))
check((end_week - start).days == 8, f"период недели: {end_week - start}")


print(f"OK: {_checks} проверок пройдено")
