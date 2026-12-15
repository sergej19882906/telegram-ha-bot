"""Тесты алертов, таймеров, энергии и журнала (без сети).

Запуск: python -X utf8 tests/test_features.py
"""

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot import alerts, energy, logbook, timers
from bot.storage import StateStore

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


# ──────────────── пороги ────────────────
presets = alerts.presets_for("temperature")
check(len(presets) == 1 and presets[0][1] == 26.0 and presets[0][2] == 18.0, f"пресет температуры: {presets}")
check(alerts.presets_for("battery")[0][2] == 20.0, "пресет батареи")
check(alerts.presets_for("unknown_class") == [], "нет пресета — пусто")
check(alerts.presets_for(None) == [], "нет device_class — пусто")

spec = {"above": 26.0, "below": 18.0}
check(alerts.check_numeric(30.0, spec, None) is True, "превышение сверху")
check(alerts.check_numeric(10.0, spec, None) is True, "превышение снизу")
check(alerts.check_numeric(22.0, spec, None) is False, "в норме")
check(alerts.check_numeric(30.0, spec, True) is None, "повторное нарушение не дублируется")
check(alerts.check_numeric(26.5, spec, True) is None, "в зоне гистерезиса — тихо")
check(alerts.check_numeric(25.0, spec, True) is False, "возврат в норму снимает тревогу")
check(alerts.check_numeric(17.0, spec, True) is None, "зона гистерезиса снизу")
check(alerts.check_numeric(19.0, spec, True) is False, "возврат снизу снимает тревогу")
check("выше порога" in alerts.describe_breach(30.0, spec), "описание нарушения сверху")
check("ниже порога" in alerts.describe_breach(10.0, spec), "описание нарушения снизу")
check("выше 26" in alerts.threshold_text(spec), f"текст порога: {alerts.threshold_text(spec)}")

leak = {"entity_id": "binary_sensor.leak", "state": "on",
        "attributes": {"device_class": "moisture", "friendly_name": "Протечка кухня"}}
check(alerts.is_critical(leak), "протечка — критический датчик")
check("Протечка" in alerts.critical_text(leak), "текст тревоги")
check(not alerts.is_critical({"entity_id": "binary_sensor.win", "state": "on",
                              "attributes": {"device_class": "window"}}), "окно не критично")
check(not alerts.is_critical({"entity_id": "sensor.t", "state": "22", "attributes": {}}), "числовой не критичен")

tmpdir = Path(tempfile.mkdtemp(prefix="ha-bot-feat-"))
try:
    # ── файл порогов ──
    p = tmpdir / "alerts.json"
    p.write_text(json.dumps({"sensor.t": {"above": 26}}), encoding="utf-8")
    data = alerts.load_file(p)
    check(data["sensor.t"]["above"] == 26, "пороги из файла прочитаны")
    check(alerts.load_file(tmpdir / "missing.json") == {}, "нет файла — пусто")
    bad = tmpdir / "bad.json"
    bad.write_text("{не json", encoding="utf-8")
    check(alerts.load_file(bad) == {}, "битый файл — пусто")

    # ── таймеры ──
    store = StateStore(tmpdir / "state.json")
    store.load()
    timers.init_store(store)
    timers.timers.clear()
    tid = timers.schedule("light.a", 30, 111, label="Люстра", domain="light")
    check(tid in timers.timers, "таймер создан")
    check(timers.for_entity("light.a") and len(timers.for_entity("light.a")) == 1, "таймер виден по сущности")
    check(not timers.pending(now=time.time() + 10), "таймер ещё не сработал")
    check(timers.pending(now=time.time() + 31 * 60), "таймер сработал")
    check("мин" in timers.fmt_remaining(timers.timers[tid]), "остаток в минутах")
    check(timers.cancel(tid), "таймер отменён")
    check(tid not in timers.timers, "таймер удалён")
    check(not timers.pending(now=time.time() + 999), "отменённый не срабатывает")

    # восстановление таймеров из файла
    tid2 = timers.schedule("light.b", 15, 222, label="Люстра", domain="light")
    store2 = StateStore(tmpdir / "state.json")
    store2.load()
    timers.init_store(store2)
    check(len(timers.timers) == 1, "таймер восстановлен после рестарта")
    timers.cancel(tid2)
