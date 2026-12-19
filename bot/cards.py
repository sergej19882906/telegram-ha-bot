"""Тексты экранов: главное меню, разделы, карточки устройств, статус системы."""

from __future__ import annotations

import math
import time
from collections import Counter

from . import __version__, i18n
from .alerts import threshold_text
from .config import Config
from .ha import HomeAssistantClient
from .icons import DOMAIN_ICON, icon
from .sections import PAGE_SIZE, SECTION_TITLES
from .widgets import bar, dot, esc, fmt_num, fmt_uptime, short, sparkline


def label(state_value: str, lang: str = "ru") -> str:
    """Подпись состояния (с переводом)."""
    return i18n.t(f"state.{state_value}", lang)

def binary_label(device_class: str | None, active: bool, lang: str = "ru") -> str:
    """Подпись бинарного датчика по device_class."""
    suffix = "on" if active else "off"
    if device_class:
        key = f"binary.{device_class}.{suffix}"
        if key in i18n.STRINGS["ru"]:
            return i18n.t(key, lang)
    return i18n.t("binary.active" if active else "binary.inactive", lang)

def _num(value: object) -> float | None:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None

# ─────────────────────────── Главное меню ───────────────────────────

async def main_menu_text(ha: HomeAssistantClient, lang: str = "ru") -> str:
    conf = await ha.config()
    states = await ha.states()

    def dom(d: str) -> list[dict]:
        return [s for s in states if s.get("entity_id", "").startswith(d + ".")]

    loc = (conf.get("location") or {}).get("name") or "Умный дом"
    lines = [
        i18n.t("menu.title", lang, name=esc(loc)),
        f"<i>{esc(i18n.t('menu.online', lang, version=conf.get('version', '?')))}</i>",
        "",
    ]

    lights = dom("light")
    if lights:
        n_on = sum(1 for s in lights if s.get("state") == "on")
        state_txt = f"{n_on} вкл из {len(lights)}" if n_on else "всё выключено"
        lines.append(i18n.t("menu.lights", lang, state=esc(state_txt)))

    climates = dom("climate")
    if climates:
        a = climates[0].get("attributes") or {}
        cur, tgt = a.get("current_temperature"), a.get("temperature")
        if cur is not None or tgt is not None:
            temp = f"{fmt_num(cur, '°') if cur is not None else '—'}"
            if tgt is not None:
                temp += f" → {fmt_num(tgt, '°')}"
            lines.append(i18n.t("menu.climate", lang, temp=temp))

    locks = dom("lock")
    if locks:
        n_open = sum(1 for s in locks if s.get("state") not in ("locked", "locking"))
        state_txt = "все заперты" if n_open == 0 else f"{n_open} открыто"
        lines.append(i18n.t("menu.locks", lang, state=esc(state_txt)))

    power_val, power_unit = None, ""
    for s in dom("sensor"):
        a = s.get("attributes") or {}
        if a.get("device_class") != "power":
            continue
        v = _num(s.get("state"))
        if v is None:
            continue
        power_val, power_unit = v, a.get("unit") or "Вт"
        break
    if power_val is not None:
        lines.append(i18n.t("menu.power", lang, value=f"{fmt_num(power_val)} {esc(power_unit)}"))

    batts: list[tuple[dict, float]] = []
    for s in dom("sensor"):
        a = s.get("attributes") or {}
        if a.get("device_class") != "battery":
            continue
        v = _num(s.get("state"))
        if v is not None:
            batts.append((s, v))
    if batts:
        s, v = min(batts, key=lambda x: x[1])
        if v <= 30:
            nm = (s.get("attributes") or {}).get("friendly_name") or s.get("entity_id", "")
            lines.append(f"🔋 Слабая батарея: <b>{fmt_num(v, '%')}</b> — {esc(short(nm, 24))}")

    problems = sum(1 for s in states if s.get("state") in ("unavailable", "unknown"))
    if problems:
        lines.append(i18n.t("menu.problems", lang, count=problems))

    lines += ["", f"<i>{esc(i18n.t('menu.choose', lang))}</i>"]
    return "\n".join(lines)

