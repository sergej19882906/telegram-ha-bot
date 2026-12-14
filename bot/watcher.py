"""Фоновый мониторинг выбранных сущностей и push-уведомления об изменениях."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from . import callbacks as cbx
from .cards import label
from .ha import HomeAssistantClient, HomeAssistantConnectionError
from .icons import icon
from .widgets import esc, fmt_num, short

log = logging.getLogger(__name__)

watches: dict[str, dict] = {}      # entity_id -> {"section": str, "chats": set[int]}
last_values: dict[str, str] = {}   # entity_id -> последнее виденное состояние


def subscribe(entity_id: str, section: str, chat_id: int) -> None:
    entry = watches.setdefault(entity_id, {"section": section, "chats": set()})
    if section:
        entry["section"] = section
    entry["chats"].add(chat_id)


def unsubscribe(entity_id: str, chat_id: int) -> bool:
    entry = watches.get(entity_id)
    if entry is None:
        return False
    entry["chats"].discard(chat_id)
    if not entry["chats"]:
        watches.pop(entity_id, None)
        last_values.pop(entity_id, None)
    return True


def is_watched(entity_id: str, chat_id: int) -> bool:
    entry = watches.get(entity_id)
    return bool(entry) and chat_id in entry["chats"]


def _fmt_val(value: str) -> str:
    try:
        return fmt_num(float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return label(value)


def _change_kb(entity_id: str, section: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(
        text="📄 Открыть карточку", callback_data=cbx.view_cb(entity_id, section, 1),
    ))
    b.row(InlineKeyboardButton(
        text="🔕 Не следить", callback_data=cbx.action_cb(entity_id, "watch", "", section, 1),
    ))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=cbx.menu_cb()))
    return b.as_markup()


async def run_watcher(bot: Bot, ha: HomeAssistantClient, interval: float) -> None:
    """Раз в interval секунд проверяет наблюдаемые сущности и уведомляет об изменениях."""
    log.info("Слежение активно (интервал %.0f с)", interval)
    while True:
        try:
            await asyncio.sleep(interval)
            if not watches:
                continue
            states = {s.get("entity_id"): s for s in await ha.states()}
            for eid in list(watches):
                st = states.get(eid)
                if not st:
                    continue
                new_val = str(st.get("state", ""))
                old_val = last_values.get(eid)
                last_values[eid] = new_val
                if old_val is None or old_val == new_val:
                    continue  # первый проход после подписки — только запоминаем
                attrs = st.get("attributes") or {}
                name = attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ")
                text = (
                    f"{icon(st)} <b>{esc(short(name, 32))}</b>\n"
                    f"{esc(_fmt_val(old_val))} → <b>{esc(_fmt_val(new_val))}</b>"
                )
                kb = _change_kb(eid, watches[eid]["section"])
                for chat in list(watches[eid]["chats"]):
                    try:
                        await bot.send_message(chat, text, reply_markup=kb)
                    except Exception as e:
                        log.warning("Не удалось отправить уведомление в чат %s: %s", chat, e)
        except HomeAssistantConnectionError as e:
            log.warning("Слежение: нет связи с Home Assistant (%s)", e)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Ошибка цикла слежения")