finally:
    shutil.rmtree(tmpdir, ignore_errors=True)

# ──────────────── энергия ────────────────
states = [
    {"entity_id": "sensor.p1", "state": "120", "attributes": {"device_class": "power", "unit": "Вт", "friendly_name": "Компьютер"}},
    {"entity_id": "sensor.p2", "state": "80", "attributes": {"device_class": "power", "unit": "Вт", "friendly_name": "Телевизор"}},
    {"entity_id": "sensor.e1", "state": "12.5", "attributes": {"device_class": "energy", "unit": "кВт·ч"}},
    {"entity_id": "sensor.other", "state": "5", "attributes": {}},
]
e_sensors, p_sensors = energy.collect(states)
check(len(e_sensors) == 1 and len(p_sensors) == 2, f"разделение датчиков: {len(e_sensors)},{len(p_sensors)}")
total, rows = energy.current_power(p_sensors)
check(total == 200.0, f"суммарная мощность: {total}")
check(rows[0]["value"] == 120.0, "потребители отсортированы по убыванию")

stats = [
    {"sensor.p1": {"mean": 100.0, "sum": 1.0}, "sensor.p2": {"mean": 50.0, "sum": 0.5}},
    {"sensor.p1": {"mean": 150.0, "sum": 2.0}, "sensor.p2": {"mean": 20.0, "sum": 0.2}},
    {"sensor.e1": {"mean": 0.0, "sum": 3.4}},
]
check(energy.daily_consumption(e_sensors, stats) == 3.4, f"расход за сутки: {energy.daily_consumption(e_sensors, stats)}")
series = energy.power_series(p_sensors, stats)
check(series == [150.0, 170.0], f"ряд мощности: {series}")
text = energy.energy_text(states, stats)
check("200 Вт" in text, f"карточка энергии: {text}")
check("кВт·ч" in text, "расход показан")
check("Компьютер" in text, "потребители перечислены")
check("▰" in text or "▱" in text, "есть бары потребителей")

empty_text = energy.energy_text([{"entity_id": "sensor.x", "state": "1", "attributes": {}}], [])
check("Нет датчиков мощности" in empty_text, f"пустая карточка: {empty_text}")

# ──────────────── журнал ────────────────
events = [
    {"when": "2026-12-14T10:00:00+00:00", "name": "Дверь", "entity_id": "binary_sensor.door", "state": "on"},
    {"when": "2026-12-14T11:00:00+00:00", "name": "Люстра", "entity_id": "light.lamp", "state": "on"},
    {"when": "2026-12-14T12:00:00+00:00", "name": "Замок", "entity_id": "lock.front", "state": "unlocked"},
]
check(len(logbook.filter_events(events, "all")) == 3, "фильтр all отдаёт всё")
classes = {
    "binary_sensor.door": "door",
    "binary_sensor.motion": "motion",
}
check(len(logbook.filter_events(events, "doors", classes)) == 1, "фильтр дверей")
check(len(logbook.filter_events(events, "motion", classes)) == 0, "фильтр движения не ловит дверь")
check(len(logbook.filter_events(events, "light")) == 1, "фильтр света")
check(len(logbook.filter_events(events, "security", classes)) == 1, "фильтр безопасности")
check(len(logbook.filter_events(events, "climate")) == 0, "фильтр климата пуст")
txt = logbook.logbook_text(events, "all", 1)
check("Дверь" in txt and "Люстра" in txt and "Замок" in txt, f"текст журнала: {txt}")
check("стр. 1/1" in txt, "пагинация журнала")
empty_txt = logbook.logbook_text([], "all", 1)
check("не найдено" in empty_txt.lower(), "пустой журнал")
check("14.12" in logbook.logbook_text(events, "all", 1) or "14.12" in txt, "дата события отображается")

print(f"OK: {_checks} проверок возможностей пройдено")