# ─────────────────────────── Разделы ───────────────────────────

def section_text(section: str, states: list[dict], page: int = 1, lang: str = "ru") -> str:
    ic, title = SECTION_TITLES.get(section, ("📄", section))
    total = len(states)
    if total == 0:
        return f"{ic} <b>{esc(title)}</b>\n\n<i>{esc(i18n.t('section.empty', lang))}</i>"
    pages = max(1, math.ceil(total / PAGE_SIZE))
    page = min(max(1, page), pages)
    on_cnt = sum(1 for s in states if s.get("state") == "on")
    sub = f"<i>{total} устр."
    if on_cnt:
        sub += f" · {on_cnt} вкл"
    if pages > 1:
        sub += f" · стр. {page}/{pages}"
    sub += "</i>"
    return f"{ic} <b>{esc(title)}</b>\n{sub}"

# ─────────────────────────── Карточка устройства ───────────────────────────

def entity_text(
    state: dict,
    history: list[float] | None = None,
    alert_spec: dict | None = None,
    timers_note: str = "",
    lang: str = "ru",
) -> str:
    eid = state.get("entity_id", "")
    domain = eid.split(".", 1)[0]
    attrs = state.get("attributes") or {}
    raw_name = attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").capitalize()
    st = state.get("state", "unknown")
    lines = [f"{icon(state)} <b>{esc(raw_name)}</b>", ""]

    if domain == "light":
        if st == "on":
            lines.append(f"🟢 <b>{esc(i18n.t('card.light.on', lang))}</b>")
            raw_b = attrs.get("brightness")
            if raw_b is not None:
                pct = max(1, min(100, round(int(raw_b) / 255 * 100)))
                lines.append(
                    f"✨ {esc(i18n.t('card.brightness', lang))}: "
                    f"{bar(pct, 0, 100)} <b>{pct}%</b>"
                )
            kelvin = attrs.get("color_temp_kelvin")
            if kelvin:
                lines.append(
                    f"🎨 {esc(i18n.t('card.temperature', lang))}: <b>{fmt_num(int(kelvin), ' K')}</b>"
                )
            if attrs.get("effect"):
                lines.append(f"✨ {esc(i18n.t('card.effect', lang))}: {esc(attrs['effect'])}")
        elif st == "off":
            lines.append(f"⚪ <b>{esc(i18n.t('card.light.off', lang))}</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st, lang))}</b>")

    elif domain in ("switch", "input_boolean"):
        if st == "on":
            lines.append(f"🟢 <b>{esc(i18n.t('card.switch.on', lang))}</b>")
        elif st == "off":
            lines.append(f"⚪ <b>{esc(i18n.t('card.switch.off', lang))}</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st, lang))}</b>")

    elif domain == "climate":
        mode = i18n.t(f"climate.{st}", lang)
        if mode == f"climate.{st}":
            mode = st
        lines.append(f"{esc(i18n.t('card.climate.mode', lang))}: <b>{esc(mode)}</b>")
        cur = attrs.get("current_temperature")
        if cur is not None:
            lines.append(f"🌡 {esc(i18n.t('card.climate.now', lang))}: <b>{fmt_num(cur, '°')}</b>")
        tgt = attrs.get("temperature")
        if tgt is not None:
            lines.append(f"🎯 {esc(i18n.t('card.target', lang))}: <b>{fmt_num(tgt, '°')}</b>")
        hum = attrs.get("current_humidity")
        if hum is not None:
            lines.append(f"💧 {esc(i18n.t('card.humidity', lang))}: <b>{fmt_num(hum, '%')}</b>")
        act = attrs.get("hvac_action")
        if act:
            action = i18n.t(f"hvac.{act}", lang)
            if action == f"hvac.{act}":
                action = act
            lines.append(f"⚙️ {esc(i18n.t('card.action', lang))}: <i>{esc(action)}</i>")

    elif domain == "sensor":
        if st in ("unavailable", "unknown"):
            lines.append(f"{dot(st)} <b>{esc(label(st, lang))}</b>")
        else:
            unit = attrs.get("unit") or ""
            lines.append(f"📈 <b>{esc(st)}{' ' + esc(unit) if unit else ''}</b>")
            v = _num(st)
            dc = attrs.get("device_class")
            if v is not None:
                if dc == "battery":
                    em = "🟢" if v >= 50 else "🟠" if v >= 20 else "🔴"
                    lines.append(f"{em} {bar(v, 0, 100)} <b>{fmt_num(v, '%')}</b>")
                    if v <= 15:
                        lines += ["", f"⚠️ <i>{esc(i18n.t('card.low_battery', lang))}</i>"]
                elif dc == "humidity":
                    lines.append(f"💧 {bar(v, 0, 100)} <b>{fmt_num(v, '%')}</b>")
                elif dc == "illuminance":
                    lines.append(f"☀️ {bar(v, 0, 1000)}")
            if history and len(history) >= 2:
                sp = sparkline(history)
                if sp:
                    lines.append(f"📈 {esc(i18n.t('card.history', lang))}: <code>{sp}</code>")
                    lines.append(
                        f"<i>{esc(i18n.t('card.min_max', lang, min=fmt_num(min(history)), max=fmt_num(max(history))))}</i>"
                    )
            if alert_spec:
                lines.append(f"⚠️ <b>{esc(i18n.t('card.threshold', lang))}:</b> {esc(threshold_text(alert_spec, lang))}")

    elif domain == "binary_sensor":
        dc = attrs.get("device_class")
        if st == "on":
            lines.append(f"🟢 <b>{esc(binary_label(dc, True, lang))}</b>")
        elif st == "off":
            lines.append(f"⚪ <b>{esc(binary_label(dc, False, lang))}</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st, lang))}</b>")

    elif domain == "cover":
        if st == "open":
            lines.append(f"🟢 <b>{esc(i18n.t('card.cover.open', lang))}</b>")
            pos = attrs.get("current_position")
            if pos is not None:
                lines.append(
                    f"🪟 {esc(i18n.t('card.position', lang))}: "
                    f"{bar(pos, 0, 100)} <b>{fmt_num(pos, '%')}</b>"
                )
        elif st == "closed":
            lines.append(f"⚪ <b>{esc(i18n.t('card.cover.closed', lang))}</b>")
        elif st in ("opening", "closing"):
            lines.append(f"🔶 <b>{esc(label(st, lang))}</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st, lang))}</b>")

    elif domain == "media_player":
        media_map = {
            "playing": f"▶️ <b>{esc(i18n.t('card.media.playing', lang))}</b>",
            "paused": f"⏸ <b>{esc(i18n.t('card.media.paused', lang))}</b>",
            "idle": f"⚪ {esc(i18n.t('card.media.idle', lang))}",
            "standby": f"😴 {esc(i18n.t('card.media.standby', lang))}",
            "off": f"⚫ {esc(i18n.t('card.media.off', lang))}",
            "buffering": f"⏳ {esc(i18n.t('card.media.buffering', lang))}",
            "on": f"🟢 {esc(i18n.t('card.media.on', lang))}",
        }
        lines.append(media_map.get(st, f"{dot(st)} <b>{esc(label(st, lang))}</b>"))
        title = attrs.get("media_title")
        artist = attrs.get("media_artist")
        if title:
            frag = f"🎵 <b>{esc(short(title, 40))}</b>"
            if artist:
                frag += f"\n👤 {esc(short(artist, 40))}"
            lines.append(frag)
        vol = attrs.get("volume_level")
        if isinstance(vol, (int, float)):
            vp = round(vol * 100)
            lines.append(
                f"🔊 {esc(i18n.t('card.volume', lang))}: {bar(vp, 0, 100)} <b>{vp}%</b>"
            )

    elif domain == "lock":
        lock_map = {
            "locked": f"🔒 <b>{esc(i18n.t('card.lock.locked', lang))}</b>",
            "unlocked": f"🔓 <b>{esc(i18n.t('card.lock.unlocked', lang))}</b>",
            "locking": f"🔒 {esc(i18n.t('card.lock.locking', lang))}",
            "unlocking": f"🔓 {esc(i18n.t('card.lock.unlocking', lang))}",
        }
        lines.append(lock_map.get(st, f"{dot(st)} <b>{esc(label(st, lang))}</b>"))

    elif domain == "alarm_control_panel":
        em = "🔴" if st == "triggered" else "🟢" if st.startswith("armed") else "⚪"
        lines.append(f"{em} <b>{esc(label(st, lang))}</b>")

    elif domain == "fan":
        if st == "on":
            lines.append(f"🟢 <b>{esc(i18n.t('card.fan.on', lang))}</b>")
            pct = attrs.get("percentage")
            if pct is not None:
                lines.append(
                    f"🌀 {esc(i18n.t('card.speed', lang))}: "
                    f"{bar(pct, 0, 100)} <b>{fmt_num(pct, '%')}</b>"
                )
        elif st == "off":
            lines.append(f"⚪ <b>{esc(i18n.t('card.fan.off', lang))}</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st, lang))}</b>")

    elif domain == "vacuum":
        vacuum = i18n.t(f"vacuum.{st}", lang)
        if vacuum == f"vacuum.{st}":
            vacuum = st
        lines.append(f"<b>{esc(vacuum)}</b>")
        batt = attrs.get("battery_level")
        if batt is not None:
            lines.append(
                f"🔋 {esc(i18n.t('card.battery_level', lang))}: "
                f"{bar(batt, 0, 100)} <b>{fmt_num(batt, '%')}</b>"
            )

    elif domain == "weather":
        weather = i18n.t(f"weather.{st}", lang)
        if weather == f"weather.{st}":
            weather = st
        lines.append(f"<b>{esc(weather)}</b>")
        t = attrs.get("temperature")
        if t is not None:
            lines.append(f"🌡 <b>{fmt_num(t, '°')}</b>")
        feels = attrs.get("apparent_temperature")
        if feels is not None:
            lines.append(f"🥵 {esc(i18n.t('card.perceived', lang))}: <b>{fmt_num(feels, '°')}</b>")
        h = attrs.get("humidity")
        if h is not None:
            lines.append(f"💧 {esc(i18n.t('card.humidity', lang))}: <b>{fmt_num(h, '%')}</b>")
        ws = attrs.get("wind_speed")
        if ws is not None:
            wu = attrs.get("wind_speed_unit") or ""
            lines.append(f"💨 {esc(i18n.t('card.wind', lang))}: <b>{fmt_num(ws)} {esc(wu)}</b>")

    elif domain == "automation":
        if st == "on":
            lines.append(f"🟢 <b>{esc(i18n.t('card.enabled', lang))}</b>")
        elif st == "off":
            lines.append(f"⚪ <b>{esc(i18n.t('card.disabled', lang))}</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st, lang))}</b>")
        lt = attrs.get("last_triggered")
        if lt:
            lines.append(
                f"⏱ {esc(i18n.t('card.last_run', lang))}: "
                f"{esc(str(lt)[:16].replace('T', ' '))}"
            )

    elif domain == "camera":
        lines.append(f"{'📷' if st == 'idle' else dot(st)} <b>{esc(label(st, lang))}</b>")
        lines.append(esc(i18n.t("card.camera_hint", lang)))

    elif domain in ("scene", "script", "button"):
        lines.append(esc(i18n.t("card.ready", lang)))

    else:
        lines.append(f"{dot(st)} <b>{esc(label(st, lang))}</b>")

    if st in ("unavailable", "unknown") and domain not in ("sensor", "binary_sensor"):
        lines += ["", f"⚠️ <i>{esc(i18n.t('card.unavailable', lang))}</i>"]
    if timers_note:
        lines += ["", f"⏱ <i>{esc(timers_note)}</i>"]

    return "\n".join(lines)

