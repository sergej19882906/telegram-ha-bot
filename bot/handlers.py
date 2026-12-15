"""Маршрутизация: команды, callback-кнопки, доступ, поиск, действия."""

from __future__ import annotations

import asyncio
import logging
import time

from aiogram import F, Router
from aiogram.dispatcher.middlewares.base import BaseMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardMarkup,
    Message,
)

from . import callbacks as cbx
from . import cards, keyboards, watcher
from .config import Config
from .ha import HomeAssistantClient, HomeAssistantError
from .sections import SECTION_DOMAINS
from .widgets import esc, fmt_num, short

log = logging.getLogger(__name__)
router = Router(name="main")

START_TIME = time.monotonic()
NO_PREVIEW = {"is_disabled": True}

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
            return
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
                await msg.edit_text(text, reply_markup=kb, link_preview_options=NO_PREVIEW)
                return
            except TelegramBadRequest as e:
                if "message is not modified" in str(e).lower():
                    return
                log.warning("Не удалось отредактировать сообщение: %s", e)
        chat_id = msg.chat.id if msg is not None else target_cb.from_user.id
        await target_cb.bot.send_message(
            chat_id, text, reply_markup=kb, link_preview_options=NO_PREVIEW
        )
        return
    if target_msg is not None:
        await target_msg.answer(text, reply_markup=kb, link_preview_options=NO_PREVIEW)


async def _home_or_error(message: Message, ha: HomeAssistantClient) -> None:
    try:
        text = await cards.main_menu_text(ha)
        kb = keyboards.main_menu()
    except HomeAssistantError as e:
        text = f"⚠️ <b>Home Assistant недоступен</b>\n\n{esc(str(e))}"
        kb = keyboards.error_kb(cbx.menu_cb())
    await message.answer(text, reply_markup=kb, link_preview_options=NO_PREVIEW)


async def _prompt_search_chat(bot, chat_id: int, user_id: int) -> None:  # noqa: ANN001
    key = StorageKey(user_id=user_id, chat_id=chat_id, bot_id=bot.id)
    ctx = FSMContext(bot=bot, key=key)
    await ctx.set_state(SearchStates.waiting_query)
    await bot.send_message(
        chat_id,
        "🔍 <b>Поиск устройств</b>\n\nВведите название или часть — например «люстра», «датчик», «кухня».",
    )


async def _turnoff_targets(ha: HomeAssistantClient) -> tuple[list[str], list[str]]:
    states = await ha.states()
    lights = [
        s.get("entity_id") for s in states
        if s.get("entity_id", "").startswith("light.") and s.get("state") == "on"
    ]
    fans = [
        s.get("entity_id") for s in states
        if s.get("entity_id", "").startswith("fan.") and s.get("state") == "on"
    ]
    return lights, fans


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
    await message.answer(text, reply_markup=kb, link_preview_options=NO_PREVIEW)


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
        link_preview_options=NO_PREVIEW,
    )


@router.message(PRIVATE_CHAT)
async def fallback(message: Message, state: FSMContext, ha: HomeAssistantClient) -> None:
    await state.clear()
    await _home_or_error(message, ha)


# ─────────────────────────── Callback-кнопки ───────────────────────────


@router.callback_query()
async def on_callback(cbq: CallbackQuery, cfg: Config, ha: HomeAssistantClient) -> None:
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
            await _prompt_search_chat(cbq.bot, _chat_id(cbq), cbq.from_user.id)
            await cbq.answer("🔍")
        elif data == cbx.KIND_TURNOFF:
            lights, fans = await _turnoff_targets(ha)
            await _show(cbq, None, cards.turnoff_text(len(lights), len(fans)), keyboards.turnoff_kb(bool(lights or fans)))
            await cbq.answer()
        elif data == cbx.KIND_TURNOFF_GO:
            lights, fans = await _turnoff_targets(ha)
            n = 0
            if lights:
                await ha.call_service("light", "turn_off", entity_id=lights)
                n += len(lights)
            if fans:
                await ha.call_service("fan", "turn_off", entity_id=fans)
                n += len(fans)
            await asyncio.sleep(cfg.state_refresh_delay)
            await _show(cbq, None, await cards.main_menu_text(ha), keyboards.main_menu())
            await cbq.answer(f"✅ Выключено: {n}")
        elif parts[0] == cbx.KIND_SECTION and len(parts) == 3:
            await show_section(cbq, parts[1], int(parts[2]), ha)
            await cbq.answer()
        elif parts[0] in (cbx.KIND_VIEW, cbx.KIND_ACTION, cbx.KIND_CONFIRM):
            await handle_entity(cbq, parts, ha, cfg)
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
        cards.entity_text(state, history=history),
        keyboards.entity_kb(state, section, page, watched=watcher.is_watched(eid, _chat_id(cbq))),
    )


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
        link_preview_options=NO_PREVIEW,
    )
    await cbq.answer("📷 Снимок отправлен")


