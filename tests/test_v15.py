"""Тесты блока v1.5.0: разбивка текста, i18n, комнаты, приёмник уведомлений, retry, команды.

Запуск: python -X utf8 tests/test_v15.py
"""

import asyncio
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

from bot import commands, i18n, notify, retry, rooms, text
from bot.config import Config, _parse_ids

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


# ──────────────── разбивка длинных сообщений ────────────────
short = "Привет"
check(text.split_html(short) == [short], "короткий текст — один фрагмент")
long_text = "\n".join(f"Строка номер {i} с текстом" for i in range(500))
parts = text.split_html(long_text, limit=300)
check(len(parts) > 1, "длинный текст разбит")
check(all(len(p) <= 320 for p in parts), f"фрагменты в пределах лимита: {[len(p) for p in parts]}")
check("".join(parts).replace("</b>", "") .count("Строка номер") >= 500 - 2,
      "содержимое не потеряно")

html = "<b>" + ("я" * 5000) + "</b>"
parts = text.split_html(html, limit=1000)
check(len(parts) > 1, "длинный HTML разбит")
check(all(p.count("<b>") == p.count("</b>") for p in parts), f"теги закрыты в каждом фрагменте: {parts[:2]}")
check(text.split_html("", limit=100) == [], "пустой текст")
check(text.truncate("abcdef", 4) == "abc…", "truncate")
check(text.truncate("abc", 10) == "abc", "truncate не трогает короткий текст")

# ──────────────── i18n ────────────────
check(i18n.normalize("EN") == "en", "нормализация языка")
check(i18n.normalize("de") == "ru", "неизвестный язык → русский")
check("Главное" not in i18n.t("menu.title", "en", name="Home"), "английский интерфейс")
check("🏠" in i18n.t("menu.title", "ru", name="Дом"), "русский интерфейс")
check(i18n.t("help.title", "en").startswith("ℹ️"), "помощь на английском")
check(i18n.t("nonexistent.key") == "nonexistent.key", "неизвестный ключ возвращается как есть")
check(i18n.t("rooms.item", "en", icon="🍳", name="Kitchen", count=2).endswith("2 devices"),
      "подстановка параметров")
check(len(set(i18n.STRINGS["ru"].keys()) - set(i18n.STRINGS["en"].keys())) == 0,
      "наборы ключей ru и en совпадают")

# ──────────────── комнаты ────────────────
areas = {
    "kitchen": {"area_id": "kitchen", "name": "Кухня", "entities": ["light.k1", "sensor.k1"]},
    "hall": {"area_id": "hall", "name": "Холл", "entities": []},
}
states = [
    {"entity_id": "light.k1", "state": "on", "attributes": {"friendly_name": "Свет кухни"}},
    {"entity_id": "sensor.k1", "state": "21", "attributes": {"friendly_name": "Температура"}},
]
items = rooms.rooms_list(areas, states)
check(len(items) == 1, "пустая комната не попадает в список")
check(items[0]["name"] == "Кухня", "имя комнаты")
check(len(items[0]["items"]) == 2, "устройства комнаты")
check(rooms.area_icon("Кухня") == "🍳", "иконка кухни")
check(rooms.area_icon("Гостиная") == "🛋", "иконка гостиной")
check(rooms.area_icon("Неизвестно") == "🏠", "иконка по умолчанию")
found = rooms.find_room(items, "кух")
check(len(found) == 1, "поиск комнаты без учёта регистра")
check(rooms.find_room(items, "нет такой") == [], "нет такой комнаты")
check(len(rooms.find_room(items, "")) == 0, "пустой запрос — ничего")

# ──────────────── команды: разбор имён ────────────────
dev_states = [
    {"entity_id": "light.living", "state": "on", "attributes": {"friendly_name": "Люстра гостиной"}},
    {"entity_id": "light.kitchen", "state": "off", "attributes": {"friendly_name": "Свет кухни"}},
    {"entity_id": "switch.plug", "state": "off", "attributes": {"friendly_name": "Розетка"}},
]
found = commands.match_entities(dev_states, "гостиной")
check(len(found) == 1 and found[0]["entity_id"] == "light.living", "поиск по подстроке имени")
found = commands.match_entities(dev_states, "свет")
check(len(found) == 1, "точное совпадение приоритетнее частичного")
found = commands.match_entities(dev_states, "")
check(len(found) == 3, "пустой запрос — все устройства")
found = commands.match_entities(dev_states, "розетка", domains=("switch",))
check(len(found) == 1, "фильтр по домену")
check(commands.parse_number("22,5") == 22.5, "число с запятой")
check(commands.parse_number("abc") is None, "не число")
check(commands.format_temp(22.0) == "22°", "формат температуры")
check("Люстра" in commands.state_line(dev_states[0]), "строка состояния")
check(len(commands.summarize(dev_states, limit=2)) == 3, "сводка с ограничением")

