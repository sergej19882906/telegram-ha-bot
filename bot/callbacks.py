"""Сборка callback_data (лимит Telegram — 64 байта).

entity_id заменяется коротким хэшем, полные идентификаторы
хранятся в реестре на время работы бота.
"""

from __future__ import annotations

import hashlib

from .storage import StateStore

SEP = "|"

KIND_MENU = "M"        # главное меню
KIND_SECTION = "S"     # список раздела: S|<section>|<page>
KIND_TECH = "T"        # статус системы
KIND_VIEW = "V"        # карточка устройства: V|<hash>|<section>|<page>
KIND_ACTION = "A"      # действие: A|<hash>|<action>|<arg>|<section>|<page>
KIND_CONFIRM = "C"     # подтверждённое действие (замки): C|...
KIND_NOOP = "X"        # пустая кнопка-заглушка
KIND_FIND = "F"        # открыть поиск устройств
KIND_TURNOFF = "O"     # карточка «Всё выключить» (подтверждение)
KIND_TURNOFF_GO = "OC" # выполнить массовое выключение
KIND_ENERGY = "E"      # карточка энергии
KIND_LOGBOOK = "L"     # журнал событий: L|<filter>|<page>
KIND_THRESH = "TH"     # порог: TH|<hash>|<mode>|<value>|<section>|<page>
KIND_TIMER = "TM"      # таймер: TM|<hash>|<minutes>|<section>|<page>
KIND_MACRO_CONFIRM = "MC"  # подтверждение макроса: MC|<index>
KIND_MACRO_RUN = "MX"      # выполнить макрос: MX|<index>
KIND_CALENDAR = "CAL"      # календарь: CAL|<range>|<calendar_id>|<page>
KIND_TIMER_CANCEL = "TC"   # отмена таймера: TC|<timer_id>
KIND_ROOM = "RM"        # комната: RM|<area_id>

_registry: dict[str, str] = {}
_store: StateStore | None = None


def init_store(store: StateStore | None) -> None:
    """Подключить хранилище: токены и entity_id переживут перезапуск бота."""
    global _store
    _store = store
    if store is not None:
        for token, entity_id in store.get_callbacks().items():
            _registry.setdefault(token, entity_id)


def flush_state() -> None:
    """Записать накопленные изменения реестра на диск."""
    if _store is not None:
        _store.flush()


def eid_token(entity_id: str) -> str:
    """Короткий стабильный код сущности + регистрация в реестре."""
    token = hashlib.blake2b(entity_id.encode("utf-8"), digest_size=5).hexdigest()
    _registry[token] = entity_id
    if _store is not None:
        _store.set_callback(token, entity_id)
    return token


def resolve(token: str) -> str | None:
    """Разрешить токен в entity_id (с учётом сохранённых на диске)."""
    entity_id = _registry.get(token)
    if entity_id is not None:
        return entity_id
    if _store is not None:
        entity_id = _store.get_callback(token)
        if entity_id is not None:
            _registry[token] = entity_id
            return entity_id
    return None


def menu_cb() -> str:
    return KIND_MENU


def tech_cb() -> str:
    return KIND_TECH


def noop_cb() -> str:
    return KIND_NOOP


def find_cb() -> str:
    return KIND_FIND


def turnoff_cb() -> str:
    return KIND_TURNOFF


def turnoff_go_cb() -> str:
    return KIND_TURNOFF_GO


def energy_cb() -> str:
    return KIND_ENERGY


def logbook_cb(key: str, page: int) -> str:
    return SEP.join((KIND_LOGBOOK, key, str(page)))


def threshold_cb(
    entity_id: str,
    mode: str,
    value: str,
    section: str,
    page: int,
) -> str:
    return SEP.join((KIND_THRESH, eid_token(entity_id), mode, value, section, str(page)))


def timer_cb(entity_id: str, minutes: int, section: str, page: int) -> str:
    return SEP.join((KIND_TIMER, eid_token(entity_id), str(minutes), section, str(page)))


def macro_confirm_cb(index: int) -> str:
    return SEP.join((KIND_MACRO_CONFIRM, str(index)))


def macro_run_cb(index: int) -> str:
    return SEP.join((KIND_MACRO_RUN, str(index)))


def calendar_cb(range_key: str, calendar_id: str, page: int) -> str:
    return SEP.join((KIND_CALENDAR, range_key, calendar_id, str(page)))


def timer_cancel_cb(timer_id: str) -> str:
    return SEP.join((KIND_TIMER_CANCEL, timer_id))


def room_cb(area_id: str) -> str:
    return SEP.join((KIND_ROOM, area_id))


def section_cb(section: str, page: int) -> str:
    return SEP.join((KIND_SECTION, section, str(page)))


def view_cb(entity_id: str, section: str, page: int) -> str:
    return SEP.join((KIND_VIEW, eid_token(entity_id), section, str(page)))


def action_cb(
    entity_id: str,
    action: str,
    arg: str,
    section: str,
    page: int,
    *,
    confirm: bool = False,
) -> str:
    kind = KIND_CONFIRM if confirm else KIND_ACTION
    return SEP.join((kind, eid_token(entity_id), action, arg, section, str(page)))
