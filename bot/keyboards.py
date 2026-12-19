"""Inline-клавиатуры: главное меню, списки разделов, карточки устройств, поиск."""

from __future__ import annotations

import math

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from . import callbacks as cbx
from .alerts import presets_for
from .i18n import t as _t
from .icons import icon
from .sections import PAGE_SIZE, SECTION_ORDER, SECTION_TITLES
from .widgets import dot, fmt_num, short


def row_label(state: dict) -> str:
    """Подпись кнопки устройства в списке раздела."""
    eid = state.get("entity_id", "")
    domain = eid.split(".", 1)[0]
    attrs = state.get("attributes") or {}
    name = attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ")
    st = state.get("state", "unknown")
    ic = icon(state)
    if domain == "sensor" and st not in ("unavailable", "unknown"):
        unit = f" {attrs['unit']}" if attrs.get("unit") else ""
        value = short(f"{st}{unit}", 12)
        return f"{ic} {short(name, 18)} · {value}"
    return f"{ic} {short(name, 22)} {dot(st)}"


def main_menu() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for key in SECTION_ORDER:
        ic, title = SECTION_TITLES[key]
        b.button(text=f"{ic} {title}", callback_data=cbx.section_cb(key, 1))
    b.button(text="🔍 Поиск", callback_data=cbx.find_cb())
    b.button(text="⚡ Энергия", callback_data=cbx.energy_cb())
    b.button(text="📜 Журнал", callback_data=cbx.logbook_cb("all", 1))
    b.button(text="🔌 Всё выключить", callback_data=cbx.turnoff_cb())
    b.button(text="⚙️ Статус системы", callback_data=cbx.tech_cb())
    b.button(text="🔄 Обновить", callback_data=cbx.menu_cb())
    # 16 разделов по 2 в ряд + 6 кнопок-действий по 2 в ряд
    b.adjust(*([2] * 11))
    return b.as_markup()


def main_reply_kb(lang: str = "ru", mini_app_url: str = "") -> ReplyKeyboardMarkup:
    """Нижнее постоянное меню (ReplyKeyboard) — быстрые кнопки внизу чата."""
    rows = [
        [
            KeyboardButton(text=_t("btn.control", lang)),
            KeyboardButton(text=_t("btn.states", lang)),
        ],
        [
            KeyboardButton(text=_t("btn.rooms", lang)),
            KeyboardButton(text=_t("btn.macros", lang)),
        ],
        [
            KeyboardButton(text=_t("btn.help", lang)),
            KeyboardButton(text=_t("btn.status", lang)),
        ],
    ]
    if mini_app_url:
        rows.append([KeyboardButton(text=_t("btn.panel", lang), web_app=WebAppInfo(url=mini_app_url))])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        input_field_placeholder=_t("btn.placeholder", lang),
    )


