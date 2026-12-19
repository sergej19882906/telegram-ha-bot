"""Двуязычность интерфейса: русский и английский.

Выбор языка — на пользователя (команда /lang), хранится в state.json.
По умолчанию берётся DEFAULT_LANG из .env.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)

LANGS = ("ru", "en")
DEFAULT_LANG = "ru"

# Ключи интерфейса. Не переведены состояния устройств в карточках —
# они остаются на русском (см. UPDATE_NOTES.md).
STRINGS: dict[str, dict[str, str]] = {
    "ru": {
        "menu.title": "🏠 {name}",
        "menu.online": "онлайн · HA {version}",
        "menu.lights": "💡 Свет: {state}",
        "menu.climate": "🌡 Дома: {temp}",
        "menu.locks": "🔒 Замки: {state}",
        "menu.power": "⚡ Нагрузка: {value}",
        "menu.battery": "🔋 Слабая батарея: {value}",
        "menu.problems": "⚠️ Недоступны: {count}",
        "menu.choose": "Выберите раздел 👇",
        "menu.search": "🔍 Поиск",
        "menu.energy": "⚡ Энергия",
        "menu.logbook": "📜 Журнал",
        "menu.turnoff": "🔌 Всё выключить",
        "menu.rooms": "🏠 Комнаты",
        "menu.status": "⚙️ Статус системы",
        "menu.refresh": "🔄 Обновить",
        "menu.back": "🏠 Меню",
        "btn.control": "🎛 Управление",
        "btn.states": "📋 Состояние",
        "btn.rooms": "🏠 Комнаты",
        "btn.macros": "⭐ Макросы",
        "btn.help": "ℹ️ Помощь",
        "btn.status": "⚙️ Статус",
        "btn.hint": "👇 Быстрые кнопки добавлены внизу чата",
        "btn.hidden": "⌨️ Нижнее меню скрыто. Вернуть: /start",
        "btn.placeholder": "Команда или «включи свет»",
        "section.empty": "Устройств этого типа пока нет.",
        "tech.title": "⚙️ <b>Статус системы</b>",
        "tech.home": "🏠 <b>{name}</b>",
        "tech.version": "🧩 Home Assistant: <code>{version}</code>",
        "tech.url": "🌐 <code>{url}</code>",
        "tech.latency": "📶 Задержка API: <b>{ms:.0f} мс</b>",
        "tech.entities": "📦 Сущностей: <b>{count}</b>",
        "tech.id": "🆔 Ваш Telegram ID: <code>{uid}</code>",
        "tech.bot": "🤖 Бот v{version} · аптайм {uptime}",
        "help.title": "ℹ️ <b>Команды</b>",
        "help.start": "/start — главное меню",
        "help.search": "/search — поиск устройств",
        "help.status": "/status — состояние Home Assistant",
        "help.on": "/on <имя> — включить",
        "help.off": "/off <имя> — выключить",
        "help.toggle": "/toggle <имя> — переключить",
        "help.set": "/set <имя> <значение> — яркость (%) или температура",
        "help.state": "/state [имя] — состояние устройств",
        "help.room": "/room <комната> — устройства в комнате",
        "help.scene": "/scene <имя> — запустить сцену",
        "help.timer": "/timer <минут> <имя> — выключить по таймеру",
        "help.timers": "/timers — активные таймеры",
        "help.alloff": "/alloff — выключить всё",
        "help.testnotify": "/testnotify — проверка доставки уведомлений",
        "help.lang": "/lang — сменить язык",
        "help.notfound": "🤷 Не нашёл: «{query}»",
        "help.ambiguous": "🤔 Нашлось несколько устройств — выберите:",
        "help.lang_set": "🌐 Язык интерфейса: {lang}",
        "lang.name": "Русский",
        "timers.title": "⏱ <b>Активные таймеры</b>",
        "timers.empty": "Активных таймеров нет.",
        "timers.item": "⏱ {name} — через {left}",
        "timers.cancelled": "⏱ Таймер отменён: {name}",
        "rooms.title": "🏠 <b>Комнаты</b>",
        "rooms.empty": "В Home Assistant нет комнат (area_registry).",
        "rooms.item": "{icon} {name} — {count} устр.",
        "rooms.device": "• {name} — {state}",
        "notify.ok": "✅ Уведомление отправлено",
        "notify.bad_token": "🚫 Неверный токен",
        "notify.bad_format": "⚠️ Ожидался JSON с полем text",
        "watchdog.ok": "✅ Сторож уведомлений работает, задержка {ms:.0f} мс",
        "watchdog.fail": "🚨 Сторож уведомлений: обрыв связи с HA ({error})",
        "watchdog.recovered": "✅ Сторож уведомлений восстановлен",
        "error.ha": "⚠️ <b>Home Assistant недоступен</b>\n\n{error}",
        "error.viewer": "🚫 <b>Только просмотр</b>\n\nУправление недоступно для вашей роли.",
        "error.no_access": "🚫 Доступ закрыт.\n\nВаш Telegram ID: <code>{uid}</code>",
        "state.title": "📋 <b>Состояние устройств</b>",
        "state.item": "{icon} {name} — {state}",
        "state.empty": "Устройств не найдено.",
    },
    "en": {
        "menu.title": "🏠 {name}",
        "menu.online": "online · HA {version}",
        "menu.lights": "💡 Lights: {state}",
        "menu.climate": "🌡 Home: {temp}",
        "menu.locks": "🔒 Locks: {state}",
        "menu.power": "⚡ Load: {value}",
        "menu.battery": "🔋 Low battery: {value}",
        "menu.problems": "⚠️ Unavailable: {count}",
        "menu.choose": "Pick a section 👇",
        "menu.search": "🔍 Search",
        "menu.energy": "⚡ Energy",
        "menu.logbook": "📜 Logbook",
        "menu.turnoff": "🔌 All off",
        "menu.rooms": "🏠 Rooms",
        "menu.status": "⚙️ System status",
        "menu.refresh": "🔄 Refresh",
        "menu.back": "🏠 Menu",
        "btn.control": "🎛 Control",
        "btn.states": "📋 States",
        "btn.rooms": "🏠 Rooms",
        "btn.macros": "⭐ Macros",
        "btn.help": "ℹ️ Help",
        "btn.status": "⚙️ Status",
        "btn.hint": "👇 Quick buttons pinned at the bottom of the chat",
        "btn.hidden": "⌨️ Reply keyboard hidden. Restore with /start",
        "btn.placeholder": "A command or “turn on the lights”",
        "section.empty": "No devices of this type yet.",
        "tech.title": "⚙️ <b>System status</b>",
        "tech.home": "🏠 <b>{name}</b>",
        "tech.version": "🧩 Home Assistant: <code>{version}</code>",
        "tech.url": "🌐 <code>{url}</code>",
        "tech.latency": "📶 API latency: <b>{ms:.0f} ms</b>",
        "tech.entities": "📦 Entities: <b>{count}</b>",
        "tech.id": "🆔 Your Telegram ID: <code>{uid}</code>",
        "tech.bot": "🤖 Bot v{version} · uptime {uptime}",
        "help.title": "ℹ️ <b>Commands</b>",
        "help.start": "/start — main menu",
        "help.search": "/search — find devices",
        "help.status": "/status — Home Assistant status",
        "help.on": "/on <name> — turn on",
        "help.off": "/off <name> — turn off",
        "help.toggle": "/toggle <name> — toggle",
        "help.set": "/set <name> <value> — brightness (%) or temperature",
        "help.state": "/state [name] — device states",
        "help.room": "/room <room> — devices in a room",
        "help.scene": "/scene <name> — run a scene",
        "help.timer": "/timer <minutes> <name> — turn off later",
        "help.timers": "/timers — active timers",
        "help.alloff": "/alloff — turn everything off",
        "help.testnotify": "/testnotify — check notification delivery",
        "help.lang": "/lang — switch language",
        "help.notfound": "🤷 Not found: “{query}”",
        "help.ambiguous": "🤔 Several devices matched — pick one:",
        "help.lang_set": "🌐 Interface language: {lang}",
        "lang.name": "English",
        "timers.title": "⏱ <b>Active timers</b>",
        "timers.empty": "No active timers.",
        "timers.item": "⏱ {name} — in {left}",
        "timers.cancelled": "⏱ Timer cancelled: {name}",
        "rooms.title": "🏠 <b>Rooms</b>",
        "rooms.empty": "Home Assistant has no rooms (area_registry).",
        "rooms.item": "{icon} {name} — {count} devices",
        "rooms.device": "• {name} — {state}",
        "notify.ok": "✅ Notification sent",
        "notify.bad_token": "🚫 Invalid token",
        "notify.bad_format": "⚠️ Expected JSON with a text field",
        "watchdog.ok": "✅ Notification watchdog works, delay {ms:.0f} ms",
        "watchdog.fail": "🚨 Notification watchdog: link to HA broken ({error})",
        "watchdog.recovered": "✅ Notification watchdog recovered",
        "error.ha": "⚠️ <b>Home Assistant is unavailable</b>\n\n{error}",
        "error.viewer": "🚫 <b>View only</b>\n\nControl is not available for your role.",
        "error.no_access": "🚫 Access denied.\n\nYour Telegram ID: <code>{uid}</code>",
        "state.title": "📋 <b>Device states</b>",
        "state.item": "{icon} {name} — {state}",
        "state.empty": "No devices found.",
    },
}


def normalize(lang: str | None) -> str:
    """Привести код языка к поддерживаемому."""
    code = (lang or DEFAULT_LANG).strip().lower()[:2]
    return code if code in LANGS else DEFAULT_LANG


def t(key: str, lang: str = DEFAULT_LANG, **kwargs: Any) -> str:
    """Перевести ключ интерфейса; при отсутствии — вернуть сам ключ."""
    table = STRINGS.get(normalize(lang), STRINGS[DEFAULT_LANG])
    template = table.get(key) or STRINGS[DEFAULT_LANG].get(key) or key
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError):
        return template
