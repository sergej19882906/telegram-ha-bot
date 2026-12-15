"""Маршрутизация: команды, callback-кнопки, доступ, поиск, действия."""

from __future__ import annotations

import asyncio
import logging
import os
import time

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
)

from . import actions, alerts, cards, energy, keyboards, logbook, timers, watcher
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
    """Пускает только Telegram ID из ALLOWED_USER_IDS (пусто — доступ всем)."""

    async def __call__(self, handler, event, data):  # noqa: ANN001
        cfg: Config | None = data.get("cfg")
        user = getattr(event, "from_user", None)
        if cfg is None or not cfg.allowed_user_ids:
            return await handler(event, data)
        if user is None or user.id not in cfg.allowed_user_ids:
            if isinstance(event, CallbackQuery):
                await event.answer("🚫 Нет доступа", show_alert=True)
            elif isinstance(event, Message):
                uid = user.id if user else "?"
                await event.answer(
                    "🚫 Доступ закрыт.\n\n"
                    f"Ваш Telegram ID: <code>{uid}</code>\n"
                    "Добавьте его в ALLOWED_USER_IDS в .env и перезапустите бота."
                )
            return None
        return await handler(event, data)


router.message.outer_middleware(AuthMiddleware())
router.callback_query.outer_middleware(AuthMiddleware())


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
    text: str,
    kb: InlineKeyboardMarkup,
) -> None:
    """Показать экран: правкой существующего сообщения либо новым сообщением."""
    if target_cb is not None:
        msg = target_cb.message
        if isinstance(msg, Message):
            try:
                await msg.edit_text(text, reply_markup=kb)
                return
            except TelegramBadRequest as e:
                if "message is not modified" in str(e).lower():
                    return
                log.warning("Не удалось отредактировать сообщение: %s", e)
        chat_id = msg.chat.id if msg is not None else target_cb.from_user.id
        await target_cb.bot.send_message(
            chat_id, text, reply_markup=kb
        )
        return
    if target_msg is not None:
        await target_msg.answer(text, reply_markup=kb)


async def _home_or_error(message: Message, ha: HomeAssistantClient) -> None:
    try:
        text = await cards.main_menu_text(ha)
        kb = keyboards.main_menu()
    except HomeAssistantError as e:
        text = f"⚠️ <b>Home Assistant недоступен</b>\n\n{esc(str(e))}"
        kb = keyboards.error_kb(cbx.menu_cb())
    await message.answer(text, reply_markup=kb)


async def _prompt_search_chat(bot: Bot, chat_id: int) -> None:  # noqa: ANN001
    await bot.send_message(
        chat_id,
        "🔍 <b>Поиск устройств</b>\n\nВведите название или часть — например «люстра», «датчик», «кухня».",
    )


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


def _alert_spec(store: StateStore | None, entity_id: str) -> dict | None:
    """Активный порог для сущности (из state.json или alerts.json)."""
    if store is not None:
        spec = store.get_alerts().get(entity_id)
        if spec:
            return spec
    return alerts.load_file(_alerts_file()).get(entity_id)


def _alerts_file() -> str:
    return os.getenv("ALERTS_FILE") or "alerts.json"


def _timers_note(entity_id: str) -> str:
    """Человекочитаемая сводка по активным таймерам сущности."""
    items = timers.for_entity(entity_id)
    if not items:
        return ""
    parts = [f"выключение через {timers.fmt_remaining(t)}" for t in items]
    return "таймер: " + ", ".join(parts)


# ─────────────────────────── Команды и входящие ───────────────────────────


@router.message(CommandStart(), PRIVATE_CHAT)
async def cmd_start(message: Message, state: FSMContext, ha: HomeAssistantClient) -> None:
    await state.clear()
    await _home_or_error(message, ha)


@router.message(Command("search"), PRIVATE_CHAT)
async def cmd_search(message: Message, state: FSMContext) -> None:
    await state.set_state(SearchStates.waiting_query)
    await message.answer(
        "🔍 <b>Поиск устройств</b>\n\n"
        "Введите название или часть — например «люстра», «датчик», «кухня».",
    )