# ──────────────── retry ────────────────
calls = {"n": 0}


async def flaky():
    calls["n"] += 1
    if calls["n"] < 3:
        raise OSError("временная ошибка")
    return "ok"


result = asyncio.run(retry.with_retry(flaky, attempts=3, delay=0.01))
check(result == "ok" and calls["n"] == 3, f"повтор до успеха: {calls}")

calls2 = {"n": 0}


async def always_fail():
    calls2["n"] += 1
    raise OSError("всегда")


try:
    asyncio.run(retry.with_retry(always_fail, attempts=2, delay=0.01))
    raise AssertionError("должно было бросить RetryError")
except retry.RetryError:
    check(calls2["n"] == 2, f"исчерпаны попытки: {calls2}")
check(retry.dedupe_key("  Ошибка  ") == "Ошибка", "ключ дедупликации")

# ──────────────── приёмник уведомлений ────────────────
class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, body, **kwargs):
        self.sent.append((chat_id, body, kwargs))
        return


tmpdir = Path(tempfile.mkdtemp(prefix="ha-bot-v15-"))
try:
    server = notify.NotifyServer(
        "127.0.0.1", 8099, "secret", FakeBot(), lambda: {111, 222}, "ru"
    )
    check(server.token == "secret", "токен приёмника")
    check(server.take_roundtrip("нет") is None, "нет результата roundtrip")

    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    app = web.Application()
    app.router.add_post("/notify", server._handle_notify)
    async def run_client():
        async with TestClient(TestServer(app)) as client:
            # без токена
            resp = await client.post("/notify", json={"text": "привет"})
            check(resp.status == 401, f"без токена — 401: {resp.status}")
            # неверный токен
            resp = await client.post("/notify", json={"text": "привет"},
                                     headers={"Authorization": "Bearer wrong"})
            check(resp.status == 401, "неверный токен — 401")
            # верный токен
            resp = await client.post("/notify", json={"text": "привет", "marker": "m1"},
                                     headers={"Authorization": "Bearer secret"})
            check(resp.status == 200, f"с верным токеном — 200: {resp.status}")
            data = await resp.json()
            check(data["ok"] is True and data["sent"] == 2, f"отправлено обоим: {data}")
            # конкретные чаты
            resp = await client.post("/notify", json={"text": "личное", "chat_ids": [111]},
                                     headers={"Authorization": "Bearer secret"})
            data = await resp.json()
            check(data["sent"] == 1, "chat_ids ограничивает доставку")
            # без text
            resp = await client.post("/notify", json={"foo": 1},
                                     headers={"Authorization": "Bearer secret"})
            check(resp.status == 400, "без text — 400")
            # маркер вернулся
            rt = server.take_roundtrip("m1")
            check(rt is not None and rt["sent"] == 2, f"roundtrip записан: {rt}")

    asyncio.run(run_client())
finally:
    shutil.rmtree(tmpdir, ignore_errors=True)

# ──────────────── конфигурация ────────────────
check(_parse_ids("1,2") == frozenset({1, 2}), "ID из конфигурации")
os.environ["TELEGRAM_BOT_TOKEN"] = "t"
os.environ["ALLOW_ALL_USERS"] = "1"
cfg = Config.load()
check(cfg.allow_all_users is True, "ALLOW_ALL_USERS")
os.environ["DEFAULT_LANG"] = "en"
check(Config.load().default_lang == "en", "DEFAULT_LANG")
os.environ.pop("DEFAULT_LANG")
os.environ["NOTIFY_PORT"] = "8099"
os.environ["NOTIFY_TOKEN"] = "x"
cfg = Config.load()
check(cfg.notify_port == 8099 and cfg.notify_token == "x", "параметры приёмника")
os.environ.pop("NOTIFY_PORT")
os.environ.pop("NOTIFY_TOKEN")
os.environ.pop("ALLOW_ALL_USERS")

print(f"OK: {_checks} проверок пройдено")