async def handle_entity(
    cbq: CallbackQuery,
    parts: list[str],
    ha: HomeAssistantClient,
    cfg: Config,
) -> None:
    kind = parts[0]
    if kind == cbx.KIND_VIEW and len(parts) == 4:
        _, token, section, page = parts
        await render_entity(cbq, token, section, int(page), ha)
        await cbq.answer()
        return

    if kind in (cbx.KIND_ACTION, cbx.KIND_CONFIRM) and len(parts) == 6:
        _, token, action, arg, section, page = parts
        page = int(page)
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

        toast = await apply_action(ha, eid, action, arg)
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


# ─────────────────────────── Действия ───────────────────────────


async def apply_action(ha: HomeAssistantClient, eid: str, action: str, arg: str) -> str:
    """Выполнить действие над сущностью и вернуть текст-уведомление."""
    domain = eid.split(".", 1)[0]
    state = await ha.state(eid)
    if state is None:
        return "⚠️ Устройство не найдено"
    attrs = state.get("attributes") or {}

    if action == "toggle":
        await ha.call_service("homeassistant", "toggle", entity_id=eid)
        return "✅ Переключено"

    if action == "bri":
        if arg[:1] in ("+", "-"):
            if domain == "light":
                raw = attrs.get("brightness")
                cur = round(int(raw) / 255 * 100) if raw is not None else 100
            elif domain == "fan":
                cur = int(attrs.get("percentage") or 0)
            else:
                cur = 0
            new = max(5, min(100, cur + int(arg)))
        else:
            new = max(1, min(100, int(arg)))
        if domain == "light":
            await ha.call_service("light", "turn_on", entity_id=eid, brightness_pct=new)
        elif domain == "fan":
            await ha.call_service("fan", "set_percentage", entity_id=eid, percentage=new)
        else:
            await ha.call_service("homeassistant", "toggle", entity_id=eid)
        return f"✅ Уровень {new}%"

    if action == "ct":
        await ha.call_service("light", "turn_on", entity_id=eid, color_temp_kelvin=int(arg))
        return "✅ Применено"

    if action == "temp":
        tgt = attrs.get("temperature")
        base = float(tgt) if tgt is not None else (attrs.get("current_temperature") or 20.0)
        new = round(base + float(arg), 1)
        await ha.call_service("climate", "set_temperature", entity_id=eid, temperature=new)
        return f"🎯 Цель: {fmt_num(new, '°')}"

    if action == "hvac":
        await ha.call_service("climate", "set_hvac_mode", entity_id=eid, hvac_mode=arg)
        return "✅ Режим изменён"

    if action == "op":
        services = {
            "cover": {"open": "open_cover", "stop": "stop_cover", "close": "close_cover"},
            "media_player": {
                "prev": "media_previous_track", "playpause": "media_play_pause",
                "next": "media_next_track", "voldown": "volume_down",
                "volup": "volume_up", "mute": "volume_mute",
            },
            "vacuum": {"start": "start", "pause": "pause", "home": "return_to_base"},
        }
        service = services.get(domain, {}).get(arg)
        if service is None:
            return "⚠️ Действие не поддерживается"
        await ha.call_service(domain, service, entity_id=eid)
        return "✅ Готово"

    if action == "pos":
        await ha.call_service("cover", "set_cover_position", entity_id=eid, position=int(arg))
        return f"✅ Позиция {arg}%"

    if action == "run":
        if domain == "button":
            await ha.call_service("button", "press", entity_id=eid)
            return "✅ Нажато"
        if domain == "automation":
            await ha.call_service("automation", "trigger", entity_id=eid)
            return "⚡ Автоматизация сработала"
        await ha.call_service(domain, "turn_on", entity_id=eid)
        return "✅ Запущено"

    if action == "lock":
        await ha.call_service("lock", "lock", entity_id=eid)
        return "🔒 Заперто"

    if action == "unlock":
        await ha.call_service("lock", "unlock", entity_id=eid)
        return "🔓 Открыто"

    return "⚠️ Неизвестное действие"
