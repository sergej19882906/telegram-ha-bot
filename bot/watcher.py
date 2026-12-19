"""Фоновый мониторинг: смена состояний, пороги, тревожные датчики и таймеры.

Тик цикла — 5 секунд (так вовремя срабатывают таймеры), полная проверка
состояний — раз в interval секунд.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import Any

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from . import alerts as alerts_mod
from . import callbacks as cbx
from . import macros as macros_mod
from . import presence as presence_mod
from . import retry
from . import schedules as schedules_mod
from . import timers as timers_mod
from .cards import label
from .ha import HomeAssistantClient, HomeAssistantConnectionError
from .icons import icon
from .storage import StateStore
from .widgets import esc, fmt_num, short

log = logging.getLogger(__name__)

TICK = 5.0  # период тика, сек

watches: dict[str, dict] = {}      # entity_id -> {"section": str, "chats": set[int]}
last_values: dict[str, str] = {}   # entity_id -> последнее виденное состояние
breached: dict[str, bool] = {}     # entity_id -> нарушен ли порог
critical_state: dict[str, str] = {}  # entity_id -> последнее состояние тревожного датчика
presence_state: dict[str, str] = {}  # entity_id -> последнее состояние присутствия
_store: StateStore | None = None
_last_error: str = ""  # ключ последней ошибки — чтобы не спамить одинаковыми


def init_store(store: StateStore | None) -> None:
    """Подключить хранилище и восстановить подписки после перезапуска."""
    global _store
    _store = store
    if store is None:
        return
    restored = 0
    for entity_id, data in store.get_watches().items():
        chats = {int(c) for c in data.get("chats", []) if isinstance(c, (int, str)) and str(c).lstrip("-").isdigit()}
        section = str(data.get("section", ""))
        if not chats:
            continue
        watches[entity_id] = {"section": section, "chats": chats}
        restored += 1
    if restored:
        log.info("Восстановлено подписок на слежение: %d", restored)


def _persist(entity_id: str) -> None:
    """Сохранить или удалить подписку в хранилище."""
    if _store is None:
        return
    entry = watches.get(entity_id)
    if entry is None or not entry["chats"]:
        _store.remove_watch(entity_id)
    else:
        _store.set_watch(entity_id, entry["section"], sorted(entry["chats"]))
    _store.flush()


def subscribe(entity_id: str, section: str, chat_id: int) -> None:
    entry = watches.setdefault(entity_id, {"section": section, "chats": set()})
    if section:
        entry["section"] = section
    entry["chats"].add(chat_id)
    _persist(entity_id)


def unsubscribe(entity_id: str, chat_id: int) -> bool:
    entry = watches.get(entity_id)
    if entry is None:
        return False
    entry["chats"].discard(chat_id)
    if not entry["chats"]:
        watches.pop(entity_id, None)
        last_values.pop(entity_id, None)
        breached.pop(entity_id, None)
    _persist(entity_id)
    return True


def is_watched(entity_id: str, chat_id: int) -> bool:
    entry = watches.get(entity_id)
    return bool(entry) and chat_id in entry["chats"]


def notify_chats(alert_chat_ids: set[int] | None = None) -> set[int]:
    """Кому слать тревожные уведомления: подписчики + ALERT_CHAT_IDS."""
    chats: set[int] = set()
    for entry in watches.values():
        chats.update(entry["chats"])
    chats.update(alert_chat_ids or set())
    return chats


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


async def _notify(bot: Bot, chats: set[int], text: str, kb: InlineKeyboardMarkup | None = None) -> None:
    """Разослать уведомление всем указанным чатам (параллельно)."""
    if not chats:
        return
    if _store is not None:
        _store.add_notification(text, source="bot")

    async def send(chat: int) -> None:
        try:
            await bot.send_message(chat, text, reply_markup=kb)
        except Exception as e:
            log.warning("Не удалось отправить уведомление в чат %s: %s", chat, e)

    await asyncio.gather(*(send(chat) for chat in sorted(chats)), return_exceptions=True)


# ─────────────────────────── проверки ───────────────────────────


async def _check_changes(bot: Bot, states: dict[str, dict]) -> None:
    """Уведомления об изменении состояния отслеживаемых сущностей."""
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
        await _notify(bot, set(watches[eid]["chats"]), text, _change_kb(eid, watches[eid]["section"]))


async def _check_thresholds(
    bot: Bot,
    ha: HomeAssistantClient,
    states: dict[str, dict],
    alerts_file: str,
) -> None:
    """Пороговые алерты для отслеживаемых датчиков."""
    file_specs = alerts_mod.load_file(alerts_file)
    store_specs = _store.get_alerts() if _store is not None else {}
    for eid, spec in list(store_specs.items()) + list(file_specs.items()):
        if eid not in watches:
            continue
        st = states.get(eid)
        if not st:
            continue
        try:
            value = float(str(st.get("state")).replace(",", "."))
        except (TypeError, ValueError):
            continue
        was = breached.get(eid)
        result = alerts_mod.check_numeric(value, spec, was)
        if result is None:
            continue
        breached[eid] = result
        if not result:
            continue  # вернулось в норму
        attrs = st.get("attributes") or {}
        name = attrs.get("friendly_name") or eid
        label_txt = spec.get("label") or name
        text = (
            f"⚠️ <b>Порог нарушен</b>\n"
            f"<b>{esc(short(label_txt, 40))}</b>\n"
            f"Значение: <b>{fmt_num(value)}</b> — {alerts_mod.describe_breach(value, spec)}"
        )
        kb = _change_kb(eid, watches.get(eid, {}).get("section", ""))
        await _notify(bot, set(watches[eid]["chats"]), text, kb)
        await _run_action(ha, spec)


async def _run_action(ha: HomeAssistantClient, spec: dict[str, Any]) -> None:
    """Авто-реакция на порог (например, отключить насос)."""
    action = spec.get("action")
    if not isinstance(action, dict):
        return
    domain = action.get("domain")
    service = action.get("service")
    target = action.get("entity_id")
    if not domain or not service or not target:
        return
    try:
        await ha.call_service(domain, service, entity_id=target)
        log.info("Авто-действие выполнено: %s.%s (%s)", domain, service, target)
    except Exception as e:
        log.warning("Авто-действие %s.%s не выполнено: %s", domain, service, e)


async def _check_critical(bot: Bot, states: dict[str, dict], alert_chat_ids: set[int]) -> None:
    """Тревожные бинарные датчики: протечка, дым, газ — всегда без подписки."""
    chats = notify_chats(alert_chat_ids)
    if not chats:
        return
    for eid, st in states.items():
        if not alerts_mod.is_critical(st):
            continue
        value = str(st.get("state", ""))
        prev = critical_state.get(eid)
        critical_state[eid] = value
        if value != "on" or prev == "on":
            continue
        text = alerts_mod.critical_text(st)
        await _notify(bot, chats, text, _change_kb(eid, ""))


async def _check_timers(bot: Bot, ha: HomeAssistantClient) -> None:
    """Выполнить таймеры, время которых наступило."""
    for timer_id, spec in timers_mod.pending():
        eid = str(spec.get("entity_id", ""))
        domain = str(spec.get("domain") or eid.split(".", 1)[0])
        service = str(spec.get("service") or "turn_off")
        try:
            await ha.call_service(domain, service, entity_id=eid)
            name = spec.get("label") or eid
            await _notify(
                bot, {int(c) for c in spec.get("chats", [])},
                f"⏱ <b>{esc(short(str(name), 40))}</b>\nвыключено по таймеру",
            )
        except Exception as e:
            log.warning("Таймер %s не выполнен: %s", timer_id, e)
        finally:
            timers_mod.cancel(timer_id)


def presence_targets(states: list[dict]) -> list[dict]:
    """Люди, о приходе/уходе которых стоит уведомлять.

    Только сущности person: трекеры устройств (device_tracker) часто «дребезжат»
    и не должны засорять чат.
    """
    return [p for p in presence_mod.collect(states) if p.get("domain") == "person"]


async def _check_presence(bot: Bot, states: dict[str, dict], alert_chat_ids: set[int]) -> None:
    """Уведомления о приходе и уходе людей."""
    chats = notify_chats(alert_chat_ids)
    if not chats:
        return
    for person in presence_targets(list(states.values())):
        eid = person["entity_id"]
        value = person["state"]
        prev = presence_state.get(eid)
        presence_state[eid] = value
        if prev is None or prev == value:
            continue
        text = presence_mod.change_text(prev, value, person["name"])
        await _notify(bot, chats, text, _change_kb(eid, "presence"))


async def _check_schedules(bot: Bot, ha: HomeAssistantClient, moment: datetime, path: str) -> None:
    """Выполнить задачи расписания, попавшие в текущую минуту."""
    items = schedules_mod.load(path)
    if not items:
        return
    for item in items:
        cron = item.get("cron")
        if cron is None or not cron.matches(moment):
            continue
        states = await ha.states()
        results = [await macros_mod.run_step(ha, step, states) for step in item["steps"]]
        ok = sum(1 for _, good in results if good)
        if item.get("notify", True):
            detail = ", ".join(text for text, good in results)
            await _notify(
                bot, notify_chats(),
                f"🕐 <b>{esc(item['name'])}</b>\n{esc(detail)}\n<i>Шагов выполнено: {ok}/{len(results)}</i>",
            )


async def run_watcher(
    bot: Bot,
    ha: HomeAssistantClient,
    interval: float,
    schedules_file: str = "schedules.json",
    store: StateStore | None = None,
    alerts_file: str = "alerts.json",
    alert_chat_ids: set[int] | None = None,
    presence_notify: bool = False,
) -> None:
    """Фоновый цикл: таймеры — каждые 5 с, состояния — раз в interval секунд."""
    global _last_error
    log.info("Слежение активно (проверка состояний раз в %.0f с)", interval)
    last_check = 0.0
    while True:
        try:
            await asyncio.sleep(TICK)
            if _store is not None:
                _store.flush()
            if store is not None:
                store.set_heartbeat(time.time())
            await _check_timers(bot, ha)
            now = time.monotonic()
            if now - last_check < interval:
                continue
            last_check = now
            states = {s.get("entity_id"): s for s in await ha.states()}
            await _check_changes(bot, states)
            await _check_thresholds(bot, ha, states, alerts_file)
            await _check_critical(bot, states, alert_chat_ids or set())
            if presence_notify:
                await _check_presence(bot, states, alert_chat_ids or set())
            await _check_schedules(bot, ha, datetime.now(), schedules_file)
        except HomeAssistantConnectionError as e:
            key = retry.dedupe_key(str(e))
            if key != _last_error:
                _last_error = key
                log.warning("Слежение: нет связи с Home Assistant (%s)", e)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            key = retry.dedupe_key(f"{type(e).__name__}: {e}")
            if key != _last_error:
                _last_error = key
                log.exception("Ошибка цикла слежения")
            await asyncio.sleep(2)
