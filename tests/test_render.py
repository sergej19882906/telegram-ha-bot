"""Быстрая самопроверка рендера без сети и токенов.

Запуск: python -X utf8 tests/test_render.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot import callbacks as cbx
from bot import main as bot_main  # проверка импорта точки входа
from bot import watcher
from bot.cards import entity_text, search_text, section_text, turnoff_text
from bot.ha import HomeAssistantClient, parse_history
from bot.icons import icon
from bot.keyboards import entity_kb, error_kb, main_menu, search_kb, section_kb, tech_kb, turnoff_kb
from bot.sections import PAGE_SIZE, SECTION_DOMAINS, SECTION_ORDER, SECTION_TITLES
from bot.widgets import bar, dot, esc, fmt_num, fmt_uptime, short, sparkline

SPECIAL_SECTIONS = ("macros", "schedules", "calendar", "rooms")  # без списка сущностей

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


# ── widgets ──
check(bar(50, 0, 100) == "▰" * 5 + "▱" * 5, "bar 50%")
check(bar(150, 0, 100) == "▰" * 10, "bar clamp max")
check(bar(-5, 0, 100) == "▱" * 10, "bar clamp min")
check(bar(None, 0, 100) == "", "bar None")
check(fmt_num("21.5") == "21.5", "fmt_num 21.5")
check(fmt_num("21.0") == "21", "fmt_num 21.0")
check(fmt_num("abc") == "—", "fmt_num garbage")
check(short("abcdefghij", 5) == "abcd…", "short truncate")
check(len(short("x" * 100, 22)) <= 23, "short limit")
check("&amp;" in esc("A&B") and "<" not in esc("<x>"), "esc html")
check(dot("on") == "🟢", "dot on")
check(dot("unavailable") == "🟠", "dot unavailable")
check(dot("triggered") == "🔴", "dot triggered")
check(dot("weird") == "⚪", "dot default")
check(fmt_uptime(900) == "15 мин", "uptime minutes")
check(fmt_uptime(9000) == "2 ч 30 мин", "uptime hours")

# ── sparkline ──
sp = sparkline([1, 2, 3, 4, 5])
check(sp and len(sp) == 5 and all(c in "▁▂▃▄▅▆▇█" for c in sp), f"sparkline basic: {sp!r}")
check(sparkline([3, 3, 3]) == "▁" * 3, "sparkline flat")
check(sparkline([1]) == "" and sparkline([]) == "" and sparkline(None) == "", "sparkline empty")
check(len(sparkline(list(range(100)), width=24)) == 24, "sparkline downsample")
check(sparkline([1, 10]) == "▁█", "sparkline range")

# ── parse_history ──
row = parse_history([[{"state": "21.5"}, {"state": "22,5"}, {"state": "unavailable"}, {"state": 23}]])
check(row == [21.5, 22.5, 23.0], f"parse_history: {row}")
check(parse_history(None) == [] and parse_history("x") == [], "parse_history garbage")

# ── callbacks: компактность и реестр ──
long_eid = "sensor." + "b" * 60
token = cbx.eid_token(long_eid)
check(cbx.resolve(token) == long_eid, "registry roundtrip")
data = cbx.action_cb(long_eid, "temp", "-0.5", "security", 12)
check(len(data.encode()) <= 64, f"callback <= 64 bytes, got {len(data.encode())}")
parts = data.split("|")
check(parts[0] == "A" and parts[2] == "temp" and parts[3] == "-0.5", "callback layout")
check(cbx.view_cb(long_eid, "sensors", 3).startswith("V|"), "view cb kind")
check(cbx.menu_cb() == "M" and cbx.tech_cb() == "T", "nav cb kinds")
check(cbx.find_cb() == "F", "find cb")
check(cbx.turnoff_cb() == "O" and cbx.turnoff_go_cb() == "OC", "turnoff cb kinds")
empty_view = cbx.view_cb(long_eid, "", 1)
check(len(empty_view.split("|")) == 4 and empty_view.endswith("||1"), f"empty-section view cb: {empty_view}")

# ── icons ──
check(icon({"entity_id": "light.bed", "state": "on", "attributes": {}}) == "💡", "light on icon")
check(icon({"entity_id": "light.bed", "state": "off", "attributes": {}}) == "🌑", "light off icon")
check(icon({"entity_id": "sensor.t", "state": "22", "attributes": {"device_class": "temperature"}}) == "🌡", "temp sensor icon")
check(icon({"entity_id": "binary_sensor.d", "state": "on", "attributes": {"device_class": "door"}}) == "🚪", "door icon")
check(icon({"entity_id": "weather.home", "state": "sunny", "attributes": {}}) == "☀️", "weather icon")
check(icon({"entity_id": "input_boolean.x", "state": "on", "attributes": {}}) == "🎛", "input_boolean icon")
check(icon({"entity_id": "automation.x", "state": "on", "attributes": {}}) == "🤖", "automation icon")
check(icon({"entity_id": "camera.front", "state": "idle", "attributes": {}}) == "📷", "camera icon")

# ── карточка света ──
light_on = {
    "entity_id": "light.living",
    "state": "on",
    "attributes": {"friendly_name": "Люстра", "brightness": 128, "supported_color_modes": ["color_temp"]},
}
txt = entity_text(light_on)
check("Люстра" in txt and "Включен" in txt and "▰" in txt and "50%" in txt, f"light card: {txt}")
kb = entity_kb(light_on, "lights", 1)
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(any("toggle" in c for c in cbds), "light toggle button")
check(all(len(c.encode()) <= 64 for c in cbds), "light kb callbacks <= 64")

# ── карточка света со спарклайном ──
txt = entity_text({"entity_id": "sensor.temp", "state": "22.4",
                   "attributes": {"friendly_name": "Температура", "device_class": "temperature", "unit": "°C"}},
                  history=[20, 21, 22, 21.5, 23])
check("📈 24 ч:" in txt and "▁" in txt and "мин" in txt, f"sensor sparkline card: {txt}")
txt = entity_text({"entity_id": "sensor.temp", "state": "22.4", "attributes": {"friendly_name": "T"}})
check("24 ч:" not in txt, "no sparkline without history")

# ── карточка климата ──
climate = {
    "entity_id": "climate.ac",
    "state": "heat",
    "attributes": {
        "friendly_name": "Кондиционер", "current_temperature": 22.4, "temperature": 24,
        "hvac_modes": ["off", "heat", "cool", "auto"], "current_humidity": 41,
    },
}
txt = entity_text(climate)
check("Обогрев" in txt and "22.4°" in txt and "41%" in txt, f"climate card: {txt}")
kb = entity_kb(climate, "climate", 1)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("🔥 Обогрев" in flat and "⏹ Выкл" in flat, "hvac mode buttons")

# ── карточка автоматизации ──
automation = {
    "entity_id": "automation.lights_off",
    "state": "on",
    "attributes": {"friendly_name": "Ночь — гасим свет", "last_triggered": "2026-12-14T09:15:00+00:00"},
}
txt = entity_text(automation)
check("Включена" in txt and "Последний запуск" in txt and "09:15" in txt, f"automation card: {txt}")
kb = entity_kb(automation, "automations", 1)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("⏸ Выключить" in flat and "⚡ Сработать сейчас" in flat, f"automation kb: {flat}")

# ── карточка камеры ──
camera = {"entity_id": "camera.front", "state": "idle", "attributes": {"friendly_name": "Двор"}}
txt = entity_text(camera)
check("Двор" in txt and "Снимок" in txt, f"camera card: {txt}")
kb = entity_kb(camera, "cameras", 1)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("📷 Снимок" in flat, "camera snapshot button")

# ── карточка датчика (батарея) ──
sensor = {
    "entity_id": "sensor.bat",
    "state": "18",
    "attributes": {"friendly_name": "Датчик окна", "device_class": "battery", "unit": "%"},
}
txt = entity_text(sensor)
check("18%" in txt and "🔴" in txt, f"battery card: {txt}")

# ── слежение в карточке датчика ──
motion = {"entity_id": "binary_sensor.motion", "state": "off",
          "attributes": {"friendly_name": "Движение", "device_class": "motion"}}
kb = entity_kb(motion, "sensors", 1)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("🔔 Следить" in flat, "watch button")
kb = entity_kb(motion, "sensors", 1, watched=True)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("🔕 Не следить" in flat, "unwatch button")
kb = entity_kb(light_on, "lights", 1)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("🔔 Следить" not in flat, "no watch for lights")

# ── карточка медиаплеера ──
media = {
    "entity_id": "media_player.tv",
    "state": "playing",
    "attributes": {"friendly_name": "Телевизор", "media_title": "Song", "media_artist": "Artist", "volume_level": 0.3},
}
txt = entity_text(media)
check("Играет" in txt and "Song" in txt and "30%" in txt, f"media card: {txt}")

# ── карточка шторы ──
cover = {
    "entity_id": "cover.blind",
    "state": "open",
    "attributes": {"friendly_name": "Штора", "current_position": 40},
}
txt = entity_text(cover)
check("Открыто" in txt and "▰" in txt, f"cover card: {txt}")

# ── замок: подтверждение ──
lock_st = {"entity_id": "lock.door", "state": "locked", "attributes": {"friendly_name": "Дверь"}}
kb = entity_kb(lock_st, "security", 1)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("🔓 Открыть" in flat, "lock ask button")
kb = entity_kb(lock_st, "security", 1, confirm=True)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("❗ Точно открыть?" in flat, "lock confirm button")

# ── недоступное устройство: без кнопок действий ──
dead = {"entity_id": "light.z", "state": "unavailable", "attributes": {"friendly_name": "X"}}
txt = entity_text(dead)
check("недоступ" in txt.lower(), "dead card text")
kb = entity_kb(dead, "lights", 1)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("🟢 Включить" not in flat and "🔴 Выключить" not in flat and "🔔 Следить" not in flat, "no actions for dead")

# ── карточка из поиска (без раздела) ──
kb = entity_kb(light_on, "", 1)
texts = [b.text for row in kb.inline_keyboard for b in row]
check("⬅️ К списку" not in texts, "no back-to-list for search card")
check("🔄 Обновить" in texts and "🏠 Меню" in texts, "search card nav")
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(all(len(c.encode()) <= 64 for c in cbds), "search card callbacks <= 64")

# ── длинное название не ломает кнопку списка ──
long_name = {"entity_id": "light.x", "state": "off",
             "attributes": {"friendly_name": "Очень длинное название устройства которое точно не влезет в кнопку меню целиком"}}
kb = section_kb("lights", [long_name], 1)
btn = kb.inline_keyboard[0][0]
check(len(btn.text) <= 34, f"button label short, got {len(btn.text)}: {btn.text}")

# ── главное меню и разделы ──
kb = main_menu()
texts = [b.text for row in kb.inline_keyboard for b in row]
check("💡 Свет" in texts and "⚙️ Статус системы" in texts and "🔄 Обновить" in texts, f"menu rows: {texts}")
check("🔍 Поиск" in texts and "🔌 Всё выключить" in texts, "menu search/turnoff")
check("🤖 Автоматизации" in texts and "📷 Камеры" in texts, "menu new sections")
check("👥 Люди" in texts, "menu presence section")
check("🏠 Комнаты" in texts, "menu rooms section")
check("⭐ Макросы" in texts, "menu macros section")
check("🕐 Расписание" in texts, "menu schedules section")
check("📅 Календарь" in texts, "menu calendar section")
check("🏠 Комнаты" in texts, "menu rooms section")
# дубли кнопок в главном меню недопустимы (было: «🏠 Комнаты» дважды)
dupes = sorted({t for t in texts if texts.count(t) > 1})
check(not dupes, f"дубли кнопок в меню: {dupes}")
check(len(texts) == len(set(texts)), "все кнопки меню уникальны")
check(len(texts) == len(SECTION_ORDER) + 6, f"кнопок меню: {len(texts)} = разделы + 6 действий")
for key in SECTION_ORDER:
    if key in SPECIAL_SECTIONS:
        check(key in SECTION_TITLES, f"special section {key} has a title")
        continue
    check(key in SECTION_DOMAINS and key in SECTION_TITLES, f"section {key} defined")
txt = section_text("lights", [light_on] * 7, 2)
check("2/2" in txt, f"section pages: {txt}")
txt = section_text("lights", [], 1)
check("пока нет" in txt.lower(), "empty section")
check(PAGE_SIZE == 6, "page size")

# ── массовое выключение ──
txt = turnoff_text(3, 1)
check("3" in txt and "1" in txt and "не затрагиваются" in txt, f"turnoff text: {txt}")
txt = turnoff_text(0, 0)
check("нечего" in txt.lower(), "turnoff nothing")
kb = turnoff_kb(True)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("❗ Да, выключить" in flat, "turnoff confirm button")
kb = turnoff_kb(False)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("❗ Да, выключить" not in flat, "turnoff no confirm when idle")

# ── поиск ──
txt = search_text("люстра", [light_on])
check("люстра" in txt and "1" in txt, f"search text: {txt}")
txt = search_text("что-то", [])
check("не найдено" in txt.lower(), "search empty")
kb = search_kb([light_on, climate])
texts = [b.text for row in kb.inline_keyboard for b in row]
check(len(texts) == 3 and "🏠 Меню" in texts, f"search kb rows: {texts}")
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(all(c.startswith("V|") for c in cbds if c != "M") and any(c.startswith("V|") for c in cbds), "search kb view callbacks")
check(all(len(c.encode()) <= 64 for c in cbds), "search kb callbacks <= 64")

# ── слежение: реестр ──
watcher.subscribe("binary_sensor.motion", "sensors", 111)
watcher.subscribe("binary_sensor.motion", "sensors", 222)
check(watcher.is_watched("binary_sensor.motion", 111), "watched 111")
check(watcher.is_watched("binary_sensor.motion", 222), "watched 222")
check(not watcher.is_watched("binary_sensor.motion", 333), "not watched 333")
check(watcher.unsubscribe("binary_sensor.motion", 111), "unsubscribe 111")
check(not watcher.is_watched("binary_sensor.motion", 111), "unwatched 111")
check(watcher.is_watched("binary_sensor.motion", 222), "still watched 222")
watcher.unsubscribe("binary_sensor.motion", 222)
check(not watcher.is_watched("binary_sensor.motion", 222), "entry removed when empty")
check(watcher._fmt_val("on") == "вкл" and watcher._fmt_val("21.5") == "21.5", "watcher fmt val")
kb = watcher._change_kb("binary_sensor.motion", "sensors")
cbds = [b.callback_data for row in kb.inline_keyboard for b in row]
check(any(c.startswith("W|") is False and c.startswith("V|") for c in cbds), "change kb open card")
check(any("watch" in c for c in cbds), "change kb unwatch")
check(all(len(c.encode()) <= 64 for c in cbds), "change kb callbacks <= 64")

# ── режим «только просмотр» ──
kb = entity_kb(light_on, "lights", 1, readonly=True)
flat = [b.text for row in kb.inline_keyboard for b in row]
check("🟢 Включить" not in flat and "🔴 Выключить" not in flat, "у наблюдателя нет кнопок управления")
check("🔄 Обновить" in flat and "🏠 Меню" in flat, "у наблюдателя остаётся навигация")
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(all(c.startswith(("V|", "S|", "M", "T", "X")) for c in cbds),
      f"у наблюдателя только навигационные callback-ы: {cbds}")

# ── макросы и календарь ──
from bot.keyboards import calendar_kb, macro_confirm_kb, macros_kb, schedules_kb  # noqa: E402

macro_items = [{"name": "Доброй ночи", "icon": "🌙", "steps": [{"domain": "light", "service": "turn_off"}]}]
kb = macros_kb(macro_items)
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(any(c.startswith("MC|0") for c in cbds), f"кнопка макроса: {cbds}")
check(all(len(c.encode()) <= 64 for c in cbds), "callback макроса ≤ 64")
kb = macro_confirm_kb(0, macro_items[0])
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(any(c.startswith("MX|0") for c in cbds), "подтверждение макроса")
kb = schedules_kb()
check(kb.inline_keyboard[0][0].callback_data == "S|schedules|1", "кнопка расписания")
kb = calendar_kb("today", [{"entity_id": "calendar.personal", "name": "Личный"}], "calendar.personal")
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(any(c.startswith("CAL|today|calendar.personal") for c in cbds), f"callback календаря: {cbds}")
check(all(len(c.encode()) <= 64 for c in cbds), "callback календаря ≤ 64")

# ── таймеры: список с отменой ──
from bot.keyboards import room_devices_kb, rooms_kb, timers_kb  # noqa: E402

items = {"abc123": {"entity_id": "light.a", "label": "Люстра", "at": 9999999999, "chats": [1]}}
kb = timers_kb(items)
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(any(c == "TC|abc123" for c in cbds), f"кнопка отмены таймера: {cbds}")
check(all(len(c.encode()) <= 64 for c in cbds), "callback отмены таймера ≤ 64")

# ── комнаты ──
room_items = [{"area_id": "kitchen", "name": "Кухня", "icon": "🍳",
               "items": [{"entity_id": "light.k", "name": "Свет кухни", "state": "on"}]}]
kb = rooms_kb(room_items)
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(any(c == "RM|kitchen" for c in cbds), f"кнопка комнаты: {cbds}")
kb = room_devices_kb(room_items[0])
cbds = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
check(any(c.startswith("V|") for c in cbds), "устройства комнаты ведут в карточку")

# ── раздел «👥 Люди» ──
from bot.keyboards import presence_kb  # noqa: E402
from bot.presence import presence_text  # noqa: E402

people = [{"entity_id": "person.a", "name": "Анна", "domain": "person", "state": "home"}]
trackers = [{"entity_id": "device_tracker.mac", "name": "00:9E:C8:B4:BA:D0", "domain": "device_tracker", "state": "home"}]
kb = presence_kb(people, trackers)
texts = [b.text for row in kb.inline_keyboard for b in row]
check(any(t.startswith("👤 Анна") for t in texts), f"люди отдельными кнопками: {texts}")
check(any(t.startswith("📍 00:9E") for t in texts), "трекеры отдельной группой")
txt = presence_text([
    {"entity_id": "device_tracker.mac", "state": "home", "attributes": {"friendly_name": "00:9E:C8:B4:BA:D0"}},
])
check("person" in txt and "PRESENCE_NOTIFY" in txt, f"подсказка про person: {txt}")

# ── прочие клавиатуры ──
kb = tech_kb()
check(kb.inline_keyboard[0][0].callback_data == "T", "tech refresh cb")
kb = error_kb("S|lights|1")
check(kb.inline_keyboard[0][0].callback_data == "S|lights|1", "error retry cb")

# ── клиент HA: нормализация URL без сети ──
c = HomeAssistantClient("http://x:8123/", "tok")
check(c._base == "http://x:8123", "base url rstrip")

check(bot_main is not None, "main import")
check(watcher is not None, "watcher import")

# ── README не должен расходиться с кодом ──
import pathlib  # noqa: E402

readme = pathlib.Path(__file__).resolve().parent.parent / "README.md"
if readme.exists():
    readme_text = readme.read_text(encoding="utf-8")
    import re  # noqa: E402

    m = re.search(r"\*\*(\d+) разделов\*\*", readme_text)
    check(m is not None, "в README есть счётчик разделов")
    if m:
        check(int(m.group(1)) == len(SECTION_ORDER),
              f"README обещает {m.group(1)} разделов, в коде {len(SECTION_ORDER)}")
    for name in ("rooms.py", "notify.py", "i18n.py", "text.py", "retry.py", "commands.py"):
        check(name in readme_text, f"README-дерево содержит {name}")

print(f"OK: {_checks} проверок рендера пройдено")