def section_kb(section: str, states: list[dict], page: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    total = len(states)
    pages = max(1, math.ceil(total / PAGE_SIZE))
    page = min(max(1, page), pages)
    chunk = states[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]

    for s in chunk:
        b.button(text=row_label(s), callback_data=cbx.view_cb(s["entity_id"], section, page))
    sizes = [1] * len(chunk)
    if pages > 1:
        b.button(text="◀️", callback_data=cbx.section_cb(section, page - 1) if page > 1 else cbx.noop_cb())
        b.button(text=f"· {page}/{pages} ·", callback_data=cbx.noop_cb())
        b.button(text="▶️", callback_data=cbx.section_cb(section, page + 1) if page < pages else cbx.noop_cb())
        sizes.append(3)
    if sizes:
        b.adjust(*sizes)
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def search_kb(matches: list[dict]) -> InlineKeyboardMarkup:
    """Результаты поиска: до 10 сущностей, переход в карточку без раздела."""
    b = InlineKeyboardBuilder()
    for s in matches[:10]:
        b.button(text=row_label(s), callback_data=cbx.view_cb(s["entity_id"], "", 1))
    if matches:
        b.adjust(1)
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def entity_kb(
    state: dict,
    section: str,
    page: int,
    *,
    confirm: bool = False,
    watched: bool = False,
    alert_spec: dict | None = None,
    timers_active: int = 0,
    readonly: bool = False,
) -> InlineKeyboardMarkup:
    """Клавиатура карточки устройства. confirm=True — подтверждение (замки)."""
    eid = state["entity_id"]
    domain = eid.split(".", 1)[0]
    attrs = state.get("attributes") or {}
    st = state.get("state", "unknown")
    dead = st in ("unavailable", "unknown")
    rows: list[list[InlineKeyboardButton]] = []

    def B(text: str, action: str | None = None, arg: str = "") -> InlineKeyboardButton:
        if action is None:
            return InlineKeyboardButton(text=text, callback_data=cbx.noop_cb())
        return InlineKeyboardButton(
            text=text,
            callback_data=cbx.action_cb(eid, action, arg, section, page, confirm=confirm),
        )

    if not dead and not readonly:
        if domain == "light":
            rows.append([B("🔴 Выключить", "toggle") if st == "on" else B("🟢 Включить", "toggle")])
            if st == "on":
                raw_b = attrs.get("brightness")
                if raw_b is not None:
                    pct = max(1, min(100, round(int(raw_b) / 255 * 100)))
                    rows.append([B("➖", "bri", "-10"), B(f"{pct}%"), B("➕", "bri", "+10")])
                    rows.append([
                        B("25%", "bri", "25"), B("50%", "bri", "50"),
                        B("75%", "bri", "75"), B("100%", "bri", "100"),
                    ])
                modes = attrs.get("supported_color_modes") or []
                if "color_temp" in modes:
                    rows.append([
                        B("🌙 Тёплый", "ct", "2700"), B("☁️ Нейтр.", "ct", "4000"),
                        B("☀️ Холодный", "ct", "6500"),
                    ])
        elif domain in ("switch", "input_boolean", "siren", "valve"):
            rows.append([B("🔴 Выключить", "toggle") if st == "on" else B("🟢 Включить", "toggle")])
        elif domain == "fan":
            rows.append([B("⏹ Стоп", "toggle") if st == "on" else B("🟢 Пуск", "toggle")])
            if st == "on":
                rows.append([
                    B("25%", "bri", "25"), B("50%", "bri", "50"),
                    B("75%", "bri", "75"), B("100%", "bri", "100"),
                ])
        elif domain == "climate":
            tgt = attrs.get("temperature")
            tgt_label = fmt_num(tgt, "°") if tgt is not None else "—"
            rows.append([B("➖ 0.5°", "temp", "-0.5"), B(f"🎯 {tgt_label}"), B("➕ 0.5°", "temp", "+0.5")])
            available = attrs.get("hvac_modes") or []
            mode_defs = [
                ("auto", "🤖 Авто"), ("heat", "🔥 Обогрев"), ("cool", "❄️ Охлажд."),
                ("dry", "💨 Осушение"), ("fan_only", "🌬 Вентиляция"),
                ("heat_cool", "🔀 Обогрев+охл."), ("off", "⏹ Выкл"),
            ]
            mode_btns = [B(text, "hvac", mode) for mode, text in mode_defs if mode in available]
            for i in range(0, len(mode_btns), 3):
                rows.append(mode_btns[i:i + 3])
        elif domain == "cover":
            rows.append([
                B("⬆️ Открыть", "op", "open"), B("⏹ Стоп", "op", "stop"),
                B("⬇️ Закрыть", "op", "close"),
            ])
            if attrs.get("current_position") is not None:
                rows.append([B("25%", "pos", "25"), B("50%", "pos", "50"), B("75%", "pos", "75")])
        elif domain == "media_player":
            rows.append([B("⏮", "op", "prev"), B("⏯", "op", "playpause"), B("⏭", "op", "next")])
            rows.append([B("🔉", "op", "voldown"), B("🔊", "op", "volup"), B("🔇", "op", "mute")])
        elif domain == "lock":
            if st == "locked":
                rows.append([B("❗ Точно открыть?", "unlock") if confirm else B("🔓 Открыть", "ask", "unlock")])
            elif st == "unlocked":
                rows.append([B("🔒 Запереть", "lock")])
        elif domain == "automation":
            rows.append([B("⏸ Выключить", "toggle") if st == "on" else B("▶️ Включить", "toggle")])
            rows.append([B("⚡ Сработать сейчас", "run")])
        elif domain == "camera":
            rows.append([B("📷 Снимок", "snap")])
        elif domain in ("scene", "script"):
            rows.append([B("▶️ Запустить", "run")])
        elif domain == "button":
            rows.append([B("🔘 Нажать", "run")])
        elif domain == "vacuum":
            rows.append([
                B("▶️ Пуск", "op", "start"), B("⏸ Пауза", "op", "pause"),
                B("🏠 На базу", "op", "home"),
            ])

    if domain in ("sensor", "binary_sensor") and not dead and not readonly:
        rows.append([B("🔕 Не следить", "watch") if watched else B("🔔 Следить", "watch")])

    # пороги для числовых датчиков
    if domain == "sensor" and not dead and not readonly:
        presets = presets_for((attrs or {}).get("device_class"))
        if presets:
            title, above, below = presets[0]
            thr_btns: list[InlineKeyboardButton] = []
            if above is not None:
                thr_btns.append(InlineKeyboardButton(
                    text=f"⚠️ >{fmt_num(above)}",
                    callback_data=cbx.threshold_cb(eid, "above", fmt_num(above), section, page),
                ))
            if below is not None:
                thr_btns.append(InlineKeyboardButton(
                    text=f"⚠️ <{fmt_num(below)}",
                    callback_data=cbx.threshold_cb(eid, "below", fmt_num(below), section, page),
                ))
            if alert_spec:
                thr_btns.append(InlineKeyboardButton(
                    text="⛔ Убрать порог",
                    callback_data=cbx.threshold_cb(eid, "off", "0", section, page),
                ))
            if thr_btns:
                rows.append(thr_btns)

    # таймеры отключения
    if domain in ("light", "switch", "input_boolean", "fan") and not dead and not readonly:
        from .timers import DEFAULT_MINUTES

        rows.append([
            InlineKeyboardButton(
                text=f"⏱ {m} мин",
                callback_data=cbx.timer_cb(eid, m, section, page),
            )
            for m in DEFAULT_MINUTES
        ])
        if timers_active:
            rows.append([InlineKeyboardButton(
                text="⏱ Таймеры активны", callback_data=cbx.noop_cb(),
            )])

    if section:
        rows.append([
            InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.view_cb(eid, section, page)),
            InlineKeyboardButton(text="⬅️ К списку", callback_data=cbx.section_cb(section, page)),
        ])
    else:
        rows.append([
            InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.view_cb(eid, section, page)),
        ])
    rows.append([InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb())])

    b = InlineKeyboardBuilder()
    for r in rows:
        b.row(*r)
    return b.as_markup()


