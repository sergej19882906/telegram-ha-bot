"""Тесты сохранения состояния: реестр кнопок и подписки переживают рестарт.

Запуск: python -X utf8 tests/test_storage.py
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

from bot import callbacks as cbx
from bot import watcher
from bot.storage import StateStore

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


tmpdir = Path(tempfile.mkdtemp(prefix="ha-bot-state-"))
try:
    # ── файл создаётся при старте, даже если пуст ──
    fresh = StateStore(tmpdir / "fresh.json")
    fresh.load()
    fresh.ensure_file()
    check((tmpdir / "fresh.json").exists(), "ensure_file создаёт файл")
    fresh_data = json.loads((tmpdir / "fresh.json").read_text(encoding="utf-8"))
    dicts = {k: v for k, v in fresh_data.items() if isinstance(v, dict)}
    lists = {k: v for k, v in fresh_data.items() if isinstance(v, list)}
    check(all(v == {} for v in dicts.values()) and {"callbacks", "watches"} <= set(dicts),
          f"пустое состояние: {fresh_data}")
    check(all(v == [] for v in lists.values()), f"пустые списки: {lists}")

    # ── запись и чтение ──
    store = StateStore(tmpdir / "state.json")
    store.load()  # файла нет — не fatal
    check(not (tmpdir / "state.json").exists(), "load без файла не создаёт его")

    token = cbx.eid_token("light.kitchen")
    store.set_callback(token, "light.kitchen")
    store.set_watch("binary_sensor.motion", "sensors", [111, 222])
    store.flush()
    check((tmpdir / "state.json").exists(), "flush создаёт файл")

    data = json.loads((tmpdir / "state.json").read_text(encoding="utf-8"))
    check(data["callbacks"][token] == "light.kitchen", "callback сохранён")
    check(data["watches"]["binary_sensor.motion"]["chats"] == [111, 222], "watches сохранены")
    check(data["watches"]["binary_sensor.motion"]["section"] == "sensors", "раздел сохранён")

    # ── «перезапуск бота»: новый процесс читает состояние ──
    store2 = StateStore(tmpdir / "state.json")
    store2.load()
    check(store2.get_callback(token) == "light.kitchen", "callback восстановлен")
    check(store2.get_watches()["binary_sensor.motion"]["chats"] == [111, 222], "watches восстановлены")

    # реестр callback'ов: старый токен резолвится после рестарта
    cbx._registry.clear()
    cbx.init_store(store2)
    check(cbx.resolve(token) == "light.kitchen", "старая кнопка работает после рестарта")
    check(cbx.resolve("несуществующий") is None, "неизвестный токен -> None")

    # ── слежение восстанавливается в память ──
    watcher.watches.clear()
    watcher.init_store(store2)
    check("binary_sensor.motion" in watcher.watches, "подписка в памяти")
    check(watcher.watches["binary_sensor.motion"]["chats"] == {111, 222}, "чаты подписки")
    check(watcher.is_watched("binary_sensor.motion", 111), "is_watched после рестарта")
    check(not watcher.is_watched("binary_sensor.motion", 999), "чужой чат не подписан")

    # ── отписка сохраняется ──
    watcher.unsubscribe("binary_sensor.motion", 111)
    watcher.unsubscribe("binary_sensor.motion", 222)
    store3 = StateStore(tmpdir / "state.json")
    store3.load()
    check("binary_sensor.motion" not in store3.get_watches(), "подписка удалена при отписке всех")

    # ── битый файл не роняет бота ──
    broken = tmpdir / "broken.json"
    broken.write_text("{это не json", encoding="utf-8")
    s = StateStore(broken)
    s.load()
    check(s.get_callback(token) is None, "битый файл -> пустое состояние")
    check(s.get_watches() == {}, "битый файл -> нет подписок")

    # ── файл не-JSON-массив ──
    weird = tmpdir / "weird.json"
    weird.write_text("[1, 2, 3]", encoding="utf-8")
    s2 = StateStore(weird)
    s2.load()
    check(s2.get_watches() == {}, "массив вместо объекта игнорируется")

    # ── атомарность: временный файл не остаётся ──
    store4 = StateStore(tmpdir / "atomic.json")
    store4.set_callback("abc", "light.x")
    store4.flush()
    leftovers = [p.name for p in tmpdir.iterdir() if ".tmp" in p.name]
    check(not leftovers, f"временные файлы убраны: {leftovers}")

    # ── глубокая директория создаётся ──
    deep = StateStore(tmpdir / "a" / "b" / "state.json")
    deep.set_callback("t", "light.y")
    deep.flush()
    check((tmpdir / "a" / "b" / "state.json").exists(), "созданы вложенные каталоги")

    # ── flush без изменений не трогает файл ──
    p = tmpdir / "state.json"
    before = p.stat().st_mtime_ns
    store3.flush()
    check(p.stat().st_mtime_ns == before, "flush без изменений не переписывает файл")

finally:
    shutil.rmtree(tmpdir, ignore_errors=True)

print(f"OK: {_checks} проверок хранилища пройдено")
