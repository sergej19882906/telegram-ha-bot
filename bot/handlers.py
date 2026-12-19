"""Маршрутизация: команды, callback-кнопки, доступ, поиск, действия."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from aiogram import Bot, F, Router
from aiogram.dispatcher.middlewares.base import BaseMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from . import (
    actions,
    alerts,
    aliases,
    calendar,
    cards,
    commands,
    energy,
    i18n,
    keyboards,
    logbook,
    macros,
    nlp,
    presence,
    rooms,
    schedules,
    text,
    timers,
    watcher,
)
from . import callbacks as cbx
from .config import Config
from .ha import HomeAssistantClient, HomeAssistantError
from .sections import SECTION_DOMAINS
from .storage import StateStore
from .widgets import esc, short

log = logging.getLogger(__name__)
router = Router(name="main")

START_TIME = time.monotonic()

PRIVATE_CHAT = F.chat.type == "private"


class SearchStates(StatesGroup):
    waiting_query = State()


class AuthMiddleware(BaseMiddleware):
    """Роли: admin (управление) и viewer (только просмотр)."""

    async def __call__(self, handler, event, data):  # noqa: ANN001
        cfg: Config | None = data.get("cfg")
        user = getattr(event, "from_user", None)
        store = data.get("store")
        if cfg is None:
            return await handler(event, data)
        if not cfg.allowed_user_ids and not cfg.view_only_user_ids:
            data["role"] = "admin"
            data["lang"] = _user_lang(store, user, cfg)
            return await handler(event, data)
        if user is None:
            return None
        chat = getattr(event, "chat", None)
        if store is not None and chat is not None:
            store.add_chat(chat.id)
        if user.id in cfg.allowed_user_ids:
            data["role"] = "admin"
            data["lang"] = _user_lang(store, user, cfg)
            return await handler(event, data)
        if user.id in cfg.view_only_user_ids:
            data["role"] = "viewer"
            data["lang"] = _user_lang(store, user, cfg)
            return await handler(event, data)
        if isinstance(event, CallbackQuery):
            await event.answer("🚫 Нет доступа", show_alert=True)
        elif isinstance(event, Message):
            uid = user.id
            await event.answer(
                "🚫 Доступ закрыт.\n\n"
                f"Ваш Telegram ID: <code>{uid}</code>\n"
                "Добавьте его в ALLOWED_USER_IDS (управление) "
                "или VIEW_ONLY_USER_IDS (только просмотр) в .env и перезапустите бота."
            )
        return None


router.message.outer_middleware(AuthMiddleware())
router.callback_query.outer_middleware(AuthMiddleware())
commands_router = Router(name="commands")
commands_router.message.outer_middleware(AuthMiddleware())


def _user_lang(store: Any, user: Any, cfg: Config) -> str:
    """Язык пользователя: сохранённый или по умолчанию."""
    if store is not None and user is not None:
        saved = store.get_lang(user.id)
        if saved:
            return i18n.normalize(saved)
    return i18n.normalize(cfg.default_lang)


# ─────────────────────────── Помощники ───────────────────────────


async def section_states(ha: HomeAssistantClient, section: str) -> list[dict]:
    """Сущности раздела, недоступные — в конец списка."""
    domains = SECTION_DOMAINS.get(section, ())
    states = [
        s for s in await ha.states()
        if s.get("entity_id", "").split(".", 1)[0] in domains
    ]
    return sorted(
        states,
        key=lambda s: (
            s.get("state") in ("unavailable", "unknown"),
            ((s.get("attributes") or {}).get("friendly_name") or s.get("entity_id", "")).lower(),
        ),
    )


def _chat_id(cbq: CallbackQuery) -> int:
    msg = cbq.message
    if msg is not None and getattr(msg, "chat", None) is not None:
        return msg.chat.id
    return cbq.from_user.id


async def _show(
    target_cb: CallbackQuery | None,
    target_msg: Message | None,
    body: str,
    kb: InlineKeyboardMarkup,
) -> None:
    """Показать экран: правкой существующего сообщения либо новым сообщением.

    Длинные тексты разбиваются на части под лимит Telegram.
    """
    parts = text.split_html(body)
    first, rest = (parts[0], parts[1:]) if parts else (body, [])
    if target_cb is not None:
        msg = target_cb.message
        if isinstance(msg, Message):
            try:
                await msg.edit_text(first, reply_markup=kb)
                for chunk in rest:
                    await target_cb.bot.send_message(msg.chat.id, chunk)
                return
            except TelegramBadRequest as e:
                if "message is not modified" in str(e).lower():
                    return
                log.warning("Не удалось отредактировать сообщение: %s", e)
        chat_id = msg.chat.id if msg is not None else target_cb.from_user.id
        await target_cb.bot.send_message(chat_id, first, reply_markup=kb)
        for chunk in rest:
            await target_cb.bot.send_message(chat_id, chunk)
        return
    if target_msg is not None:
        await target_msg.answer(first, reply_markup=kb)
        for chunk in rest:
            await target_msg.bot.send_message(target_msg.chat.id, chunk)


async def _home_or_error(message: Message, ha: HomeAssistantClient, lang: str = "ru") -> None:
    try:
        body = await cards.main_menu_text(ha, lang)
        kb = keyboards.main_menu()
    except HomeAssistantError as e:
        body = i18n.t("error.ha", lang, error=esc(str(e)))
        kb = keyboards.error_kb(cbx.menu_cb())
    await _show(None, message, body, kb)


async def _prompt_search_chat(bot: Bot, chat_id: int) -> None:  # noqa: ANN001
    await bot.send_message(
        chat_id,
        "🔍 <b>Поиск устройств</b>\n\nВведите название или часть — например «люстра», «датчик», «кухня».",
    )


def _reply_button_action(text: str, lang: str) -> str | None:
    """Какое действие запускает кнопка нижнего меню (или None)."""
    stripped = text.strip()
    for key, action in (
        ("btn.control", "control"), ("btn.states", "states"), ("btn.rooms", "rooms"),
        ("btn.macros", "macros"), ("btn.help", "help"), ("btn.status", "status"),
    ):
        if stripped == i18n.t(key, lang):
            return action
    return None


async def _send_help(message: Message, lang: str) -> None:
    keys = [
        "help.start", "help.search", "help.status", "help.on", "help.off", "help.toggle",
        "help.set", "help.state", "help.room", "help.scene", "help.timer", "help.timers",
        "help.alloff", "help.testnotify", "help.lang",
    ]
    lines = [i18n.t("help.title", lang)]
    lines += [f"• {i18n.t(k, lang)}" for k in keys]
    await message.answer("\n".join(lines))


async def _send_state_summary(
    message: Message,
    ha: HomeAssistantClient,
    lang: str,
    query: str,
) -> None:
    """Состояние одного устройства или всех."""
    states = await ha.states()
    if query:
        aliases_map = await aliases.get_aliases(ha)
        matches = commands.match_entities(states, query, aliases=aliases_map)
        if not matches:
            await message.answer(i18n.t("help.notfound", lang, query=query))
            return
        lines = [i18n.t("state.title", lang)] + commands.summarize(matches, limit=10)
    else:
        lines = [i18n.t("state.title", lang)] + commands.summarize(states, limit=20)
    await message.answer("\n".join(lines))


async def _send_rooms_overview(
    message: Message,
    ha: HomeAssistantClient,
    lang: str,
    query: str,
) -> None:
    """Список комнат или устройства конкретной комнаты."""
    items, error = await rooms.load_rooms(ha)
    if not query:
        await message.answer(cards.rooms_text(items, lang, error))
        return
    found = rooms.find_room(items, query)
    if not found:
        await message.answer(i18n.t("help.notfound", lang, query=query))
        return
    lines = [i18n.t("rooms.title", lang)]
    for room in found:
        lines.append(f"{room['icon']} <b>{esc(room['name'])}</b>")
        for item in room["items"]:
            lines.append(i18n.t("rooms.device", lang, name=esc(item["name"]), state=esc(item["state"])))
    await message.answer("\n".join(lines))


async def _turnoff_targets(ha: HomeAssistantClient) -> tuple[list[str], list[str]]:
    states = await ha.states()
    lights = [
        str(s.get("entity_id")) for s in states
        if s.get("entity_id", "").startswith("light.") and s.get("state") == "on"
    ]
    fans = [
        str(s.get("entity_id")) for s in states
        if s.get("entity_id", "").startswith("fan.") and s.get("state") == "on"
    ]
    return lights, fans


def _alert_spec(store: StateStore | None, entity_id: str, alerts_file: str = "alerts.json") -> dict | None:
    """Активный порог для сущности (из state.json или alerts.json)."""
    if store is not None:
        spec = store.get_alerts().get(entity_id)
        if spec:
            return spec
    return alerts.load_file(alerts_file).get(entity_id)


def _timers_note(entity_id: str) -> str:
    """Человекочитаемая сводка по активным таймерам сущности."""
    items = timers.for_entity(entity_id)
    if not items:
        return ""
    parts = [f"выключение через {timers.fmt_remaining(t)}" for t in items]
    return "таймер: " + ", ".join(parts)


# ─────────────────────────── Команды и входящие ───────────────────────────


@router.message(CommandStart(), PRIVATE_CHAT)
async def cmd_start(
    message: Message,
    state: FSMContext,
    ha: HomeAssistantClient,
    lang: str = "ru",
    cfg: Config | None = None,
) -> None:
    await state.clear()
    await _home_or_error(message, ha, lang)
    await _attach_reply_kb(message, lang, cfg.mini_app_url if cfg else "")


async def _attach_reply_kb(message: Message, lang: str, mini_app_url: str = "") -> None:
    """Показать нижнее постоянное меню (быстрые кнопки)."""
    try:
        await message.answer(
            i18n.t("btn.hint", lang),
            reply_markup=keyboards.main_reply_kb(lang, mini_app_url),
        )
    except Exception as e:
        log.warning("Не удалось показать нижнее меню: %s", e)


@router.message(Command("search"), PRIVATE_CHAT)
async def cmd_search(message: Message, state: FSMContext) -> None:
    await state.set_state(SearchStates.waiting_query)
    await message.answer(
        "🔍 <b>Поиск устройств</b>\n\n"
        "Введите название или часть — например «люстра», «датчик», «кухня».",
    )


@router.message(Command("status"), PRIVATE_CHAT)
async def cmd_status(message: Message, cfg: Config, ha: HomeAssistantClient, lang: str = "ru") -> None:
    uid = message.from_user.id if message.from_user else None
    try:
        body = await cards.tech_text(ha, cfg, time.monotonic() - START_TIME, user_id=uid, lang=lang)
        kb = keyboards.tech_kb()
    except HomeAssistantError as e:
        body = i18n.t("error.ha", lang, error=esc(str(e)))
        kb = keyboards.error_kb(cbx.tech_cb())
    await _show(None, message, body, kb)


@router.message(StateFilter(SearchStates.waiting_query), PRIVATE_CHAT)
async def search_query(message: Message, state: FSMContext, ha: HomeAssistantClient) -> None:
    await state.clear()
    query = (message.text or "").strip()
    if not query:
        await state.set_state(SearchStates.waiting_query)
        await message.answer("🔍 Введите текст для поиска 🙂")
        return
    ql = query.lower()
    scored: list[tuple[int, str, dict]] = []
    for s in await ha.states():
        attrs = s.get("attributes") or {}
        name = (attrs.get("friendly_name") or s.get("entity_id", "")).lower()
        eid = s.get("entity_id", "").lower()
        if ql in name or ql in eid:
            scored.append((0 if ql in name else 1, name, s))
    scored.sort(key=lambda x: (x[0], x[1]))
    matches = [s for _, _, s in scored]
    await message.answer(
        cards.search_text(query, matches),
        reply_markup=keyboards.search_kb(matches),
    )


@router.message(PRIVATE_CHAT)
async def fallback(
    message: Message,
    state: FSMContext,
    ha: HomeAssistantClient,
    cfg: Config,
    role: str = "admin",
    lang: str = "ru",
) -> None:
    await state.clear()
    text = (message.text or "").strip()

    # кнопки нижнего меню (ReplyKeyboard)
    action = _reply_button_action(text, lang)
    if action == "control":
        await _show(None, message, await cards.main_menu_text(ha, lang), keyboards.main_menu())
        return
    if action == "states":
        await _send_state_summary(message, ha, lang, query="")
        return
    if action == "rooms":
        await _send_rooms_overview(message, ha, lang, query="")
        return
    if action == "macros":
        items = macros.load(cfg.macros_file)
        await _show(None, message, macros.macros_text(items), keyboards.macros_kb(items))
        return
    if action == "help":
        await _send_help(message, lang)
        return
    if action == "status":
        body = await cards.tech_text(ha, cfg, time.monotonic() - START_TIME, lang=lang)
        await _show(None, message, body, keyboards.tech_kb())
        return

    if text and not text.startswith("/"):
        handled = await _handle_natural_language(message, text, ha, role, lang)
        if handled:
            return
    await _home_or_error(message, ha, lang)


async def _handle_natural_language(
    message: Message,
    text: str,
    ha: HomeAssistantClient,
    role: str,
    lang: str = "ru",
) -> bool:
    """Попробовать выполнить команду, набранную словами. True — обработано."""
    parsed = nlp.parse(text)
    if not parsed:
        return False

    intent = parsed.get("intent")
    if intent == "status":
        await message.answer(
            await cards.main_menu_text(ha, lang), reply_markup=keyboards.main_menu()
        )
        return True

    if role != "admin":
        await message.answer(i18n.t("error.viewer", lang))
        return True

    states = await ha.states()
    aliases_map = await aliases.get_aliases(ha)
    matches = nlp.resolve(states, parsed, aliases=aliases_map)
    if not matches:
        await message.answer(
            f"🤔 Не нашёл устройств под запрос: «{esc(short(text, 60))}»\n\n"
            "Уточните: «включи свет в гостиной», «выключи розетку чайник», «температура 22»."
        )
        return True
    if len(matches) > 1:
        await message.answer(
            f"🤔 Нашлось несколько устройств ({len(matches)}). Выберите:",
            reply_markup=keyboards.search_kb(matches),
        )
        return True

    target = matches[0]
    eid = str(target.get("entity_id"))
    name = (target.get("attributes") or {}).get("friendly_name") or eid
    domain = eid.split(".", 1)[0]

    if intent == "on":
        await ha.call_service(domain, "turn_on", entity_id=eid)
        text_out = f"✅ Включено: <b>{esc(name)}</b>"
    elif intent == "off":
        await ha.call_service(domain, "turn_off", entity_id=eid)
        text_out = f"✅ Выключено: <b>{esc(name)}</b>"
    elif intent == "open":
        service = "open_cover" if domain == "cover" else "turn_on"
        await ha.call_service(domain, service, entity_id=eid)
        text_out = f"✅ Открыто: <b>{esc(name)}</b>"
    elif intent == "close":
        service = "close_cover" if domain == "cover" else "turn_off"
        await ha.call_service(domain, service, entity_id=eid)
        text_out = f"✅ Закрыто: <b>{esc(name)}</b>"
    elif intent == "lock":
        await ha.call_service("lock", "lock", entity_id=eid)
        text_out = f"🔒 Заперто: <b>{esc(name)}</b>"
    elif intent == "unlock":
        await ha.call_service("lock", "unlock", entity_id=eid)
        text_out = f"🔓 Открыто: <b>{esc(name)}</b>"
    elif intent == "brightness":
        value = int(parsed.get("value") or 50)
        await ha.call_service("light", "turn_on", entity_id=eid, brightness_pct=value)
        text_out = f"✨ Яркость <b>{value}%</b>: {esc(name)}"
    elif intent == "temperature":
        value = float(parsed.get("value") or 22)
        await ha.call_service("climate", "set_temperature", entity_id=eid, temperature=value)
        text_out = f"🎯 Цель <b>{value}°</b>: {esc(name)}"
    else:
        return False

    await message.answer(text_out)
    return True


# ─────────────────────────── Callback-кнопки ───────────────────────────


@router.callback_query()
async def on_callback(
    cbq: CallbackQuery,
    cfg: Config,
    ha: HomeAssistantClient,
    store: StateStore,
    state: FSMContext,
    role: str = "admin",
    lang: str = "ru",
) -> None:
    data = cbq.data or ""
    if data == cbx.KIND_NOOP:
        await cbq.answer()
        return
    try:
        parts = data.split("|")
        if data == cbx.KIND_MENU:
            await _show(cbq, None, await cards.main_menu_text(ha, lang), keyboards.main_menu())
            await cbq.answer("🏠")
        elif data == cbx.KIND_TECH:
            uid = cbq.from_user.id if cbq.from_user else None
            await _show(
                cbq, None,
                await cards.tech_text(ha, cfg, time.monotonic() - START_TIME, user_id=uid, lang=lang),
                keyboards.tech_kb(),
            )
            await cbq.answer("⚙️")
        elif data == cbx.KIND_FIND:
            await state.set_state(SearchStates.waiting_query)
            await _prompt_search_chat(cbq.bot, _chat_id(cbq))
            await cbq.answer("🔍")
        elif data == cbx.KIND_TURNOFF:
            lights, fans = await _turnoff_targets(ha)
            await _show(cbq, None, cards.turnoff_text(len(lights), len(fans)), keyboards.turnoff_kb(bool(lights or fans)))
            await cbq.answer()
        elif data == cbx.KIND_TURNOFF_GO:
            if role != "admin":
                await cbq.answer("🚫 Только просмотр", show_alert=True)
                return
            n_lights, n_fans = await actions.turn_off_all(ha)
            await asyncio.sleep(cfg.state_refresh_delay)
            await _show(cbq, None, await cards.main_menu_text(ha), keyboards.main_menu())
            await cbq.answer(f"✅ Выключено: {n_lights + n_fans}")
        elif data == cbx.KIND_ENERGY:
            await show_energy(cbq, ha)
            await cbq.answer("⚡")
        elif parts[0] == cbx.KIND_LOGBOOK and len(parts) == 3:
            await show_logbook(cbq, parts[1], int(parts[2]), ha)
            await cbq.answer()
        elif parts[0] == cbx.KIND_THRESH and len(parts) == 6:
            await handle_threshold(cbq, parts, ha, store, lang)
        elif parts[0] == cbx.KIND_TIMER and len(parts) == 5:
            await handle_timer(cbq, parts, ha, lang)
        elif parts[0] == cbx.KIND_SECTION and len(parts) == 3:
            await show_section(cbq, parts[1], int(parts[2]), ha, cfg, lang)
            await cbq.answer()
        elif parts[0] == cbx.KIND_CALENDAR and len(parts) == 4:
            await show_calendar(cbq, parts[1], parts[2], ha)
            await cbq.answer()
        elif parts[0] == cbx.KIND_MACRO_CONFIRM and len(parts) == 2:
            await show_macro_confirm(cbq, int(parts[1]), cfg)
            await cbq.answer()
        elif parts[0] == cbx.KIND_MACRO_RUN and len(parts) == 2:
            await run_macro(cbq, int(parts[1]), cfg, role, ha)
        elif parts[0] == cbx.KIND_ROOM and len(parts) == 2:
            await show_room(cbq, parts[1], ha, lang)
            await cbq.answer()
        elif parts[0] == cbx.KIND_TIMER_CANCEL and len(parts) == 2:
            await cancel_timer(cbq, parts[1], lang)
        elif parts[0] in (cbx.KIND_VIEW, cbx.KIND_ACTION, cbx.KIND_CONFIRM):
            await handle_entity(cbq, parts, ha, cfg, store, role, lang)
        else:
            await cbq.answer()
    except HomeAssistantError as e:
        log.warning("Ошибка HA при обработке %r: %s", data, e)
        await _show(
            cbq, None,
            f"⚠️ <b>Проблема связи с Home Assistant</b>\n\n{esc(str(e))}",
            keyboards.error_kb(data),
        )
        try:
            await cbq.answer()
        except Exception:
            pass
    except Exception:
        log.exception("Необработанная ошибка при обработке %r", data)
        try:
            await cbq.answer("⚠️ Внутренняя ошибка, попробуйте ещё раз", show_alert=True)
        except Exception:
            pass
    finally:
        cbx.flush_state()


async def show_section(
    cbq: CallbackQuery,
    section: str,
    page: int,
    ha: HomeAssistantClient,
    cfg: Config,
    lang: str = "ru",
) -> None:
    """Раздел меню: обычный список устройств или особый экран."""
    if section == "macros":
        items = macros.load(cfg.macros_file)
        await _show(cbq, None, macros.macros_text(items), keyboards.macros_kb(items))
        return
    if section == "schedules":
        items = schedules.load(cfg.schedules_file)
        await _show(cbq, None, schedules.schedules_text(items), keyboards.schedules_kb())
        return
    if section == "calendar":
        await show_calendar(cbq, "today", "", ha)
        return
    if section == "presence":
        items = presence.collect(await ha.states())
        persons = [p for p in items if p["domain"] == "person"]
        trackers = [p for p in items if p["domain"] != "person"]
        await _show(
            cbq, None,
            presence.presence_text(await ha.states()),
            keyboards.presence_kb(persons, trackers),
        )
        return
    if section == "rooms":
        items, error = await rooms.load_rooms(ha)
        await _show(cbq, None, cards.rooms_text(items, lang, error), keyboards.rooms_kb(items))
        return
    states = await section_states(ha, section)
    await _show(cbq, None, cards.section_text(section, states, page, lang), keyboards.section_kb(section, states, page))


async def show_calendar(
    cbq: CallbackQuery,
    range_key: str,
    calendar_id: str,
    ha: HomeAssistantClient,
) -> None:
    """Карточка календаря за выбранный период."""
    calendars = await calendar.fetch_calendars(ha)
    start, end = calendar.period(range_key)
    events_by_calendar: dict[str, list[dict]] = {}
    for cal in calendars:
        eid = str(cal.get("entity_id") or cal.get("name") or "")
        if not eid:
            continue
        if calendar_id and eid != calendar_id and len(calendars) > 1:
            continue
        events = calendar.normalize(await calendar.fetch_events(ha, eid, start, end))
        if events:
            events_by_calendar[str(cal.get("name") or eid)] = events
    await _show(
        cbq, None,
        calendar.calendar_text(events_by_calendar, range_key),
        keyboards.calendar_kb(range_key, calendars, calendar_id),
    )


async def show_macro_confirm(cbq: CallbackQuery, index: int, cfg: Config) -> None:
    """Карточка подтверждения макроса."""
    items = macros.load(cfg.macros_file)
    if index < 0 or index >= len(items):
        await cbq.answer("⚠️ Макрос не найден")
        return
    macro = items[index]
    await _show(cbq, None, macros.describe(macro), keyboards.macro_confirm_kb(index, macro))


async def run_macro(cbq: CallbackQuery, index: int, cfg: Config, role: str, ha: HomeAssistantClient) -> None:
    """Выполнить макрос после подтверждения."""
    if role != "admin":
        await cbq.answer("🚫 Только просмотр", show_alert=True)
        return
    items = macros.load(cfg.macros_file)
    if index < 0 or index >= len(items):
        await cbq.answer("⚠️ Макрос не найден")
        return
    macro = items[index]
    states = await ha.states()
    results = await macros.run_macro(ha, macro, states)
    await _show(cbq, None, macros.format_result(macro, results), keyboards.macros_kb(items))
    ok = sum(1 for _, good in results if good)
    await cbq.answer(f"✅ Выполнено шагов: {ok}/{len(results)}")


async def render_entity(
    cbq: CallbackQuery,
    token: str,
    section: str,
    page: int,
    ha: HomeAssistantClient,
    store: StateStore | None = None,
    role: str = "admin",
    cfg: Config | None = None,
    lang: str = "ru",
) -> None:
    eid = cbx.resolve(token)
    if eid is None:
        if section:
            await show_section(cbq, section, page, ha)
        else:
            await _show(cbq, None, await cards.main_menu_text(ha), keyboards.main_menu())
        return
    state = await ha.state(eid)
    if state is None:
        await _show(
            cbq, None,
            "⚠️ <b>Устройство не найдено</b>\n\nВозможно, оно было удалено или переименовано.",
            keyboards.error_kb(cbx.view_cb(eid, section, page)),
        )
        return
    history = None
    if eid.split(".", 1)[0] == "sensor":
        try:
            history = await ha.history(eid, hours=24)
        except HomeAssistantError as e:
            log.warning("История для %s недоступна: %s", eid, e)
    readonly = role != "admin"
    domain = eid.split(".", 1)[0]
    alerts_file = cfg.alerts_file if cfg is not None else "alerts.json"
    if domain in ("person", "device_tracker"):
        person = presence.from_state(state)
        text = presence.person_text(person, await ha.states())
    else:
        text = cards.entity_text(
            state, history=history, alert_spec=_alert_spec(store, eid, alerts_file),
            timers_note=_timers_note(eid), lang=lang,
        )
    await _show(
        cbq, None,
        text,
        keyboards.entity_kb(
            state, section, page,
            watched=watcher.is_watched(eid, _chat_id(cbq)),
            alert_spec=_alert_spec(store, eid, alerts_file),
            timers_active=len(timers.for_entity(eid)),
            readonly=readonly,
        ),
    )


async def show_energy(cbq: CallbackQuery, ha: HomeAssistantClient) -> None:
    """Карточка энергии: текущее потребление и расход за сутки."""
    states = await ha.states()
    energy_sensors, power_sensors = energy.collect(states)
    ids = [
        str(s["entity_id"]) for s in (energy_sensors + power_sensors) if s.get("entity_id")
    ]
    stats = await energy.statistics(ha, ids, hours=24)
    await _show(cbq, None, energy.energy_text(states, stats), keyboards.energy_kb())


async def show_logbook(
    cbq: CallbackQuery,
    key: str,
    page: int,
    ha: HomeAssistantClient,
) -> None:
    """Журнал событий с фильтрами."""
    rows = await logbook.fetch(ha, hours=24)
    states = await ha.states()
    classes = {
        str(s.get("entity_id")): str((s.get("attributes") or {}).get("device_class", ""))
        for s in states
        if s.get("entity_id")
    }
    rows = logbook.filter_events(rows, key, classes)
    pages = max(1, (len(rows) + logbook.PAGE_SIZE - 1) // logbook.PAGE_SIZE)
    page = min(max(1, page), pages)
    await _show(
        cbq, None,
        logbook.logbook_text(rows, key, page),
        keyboards.logbook_kb(key, page, pages),
    )


async def handle_threshold(
    cbq: CallbackQuery,
    parts: list[str],
    ha: HomeAssistantClient,
    store: StateStore,
    lang: str = "ru",
) -> None:
    """Установить или снять порог датчика."""
    _, token, mode, value, section, page_raw = parts
    page = int(page_raw)
    eid = cbx.resolve(token)
    if eid is None:
        await cbq.answer("🔄 Список обновлён")
        return
    spec = dict(store.get_alerts().get(eid) or {})
    if mode == "off":
        store.remove_alert(eid)
        spec = {}
        toast = "⛔ Порог снят"
    else:
        spec[mode] = float(value)
        store.set_alert(eid, spec)
        toast = f"⚠️ Порог: {mode} {value}"
    store.flush()
    state = await ha.state(eid)
    if state is None:
        await cbq.answer("⚠️ Устройство не найдено", show_alert=True)
        return
    await _show(
        cbq, None,
        cards.entity_text(state, alert_spec=spec or None, lang=lang),
        keyboards.entity_kb(state, section, page, alert_spec=spec or None),
    )
    await cbq.answer(toast)


async def handle_timer(
    cbq: CallbackQuery,
    parts: list[str],
    ha: HomeAssistantClient,
    lang: str = "ru",
) -> None:
    """Запланировать отключение устройства."""
    _, token, minutes, section, page_raw = parts
    page = int(page_raw)
    eid = cbx.resolve(token)
    if eid is None:
        await cbq.answer("🔄 Список обновлён")
        return
    state = await ha.state(eid)
    if state is None:
        await cbq.answer("⚠️ Устройство не найдено", show_alert=True)
        return
    domain = eid.split(".", 1)[0]
    name = (state.get("attributes") or {}).get("friendly_name") or eid
    timers.schedule(eid, int(minutes), _chat_id(cbq), label=name, domain=domain)
    await _show(
        cbq, None,
        cards.entity_text(state, timers_note=_timers_note(eid), lang=lang),
        keyboards.entity_kb(state, section, page, timers_active=len(timers.for_entity(eid))),
    )
    await cbq.answer(f"⏱ Выключу через {minutes} мин")


async def _send_snapshot(cbq: CallbackQuery, eid: str, ha: HomeAssistantClient) -> None:
    state = await ha.state(eid)
    attrs = (state or {}).get("attributes") or {}
    name = attrs.get("friendly_name") or eid
    data = await ha.camera_snapshot(eid)
    if not data:
        await cbq.answer("⚠️ Снимок недоступен", show_alert=True)
        return
    await cbq.bot.send_photo(
        _chat_id(cbq),
        photo=BufferedInputFile(data, filename="snapshot.jpg"),
        caption=f"📷 <b>{esc(short(name, 40))}</b>",
    )
    await cbq.answer("📷 Снимок отправлен")


async def handle_entity(
    cbq: CallbackQuery,
    parts: list[str],
    ha: HomeAssistantClient,
    cfg: Config,
    store: StateStore | None = None,
    role: str = "admin",
    lang: str = "ru",
) -> None:
    kind = parts[0]
    if kind == cbx.KIND_VIEW and len(parts) == 4:
        _, token, section, page_raw = parts
        await render_entity(cbq, token, section, int(page_raw), ha, store, role, cfg, lang)
        await cbq.answer()
        return

    if kind in (cbx.KIND_ACTION, cbx.KIND_CONFIRM) and role != "admin":
        await cbq.answer("🚫 Только просмотр", show_alert=True)
        return

    if kind in (cbx.KIND_ACTION, cbx.KIND_CONFIRM) and len(parts) == 6:
        _, token, action, arg, section, page_raw = parts
        page = int(page_raw)
        eid = cbx.resolve(token)
        if eid is None:
            if section:
                await show_section(cbq, section, page, ha)
            else:
                await _show(cbq, None, await cards.main_menu_text(ha), keyboards.main_menu())
            await cbq.answer("🔄 Список обновлён")
            return

        if kind == cbx.KIND_ACTION and action == "ask":
            # первый шаг подтверждения (замки): показать кнопку «Точно открыть?»
            state = await ha.state(eid)
            if state is None:
                await cbq.answer("⚠️ Устройство не найдено", show_alert=True)
                return
            text = cards.entity_text(state, lang=lang) + "\n\n⚠️ <b>Нажмите ещё раз для подтверждения</b>"
            await _show(cbq, None, text, keyboards.entity_kb(state, section, page, confirm=True))
            await cbq.answer()
            return

        if action == "snap":
            await _send_snapshot(cbq, eid, ha)
            return

        if action == "watch":
            chat = _chat_id(cbq)
            if watcher.is_watched(eid, chat):
                watcher.unsubscribe(eid, chat)
                toast = "🔕 Слежение отключено"
            else:
                watcher.subscribe(eid, section, chat)
                toast = "🔔 Буду присылать изменения"
            state = await ha.state(eid)
            if state is None:
                await cbq.answer("⚠️ Устройство не найдено", show_alert=True)
                return
            await _show(
                cbq, None,
                cards.entity_text(state, lang=lang),
                keyboards.entity_kb(state, section, page, watched=watcher.is_watched(eid, chat)),
            )
            await cbq.answer(toast)
            return

        toast = await actions.apply_action(ha, eid, action, arg)
        await asyncio.sleep(cfg.state_refresh_delay)
        state = await ha.state(eid)
        if state is None:
            if section:
                await show_section(cbq, section, page, ha)
            else:
                await _show(cbq, None, await cards.main_menu_text(ha), keyboards.main_menu())
        else:
            await _show(
                cbq, None,
                cards.entity_text(state, lang=lang),
                keyboards.entity_kb(state, section, page, watched=watcher.is_watched(eid, _chat_id(cbq))),
            )
        await cbq.answer(toast or "✅ Готово")
        return

    await cbq.answer()


async def show_room(cbq: CallbackQuery, area_id: str, ha: HomeAssistantClient, lang: str = "ru") -> None:
    """Карточка комнаты с её устройствами."""
    items, error = await rooms.load_rooms(ha)
    match = next((r for r in items if r["area_id"] == area_id), None)
    if match is None:
        await _show(cbq, None, cards.rooms_text(items, lang, error), keyboards.rooms_kb(items))
        return
    await _show(cbq, None, cards.room_text(match, lang), keyboards.room_devices_kb(match))


async def cancel_timer(cbq: CallbackQuery, timer_id: str, lang: str = "ru") -> None:
    """Отменить активный таймер."""
    spec = timers.timers.get(timer_id)
    if spec is None:
        await cbq.answer("⏱ Таймер не найден")
        return
    label_txt = spec.get("label") or spec.get("entity_id", "")
    timers.cancel(timer_id)
    await _show(cbq, None, i18n.t("timers.cancelled", lang, name=esc(str(label_txt))),
                keyboards.timers_kb(timers.timers))
    await cbq.answer("⏱ Отменено")


# ─────────────────────────── Команды с аргументами ───────────────────────────


def _require_admin(role: str, message: Message, lang: str) -> bool:
    """Проверить роль; если нельзя — сообщить и вернуть False."""
    if role == "admin":
        return True
    message.answer(i18n.t("error.viewer", lang))
    return False


@commands_router.message(Command("help"), PRIVATE_CHAT)
async def cmd_help(message: Message, lang: str = "ru") -> None:
    await _send_help(message, lang)


@commands_router.message(Command("menu"), PRIVATE_CHAT)
async def cmd_menu(
    message: Message,
    ha: HomeAssistantClient,
    lang: str = "ru",
    cfg: Config | None = None,
) -> None:
    """Inline-меню в сообщении + нижнее быстрое меню."""
    await _home_or_error(message, ha, lang)
    await _attach_reply_kb(message, lang, cfg.mini_app_url if cfg else "")


@commands_router.message(Command("hide"), PRIVATE_CHAT)
async def cmd_hide(message: Message, lang: str = "ru") -> None:
    """Скрыть нижнее меню кнопок."""
    await message.answer(i18n.t("btn.hidden", lang), reply_markup=ReplyKeyboardRemove())


@commands_router.message(Command("lang"), PRIVATE_CHAT)
async def cmd_lang(message: Message, store: StateStore, cfg: Config, lang: str = "ru") -> None:
    """Переключить язык интерфейса для пользователя."""
    new_lang = "en" if lang == "ru" else "ru"
    uid = message.from_user.id if message.from_user else 0
    store.set_lang(uid, new_lang)
    store.flush()
    await message.answer(i18n.t("help.lang_set", new_lang, lang=i18n.t("lang.name", new_lang)))


@commands_router.message(Command("on", "off", "toggle"), PRIVATE_CHAT)
async def cmd_switch(
    message: Message,
    ha: HomeAssistantClient,
    role: str = "admin",
    lang: str = "ru",
) -> None:
    """Включить/выключить/переключить устройство по имени."""
    if not _require_admin(role, message, lang):
        return
    raw = (message.text or "").split(maxsplit=1)
    action = raw[0].lstrip("/").lower() if raw else "toggle"
    query = raw[1].strip() if len(raw) > 1 else ""
    if not query:
        await message.answer(i18n.t("help.notfound", lang, query="—"))
        return
    states = await ha.states()
    aliases_map = await aliases.get_aliases(ha)
    matches = commands.match_entities(states, query, aliases=aliases_map)
    if not matches:
        await message.answer(i18n.t("help.notfound", lang, query=query))
        return
    if len(matches) > 1:
        await message.answer(
            i18n.t("help.ambiguous", lang), reply_markup=keyboards.search_kb(matches)
        )
        return
    state = matches[0]
    eid = str(state.get("entity_id"))
    if action == "on":
        await ha.call_service(eid.split(".", 1)[0], "turn_on", entity_id=eid)
    elif action == "off":
        await ha.call_service(eid.split(".", 1)[0], "turn_off", entity_id=eid)
    else:
        await ha.call_service("homeassistant", "toggle", entity_id=eid)
    await message.answer(f"✅ {commands.entity_label(state)} — {action}")


@commands_router.message(Command("set"), PRIVATE_CHAT)
async def cmd_set(
    message: Message,
    ha: HomeAssistantClient,
    role: str = "admin",
    lang: str = "ru",
) -> None:
    """Яркость света (%) или температура климата."""
    if not _require_admin(role, message, lang):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await message.answer(i18n.t("help.set", lang))
        return
    query, raw_value = parts[1], parts[2]
    value = commands.parse_number(raw_value)
    if value is None:
        await message.answer(i18n.t("help.notfound", lang, query=raw_value))
        return
    states = await ha.states()
    matches = commands.match_entities(states, query)
    if not matches:
        await message.answer(i18n.t("help.notfound", lang, query=query))
        return
    if len(matches) > 1:
        await message.answer(
            i18n.t("help.ambiguous", lang), reply_markup=keyboards.search_kb(matches)
        )
        return
    state = matches[0]
    eid = str(state.get("entity_id"))
    domain = eid.split(".", 1)[0]
    if domain == "light":
        await ha.call_service("light", "turn_on", entity_id=eid, brightness_pct=int(value))
        await message.answer(f"✨ {commands.entity_label(state)} — {int(value)}%")
    elif domain == "climate":
        await ha.call_service("climate", "set_temperature", entity_id=eid, temperature=value)
        await message.answer(f"🎯 {commands.entity_label(state)} — {commands.format_temp(value)}")
    else:
        await message.answer(i18n.t("help.set", lang))


@commands_router.message(Command("state"), PRIVATE_CHAT)
async def cmd_state(message: Message, ha: HomeAssistantClient, lang: str = "ru") -> None:
    """Состояние одного устройства или всех."""
    states = await ha.states()
    raw = (message.text or "").split(maxsplit=1)
    query = raw[1].strip() if len(raw) > 1 else ""
    if query:
        matches = commands.match_entities(states, query)
        if not matches:
            await message.answer(i18n.t("help.notfound", lang, query=query))
            return
        lines = [i18n.t("state.title", lang)] + commands.summarize(matches, limit=10)
    else:
        lines = [i18n.t("state.title", lang)] + commands.summarize(states, limit=20)
    await message.answer("\n".join(lines))


@commands_router.message(Command("room"), PRIVATE_CHAT)
async def cmd_room(message: Message, ha: HomeAssistantClient, lang: str = "ru") -> None:
    """Устройства в комнате."""
    raw = (message.text or "").split(maxsplit=1)
    query = raw[1].strip() if len(raw) > 1 else ""
    items, error = await rooms.load_rooms(ha)
    if not query:
        await message.answer(cards.rooms_text(items, lang, error))
        return
    found = rooms.find_room(items, query)
    if not found:
        await message.answer(i18n.t("help.notfound", lang, query=query))
        return
    lines = [i18n.t("rooms.title", lang)]
    for room in found:
        lines.append(f"{room['icon']} <b>{esc(room['name'])}</b>")
        for item in room["items"]:
            lines.append(i18n.t("rooms.device", lang, name=esc(item["name"]), state=esc(item["state"])))
    await message.answer("\n".join(lines))


@commands_router.message(Command("scene"), PRIVATE_CHAT)
async def cmd_scene(
    message: Message,
    ha: HomeAssistantClient,
    role: str = "admin",
    lang: str = "ru",
) -> None:
    """Запустить сцену или скрипт по имени."""
    if not _require_admin(role, message, lang):
        return
    raw = (message.text or "").split(maxsplit=1)
    query = raw[1].strip() if len(raw) > 1 else ""
    if not query:
        await message.answer(i18n.t("help.notfound", lang, query="—"))
        return
    states = await ha.states()
    matches = commands.match_entities(states, query, domains=("scene", "script"))
    if not matches:
        await message.answer(i18n.t("help.notfound", lang, query=query))
        return
    if len(matches) > 1:
        await message.answer(
            i18n.t("help.ambiguous", lang), reply_markup=keyboards.search_kb(matches)
        )
        return
    state = matches[0]
    eid = str(state.get("entity_id"))
    await ha.call_service(eid.split(".", 1)[0], "turn_on", entity_id=eid)
    await message.answer(f"🎬 {commands.entity_label(state)}")


@commands_router.message(Command("timer"), PRIVATE_CHAT)
async def cmd_timer(
    message: Message,
    ha: HomeAssistantClient,
    role: str = "admin",
    lang: str = "ru",
) -> None:
    """Поставить таймер выключения: /timer 30 свет на кухне."""
    if not _require_admin(role, message, lang):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await message.answer(i18n.t("help.timer", lang))
        return
    minutes = commands.parse_number(parts[1])
    if minutes is None or minutes <= 0:
        await message.answer(i18n.t("help.notfound", lang, query=parts[1]))
        return
    states = await ha.states()
    matches = commands.match_entities(states, parts[2])
    if not matches:
        await message.answer(i18n.t("help.notfound", lang, query=parts[2]))
        return
    if len(matches) > 1:
        await message.answer(
            i18n.t("help.ambiguous", lang), reply_markup=keyboards.search_kb(matches)
        )
        return
    state = matches[0]
    eid = str(state.get("entity_id"))
    timers.schedule(eid, int(minutes), message.chat.id, label=commands.entity_label(state),
                    domain=eid.split(".", 1)[0])
    await message.answer(f"⏱ {commands.entity_label(state)} — выключу через {int(minutes)} мин")


@commands_router.message(Command("timers"), PRIVATE_CHAT)
async def cmd_timers(message: Message, lang: str = "ru") -> None:
    """Список активных таймеров."""
    items = timers.timers
    if not items:
        await message.answer(i18n.t("timers.empty", lang))
        return
    lines = [i18n.t("timers.title", lang)]
    for spec in items.values():
        label_txt = spec.get("label") or spec.get("entity_id", "")
        lines.append(
            i18n.t("timers.item", lang, name=esc(str(label_txt)), left=timers.fmt_remaining(spec))
        )
    await message.answer("\n".join(lines), reply_markup=keyboards.timers_kb(items))


@commands_router.message(Command("alloff"), PRIVATE_CHAT)
async def cmd_alloff(message: Message, ha: HomeAssistantClient, lang: str = "ru") -> None:
    """Подтверждение массового выключения."""
    lights, fans = await _turnoff_targets(ha)
    await message.answer(
        cards.turnoff_text(len(lights), len(fans)),
        reply_markup=keyboards.turnoff_kb(bool(lights or fans)),
    )


@commands_router.message(Command("testnotify"), PRIVATE_CHAT)
async def cmd_testnotify(message: Message, lang: str = "ru") -> None:
    """Проверка доставки уведомлений бот → Telegram."""
    await message.answer(i18n.t("notify.ok", lang))
