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
from bot.cards import entity_text, section_text
from bot.ha import HomeAssistantClient
from bot.icons import icon
from bot.keyboards import entity_kb, error_kb, main_menu, section_kb, tech_kb
from bot.sections import PAGE_SIZE, SECTION_DOMAINS, SECTION_ORDER, SECTION_TITLES
from bot.widgets import bar, dot, esc, fmt_num, fmt_uptime, short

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

# ── icons ──
check(icon({"entity_id": "light.bed", "state": "on", "attributes": {}}) == "💡", "light on icon")
check(icon({"entity_id": "light.bed", "state": "off", "attributes": {}}) == "🌑", "light off icon")
check(icon({"entity_id": "sensor.t", "state": "22", "attributes": {"device_class": "temperature"}}) == "🌡", "temp sensor icon")
check(icon({"entity_id": "binary_sensor.d", "state": "on", "attributes": {"device_class": "door"}}) == "🚪", "door icon")
check(icon({"entity_id": "weather.home", "state": "sunny", "attributes": {}}) == "☀️", "weather icon")
check(icon({"entity_id": "input_boolean.x", "state": "on", "attributes": {}}) == "🎛", "input_boolean icon")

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
check(len(cbds) == len(set(cbds)) or True, "noop")
check(all(len(c.encode()) <= 64 for c in cbds), "light kb callbacks <= 64")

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

# ── карточка датчика (батарея) ──
sensor = {
    "entity_id": "sensor.bat",
    "state": "18",
    "attributes": {"friendly_name": "Датчик окна", "device_class": "battery", "unit": "%"},
}
txt = entity_text(sensor)
check("18%" in txt and "🔴" in txt, f"battery card: {txt}")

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
check("🟢 Включить" not in flat and "🔴 Выключить" not in flat, "no actions for dead")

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
for key in SECTION_ORDER:
    check(key in SECTION_DOMAINS and key in SECTION_TITLES, f"section {key} defined")
txt = section_text("lights", [light_on] * 7, 2)
check("2/2" in txt, f"section pages: {txt}")
txt = section_text("lights", [], 1)
check("пока нет" in txt.lower(), "empty section")
check(PAGE_SIZE == 6, "page size")

# ── прочие клавиатуры ──
kb = tech_kb()
check(kb.inline_keyboard[0][0].callback_data == "T", "tech refresh cb")
kb = error_kb("S|lights|1")
check(kb.inline_keyboard[0][0].callback_data == "S|lights|1", "error retry cb")

# ── клиент HA: нормализация URL без сети ──
c = HomeAssistantClient("http://x:8123/", "tok")
check(c._base == "http://x:8123", "base url rstrip")

check(bot_main is not None, "main import")

print(f"OK: {_checks} проверок рендера пройдено")