def turnoff_kb(any_on: bool) -> InlineKeyboardMarkup:
    """Клавиатура подтверждения массового выключения."""
    b = InlineKeyboardBuilder()
    if any_on:
        b.row(InlineKeyboardButton(text="❗ Да, выключить", callback_data=cbx.turnoff_go_cb()))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def presence_kb(people: list[dict], trackers: list[dict]) -> InlineKeyboardMarkup:
    """Люди — основными кнопками, трекеры устройств — отдельной группой."""
    b = InlineKeyboardBuilder()
    for p in people:
        b.button(
            text=f"👤 {short(p['name'], 22)} {'🏠' if p['state'] in ('home', 'home_') else '🚶'}",
            callback_data=cbx.view_cb(p["entity_id"], "presence", 1),
        )
    if people:
        b.adjust(1)
    for t in trackers[:10]:
        b.button(
            text=f"📍 {short(t['name'], 20)}",
            callback_data=cbx.view_cb(t["entity_id"], "presence", 1),
        )
    if trackers:
        b.adjust(1)
    b.row(InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.section_cb("presence", 1)))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def rooms_kb(rooms: list[dict]) -> InlineKeyboardMarkup:
    """Список комнат."""
    b = InlineKeyboardBuilder()
    for room in rooms:
        b.button(
            text=f"{room['icon']} {short(room['name'], 22)}",
            callback_data=cbx.room_cb(room["area_id"]),
        )
    if rooms:
        b.adjust(2)
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def room_devices_kb(room: dict) -> InlineKeyboardMarkup:
    """Устройства внутри комнаты."""
    b = InlineKeyboardBuilder()
    for item in room.get("items", []):
        pseudo = {
            "entity_id": item["entity_id"],
            "state": item.get("state", "unknown"),
            "attributes": {"friendly_name": item.get("name", item["entity_id"])},
        }
        b.button(
            text=f"{row_label(pseudo)}",
            callback_data=cbx.view_cb(item["entity_id"], "", 1),
        )
    if room.get("items"):
        b.adjust(1)
    b.row(InlineKeyboardButton(text="⬅️ Комнаты", callback_data=cbx.section_cb("rooms", 1)))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def timers_kb(items: dict) -> InlineKeyboardMarkup:
    """Список активных таймеров с кнопками отмены."""
    b = InlineKeyboardBuilder()
    for timer_id, spec in items.items():
        label_txt = short(str(spec.get("label") or spec.get("entity_id", "")), 22)
        left = short(_fmt_left(spec), 10)
        b.button(text=f"✖ {label_txt} ({left})", callback_data=cbx.timer_cancel_cb(timer_id))
    if items:
        b.adjust(1)
    b.row(InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.section_cb("timers", 1)))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def _fmt_left(spec: dict) -> str:
    from .timers import fmt_remaining

    return fmt_remaining(spec)


