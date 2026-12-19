"""Тесты редактора конфигов: валидация, запись, бэкап, откат.

Запуск: python -X utf8 tests/test_config_editor.py
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot.config_editor import ConfigEditor, ConfigError

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


tmpdir = Path(tempfile.mkdtemp(prefix="ha-editor-"))
try:
    files = {
        "macros": str(tmpdir / "macros.json"),
        "schedules": str(tmpdir / "schedules.json"),
        "alerts": str(tmpdir / "alerts.json"),
    }
    editor = ConfigEditor(files)

    # ── валидация макросов ──
    good = {"macros": [{
        "name": "Доброй ночи",
        "icon": "🌙",
        "steps": [
            {"domain": "light", "service": "turn_off"},
            {"domain": "lock", "service": "lock", "entity_id": "lock.front"},
        ],
    }]}
    clean, errors = editor.validate("macros", good)
    check(not errors, f"валидный макрос: {errors}")
    check(clean["macros"][0]["name"] == "Доброй ночи", "имя сохранено")
    check(len(clean["macros"][0]["steps"]) == 2, "шаги сохранены")

    _c, errors = editor.validate("macros", {"macros": [{"name": "", "steps": []}]})
    check(errors, "пустое имя и без шагов — ошибки")
    _c, errors = editor.validate("macros", {"macros": [{"name": "X", "steps": [{"domain": "", "service": ""}]}]})
    check(errors, "пустые domain/service — ошибки")
    _c, errors = editor.validate("macros", {"macros": [{"name": "X", "steps": [{"domain": "light", "service": "turn_on", "temperature": "hot"}]}]})
    check(errors, "temperature не число — ошибка")
    _c, errors = editor.validate("macros", {"nothing": 1})
    check(errors, "нет ключа macros — ошибка")

    # ── валидация расписания ──
    good_sched = {"schedules": [{
        "name": "Свет утром", "cron": "0 7 * * 1-5",
        "steps": [{"domain": "light", "service": "turn_on", "entity_id": "light.kitchen"}],
    }]}
    clean, errors = editor.validate("schedules", good_sched)
    check(not errors, f"валидное расписание: {errors}")
    _c, errors = editor.validate("schedules", {"schedules": [{"name": "X", "cron": "не cron", "steps": [{"domain": "light", "service": "turn_on"}]}]})
    check(errors, "некорректный cron — ошибка")
    _c, errors = editor.validate("schedules", {"schedules": [{"name": "X", "cron": "0 7 * * 1-5", "steps": []}]})
    check(errors, "без шагов — ошибка")

    # ── валидация порогов ──
    good_alerts = {"sensor.temp": {"above": 26, "below": 18}, "sensor.hum": {"above": 70}}
    clean, errors = editor.validate("alerts", good_alerts)
    check(not errors, f"валидные пороги: {errors}")
    check(clean["sensor.temp"]["above"] == 26.0, "порог сохранён")
    _c, errors = editor.validate("alerts", {"не entity": {"above": 1}})
    check(errors, "неверный entity_id — ошибка")
    _c, errors = editor.validate("alerts", {"sensor.temp": {"above": "много"}})
    check(errors, "порог не число — ошибка")
    _c, errors = editor.validate("alerts", {"sensor.temp": {"above": 1e9}})
    check(errors, "порог вне диапазона — ошибка")
    _c, errors = editor.validate("alerts", {"sensor.temp": {"action": {"domain": "", "service": ""}}})
    check(errors, "неверный action — ошибка")

    # ── предпросмотр изменений ──
    editor.save("macros", good)
    preview = editor.preview("macros", good)
    check(preview["valid"] is True, "предпросмотр валиден")
    check(not preview["changes"], f"изменений нет: {preview['changes']}")
    changed = {"macros": good["macros"] + [{"name": "Утро", "steps": [{"domain": "light", "service": "turn_on"}]}]}
    preview = editor.preview("macros", changed)
    check(any("Утро" in c for c in preview["changes"]), f"новый сценарий в изменениях: {preview['changes']}")
    preview = editor.preview("macros", {"macros": []})
    check(any("Доброй ночи" in c for c in preview["changes"]), f"удаление в изменениях: {preview['changes']}")

    # ── запись, бэкап, откат ──
    path = Path(files["macros"])
    check(path.exists(), "файл записан")
    saved = json.loads(path.read_text(encoding="utf-8"))
    check(saved["macros"][0]["name"] == "Доброй ночи", "содержимое сохранено")
    check(editor.has_backup("macros") is False, "бэкапа ещё нет (первая запись)")

    editor.save("macros", changed)
    check(editor.has_backup("macros") is True, "бэкап создан при второй записи")
    backup = Path(str(path) + ".bak")
    check(backup.exists(), "файл бэкапа на диске")
    check("Доброй ночи" in backup.read_text(encoding="utf-8"), "в бэкапе предыдущая версия")

    editor.rollback("macros")
    restored = json.loads(path.read_text(encoding="utf-8"))
    check(len(restored["macros"]) == 1, f"откат вернул прежнее число сценариев: {len(restored['macros'])}")
    check(restored["macros"][0]["name"] == "Доброй ночи", "откат вернул прежний сценарий")

    # ── некорректный файл не пишется ──
    before = path.read_text(encoding="utf-8")
    try:
        editor.save("macros", {"macros": [{"name": "", "steps": []}]})
        raise AssertionError("должно было бросить ConfigError")
    except ConfigError:
        check(True, "невалидные данные отклонены")
    check(path.read_text(encoding="utf-8") == before, "файл не изменился после отказа")

    # ── откат без бэкапа ──
    fresh = ConfigEditor({"macros": str(tmpdir / "empty.json")})
    try:
        fresh.rollback("macros")
        raise AssertionError("должно было бросить ConfigError")
    except ConfigError:
        check(True, "откат без бэкапа — понятная ошибка")

    # ── неизвестный раздел ──
    try:
        editor.read("unknown")
        raise AssertionError("должно было бросить ConfigError")
    except ConfigError:
        check(True, "неизвестный раздел отклонён")
    try:
        editor.save("../../etc/passwd", {"x": 1})
        raise AssertionError("должно было бросить ConfigError")
    except ConfigError:
        check(True, "попытка указать путь отклонена")

    # ── битый файл читается с ошибкой, а не падает ──
    broken = Path(files["schedules"])
    broken.write_text("{это не json", encoding="utf-8")
    try:
        editor.read("schedules")
        raise AssertionError("должно было бросить ConfigError")
    except ConfigError:
        check(True, "битый файл — понятная ошибка")

    # ── пустой файл читается как пустой раздел ──
    check(editor.read("alerts") == {}, "отсутствующий файл — пустой раздел")
finally:
    shutil.rmtree(tmpdir, ignore_errors=True)

print(f"OK: {_checks} проверок пройдено")