# ─────────────────────────── Статус системы ───────────────────────────

async def tech_text(
    ha: HomeAssistantClient,
    cfg: Config,
    uptime: float,
    user_id: int | None = None,
    lang: str = "ru",
) -> str:
    lines = [i18n.t("tech.title", lang), ""]

    t0 = time.monotonic()
    await ha.ping()
    latency_ms = (time.monotonic() - t0) * 1000

    conf = await ha.config()
    states = await ha.states()
    loc = (conf.get("location") or {}).get("name") or "—"

    lines += [
        i18n.t("tech.home", lang, name=esc(loc)),
        i18n.t("tech.version", lang, version=esc(conf.get("version", "?"))),
        i18n.t("tech.url", lang, url=esc(cfg.ha_base_url)),
        i18n.t("tech.latency", lang, ms=latency_ms),
        i18n.t("tech.entities", lang, count=len(states)),
        "",
    ]
    cnt = Counter(s.get("entity_id", "").split(".", 1)[0] for s in states)
    top = "  ".join(f"{DOMAIN_ICON.get(d, '•')} {n}" for d, n in cnt.most_common(10))
    lines.append(f"<i>{esc(top)}</i>")
    if user_id:
        lines += ["", i18n.t("tech.id", lang, uid=user_id)]
    lines += ["", f"🤖 Bot v{__version__} · {fmt_uptime(uptime)}"]
    return "\n".join(lines)