def macros_kb(macros: list[dict]) -> InlineKeyboardMarkup:
    """Кнопки макросов."""
    b = InlineKeyboardBuilder()
    for i, m in enumerate(macros):
        b.button(text=f"{m['icon']} {short(m['name'], 24)}", callback_data=cbx.macro_confirm_cb(i))
    if macros:
        b.adjust(1)
    b.row(InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.section_cb("macros", 1)))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def macro_confirm_kb(index: int, macro: dict) -> InlineKeyboardMarkup:
    """Подтверждение выполнения макроса."""
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text="✅ Выполнить", callback_data=cbx.macro_run_cb(index)),
        InlineKeyboardButton(text="❌ Отмена", callback_data=cbx.section_cb("macros", 1)),
    )
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def schedules_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.section_cb("schedules", 1)))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def calendar_kb(range_key: str, calendars: list[dict], calendar_id: str = "") -> InlineKeyboardMarkup:
    """Выбор периода и календаря."""
    from .calendar import RANGES

    b = InlineKeyboardBuilder()
    b.row(*[
        InlineKeyboardButton(
            text=f"{'• ' if k == range_key else ''}{title}",
            callback_data=cbx.calendar_cb(k, calendar_id, 1),
        )
        for k, (title, _d) in RANGES.items()
    ])
    if len(calendars) > 1:
        chips = [
            InlineKeyboardButton(
                text=f"{'• ' if str(c.get('entity_id')) == calendar_id else ''}{short(str(c.get('name') or c.get('entity_id')), 20)}",
                callback_data=cbx.calendar_cb(range_key, str(c.get("entity_id")), 1),
            )
            for c in calendars
        ]
        for i in range(0, len(chips), 2):
            b.row(*chips[i:i + 2])
    b.row(InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.calendar_cb(range_key, calendar_id, 1)))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def energy_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.energy_cb()))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def logbook_kb(key: str, page: int, pages: int) -> InlineKeyboardMarkup:
    """Фильтры журнала + пагинация."""
    b = InlineKeyboardBuilder()
    chips: list[InlineKeyboardButton] = []
    from .logbook import FILTERS

    for fkey, (title, _domains, _classes) in FILTERS.items():
        mark = "• " if fkey == key else ""
        chips.append(InlineKeyboardButton(
            text=f"{mark}{title}", callback_data=cbx.logbook_cb(fkey, 1),
        ))
    for i in range(0, len(chips), 3):
        b.row(*chips[i:i + 3])
    if pages > 1:
        b.row(
            InlineKeyboardButton(text="◀️", callback_data=cbx.logbook_cb(key, page - 1) if page > 1 else cbx.noop_cb()),
            InlineKeyboardButton(text=f"· {page}/{pages} ·", callback_data=cbx.noop_cb()),
            InlineKeyboardButton(text="▶️", callback_data=cbx.logbook_cb(key, page + 1) if page < pages else cbx.noop_cb()),
        )
    b.row(InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.logbook_cb(key, page)))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def tech_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="🔄 Обновить", callback_data=cbx.tech_cb()))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


def error_kb(retry_cb: str = "") -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="🔄 Повторить", callback_data=retry_cb or cbx.menu_cb()))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()