@router.message(Command("status"), PRIVATE_CHAT)
async def cmd_status(message: Message, cfg: Config, ha: HomeAssistantClient) -> None:
    uid = message.from_user.id if message.from_user else None
    try:
        text = await cards.tech_text(ha, cfg, time.monotonic() - START_TIME, user_id=uid)
        kb = keyboards.tech_kb()
    except HomeAssistantError as e:
        text = f"⚠️ <b>Home Assistant недоступен</b>\n\n{esc(str(e))}"
        kb = keyboards.error_kb(cbx.tech_cb())
    await message.answer(text, reply_markup=kb)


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
async def fallback(message: Message, state: FSMContext, ha: HomeAssistantClient) -> None:
    await state.clear()
    await _home_or_error(message, ha)


# ─────────────────────────── Callback-кнопки ───────────────────────────


@router.callback_query()
async def on_callback(
    cbq: CallbackQuery,
    cfg: Config,
    ha: HomeAssistantClient,
    store: StateStore,
    state: FSMContext,
) -> None:
    data = cbq.data or ""
    if data == cbx.KIND_NOOP:
        await cbq.answer()
        return
    try:
        parts = data.split("|")
        if data == cbx.KIND_MENU:
            await _show(cbq, None, await cards.main_menu_text(ha), keyboards.main_menu())
            await cbq.answer("🏠")
        elif data == cbx.KIND_TECH:
            uid = cbq.from_user.id if cbq.from_user else None
            await _show(
                cbq, None,
                await cards.tech_text(ha, cfg, time.monotonic() - START_TIME, user_id=uid),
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
            await handle_threshold(cbq, parts, ha, store)
        elif parts[0] == cbx.KIND_TIMER and len(parts) == 5:
            await handle_timer(cbq, parts, ha)
        elif parts[0] == cbx.KIND_SECTION and len(parts) == 3:
            await show_section(cbq, parts[1], int(parts[2]), ha)
            await cbq.answer()
        elif parts[0] in (cbx.KIND_VIEW, cbx.KIND_ACTION, cbx.KIND_CONFIRM):
            await handle_entity(cbq, parts, ha, cfg, store)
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
) -> None:
    states = await section_states(ha, section)
    await _show(cbq, None, cards.section_text(section, states, page), keyboards.section_kb(section, states, page))


async def render_entity(
    cbq: CallbackQuery,
    token: str,
    section: str,
    page: int,
    ha: HomeAssistantClient,
    store: StateStore | None = None,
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
    await _show(
        cbq, None,
        cards.entity_text(state, history=history, alert_spec=_alert_spec(store, eid),
                          timers_note=_timers_note(eid)),
        keyboards.entity_kb(
            state, section, page,
            watched=watcher.is_watched(eid, _chat_id(cbq)),
            alert_spec=_alert_spec(store, eid),
            timers_active=len(timers.for_entity(eid)),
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
        cards.entity_text(state, alert_spec=spec or None),
        keyboards.entity_kb(state, section, page, alert_spec=spec or None),
    )
    await cbq.answer(toast)


async def handle_timer(
    cbq: CallbackQuery,
    parts: list[str],
    ha: HomeAssistantClient,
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
        cards.entity_text(state, timers_note=_timers_note(eid)),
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
) -> None:
    kind = parts[0]
    if kind == cbx.KIND_VIEW and len(parts) == 4:
        _, token, section, page_raw = parts
        await render_entity(cbq, token, section, int(page_raw), ha, store)
        await cbq.answer()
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
            text = cards.entity_text(state) + "\n\n⚠️ <b>Нажмите ещё раз для подтверждения</b>"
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
                cards.entity_text(state),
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
                cards.entity_text(state),
                keyboards.entity_kb(state, section, page, watched=watcher.is_watched(eid, _chat_id(cbq))),
            )
        await cbq.answer(toast or "✅ Готово")
        return

    await cbq.answer()