# ─────────────────────── Массовое выключение и поиск ───────────────────────

def rooms_text(rooms: list[dict], lang: str = "ru", error: str = "") -> str:
    """Текст раздела комнат."""
    if not rooms:
        if error:
            return (
                "🏠 <b>Комнаты</b>\n\n"
                f"⚠️ {esc(error)}\n\n"
                "<i>Проверьте, что токен HA создан с правами администратора, "
                "и что в Home Assistant заведены зоны (Настройки → Зоны).</i>"
            )
        return (
            "🏠 <b>Комнаты</b>\n\n"
            "<i>В Home Assistant нет зон с устройствами.</i>\n\n"
            "<i>Создайте зоны: Настройки → Зоны → Добавить зону, "
            "и назначьте им устройства. Бот берёт комнаты из area_registry, "
            "а если зон нет — группирует устройства по подсказке suggested_area.</i>"
        )
    lines = [i18n.t("rooms.title", lang), ""]
    for room in rooms:
        lines.append(
            i18n.t("rooms.item", lang, icon=room["icon"], name=esc(room["name"]), count=len(room["items"]))
        )
    return "\n".join(lines)

def room_text(room: dict, lang: str = "ru") -> str:
    """Карточка комнаты."""
    lines = [f"{room['icon']} <b>{esc(room['name'])}</b>", ""]
    for item in room.get("items", []):
        lines.append(i18n.t("rooms.device", lang, name=esc(item["name"]), state=esc(item["state"])))
    return "\n".join(lines)

def turnoff_text(n_lights: int, n_fans: int) -> str:
    """Текст подтверждения массового выключения."""
    if not (n_lights or n_fans):
        return "🔌 <b>Всё выключить</b>\n\nСейчас ничего не горит — выключать нечего 🙂"
    lines = ["🔌 <b>Всё выключить</b>", "", "<b>Будет выключено:</b>"]
    if n_lights:
        lines.append(f"💡 Свет — <b>{n_lights}</b>")
    if n_fans:
        lines.append(f"🌀 Вентиляторы — <b>{n_fans}</b>")
    lines += ["", "<i>Розетки, медиа и другие устройства не затрагиваются.</i>"]
    return "\n".join(lines)

def search_text(query: str, matches: list[dict]) -> str:
    """Заголовок выдачи поиска."""
    lines = [f"🔍 <b>Поиск:</b> «{esc(short(query, 40))}»", ""]
    if not matches:
        lines.append("Ничего не найдено 🤷")
    else:
        tail = " (показаны первые 10)" if len(matches) > 10 else ""
        lines.append(f"<i>Найдено: {len(matches)}{tail}</i>")
    return "\n".join(lines)
