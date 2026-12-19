"""Псевдонимы устройств (entity_registry.aliases) и «свои имена» в HA.

В Home Assistant у сущности и устройства можно задать псевдоним — понятное имя
вроде «Свет кухни» или «кухня». Бот ищет устройство и по нему тоже:
«включи кухню» работает, даже если реальное имя «Свет кухни 1».

Индекс кэшируется на несколько минут, чтобы не дёргать реестр на каждый запрос.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from .ha import HomeAssistantClient

log = logging.getLogger(__name__)

DEFAULT_TTL = 300.0  # секунд между обновлениями индекса

# Частые русские окончания для простого стеммера
_SUFFIXES = (
    "ыми", "ими", "ого", "его", "ому", "ему", "ыми", "ими",
    "ый", "ий", "ая", "яя", "ое", "ее", "ой", "ей", "ов", "ев",
    "ам", "ям", "ом", "ем", "ы", "и", "а", "я", "у", "ю", "е", "о", "ь",
)

_cache: dict[str, list[str]] = {}
_loaded_at = 0.0


def stem(word: str) -> str:
    """Простой стеммер: срезает частые русские окончания."""
    w = word.strip().lower()
    for suffix in _SUFFIXES:
        if len(w) - len(suffix) >= 4 and w.endswith(suffix):
            return w[: -len(suffix)]
    return w


async def get_aliases(ha: HomeAssistantClient) -> dict[str, list[str]]:
    """Карта «entity_id → список псевдонимов» (с кэшем)."""
    global _loaded_at, _cache
    now = time.monotonic()
    if _cache and now - _loaded_at < DEFAULT_TTL:
        return _cache
    from .rooms import fetch_registries

    try:
        _areas, devices, entities, error = await fetch_registries(ha)
    except Exception as e:
        log.warning("Не удалось получить реестры для псевдонимов: %s", e)
        return _cache
    if error:
        log.warning("Псевдонимы недоступны: %s", error)
        return _cache
    _cache = build_aliases(devices, entities)
    _loaded_at = now
    log.info("Псевдонимы загружены: сущностей с псевдонимами — %d", len(_cache))
    return _cache


def clear_cache() -> None:
    """Сбросить кэш (например, после ручного обновления в HA)."""
    global _loaded_at
    _cache.clear()
    _loaded_at = 0.0


def build_aliases(devices: list[Any], entities: list[Any]) -> dict[str, list[str]]:
    """Собрать карту псевдонимов из реестров устройств и сущностей."""
    result: dict[str, list[str]] = {}

    def add(entity_id: str, alias: Any) -> None:
        text = str(alias or "").strip()
        if not text:
            return
        bucket = result.setdefault(entity_id, [])
        if text.lower() not in [b.lower() for b in bucket]:
            bucket.append(text)

    device_aliases: dict[str, list[str]] = {}
    for device in devices:
        if not isinstance(device, dict):
            continue
        did = str(device.get("id") or "")
        if not did:
            continue
        names: list[str] = []
        for alias in device.get("aliases") or []:
            names.append(str(alias))
        user_name = str(device.get("name_by_user") or "").strip()
        if user_name:
            names.append(user_name)
        if names:
            device_aliases[did] = names

    for entity in entities:
        if not isinstance(entity, dict):
            continue
        eid = str(entity.get("entity_id") or "")
        if not eid:
            continue
        for alias in entity.get("aliases") or []:
            add(eid, alias)
        name = str(entity.get("name") or "").strip()
        original = str(entity.get("original_name") or "").strip()
        if name and name != original:
            add(eid, name)
        for alias in device_aliases.get(str(entity.get("device_id") or ""), []):
            add(eid, alias)
    return result


def match_alias(
    aliases: dict[str, list[str]],
    query: str,
) -> tuple[list[str], list[str]]:
    """Найти entity_id по псевдониму.

    Возвращает (точные совпадения, частичные совпадения).
    """
    q = query.strip().lower()
    exact: list[str] = []
    partial: list[str] = []
    if not q or not aliases:
        return exact, partial
    q_stem = stem(q)
    for entity_id, names in aliases.items():
        hit_exact = False
        hit_partial = False
        for name in names:
            low = name.strip().lower()
            if low == q:
                hit_exact = True
                break
            if q in low or (q_stem and stem(low) == q_stem):
                hit_partial = True
        if hit_exact:
            exact.append(entity_id)
        elif hit_partial:
            partial.append(entity_id)
    return exact, partial
