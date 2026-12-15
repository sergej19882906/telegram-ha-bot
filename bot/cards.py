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

STATE_LABELS: dict[str, str] = {
    "on": "вкл", "off": "выкл",
    "unavailable": "недоступно", "unknown": "неизвестно",
    "open": "открыто", "closed": "закрыто",
    "opening": "открывается…", "closing": "закрывается…",
    "locked": "заперто", "unlocked": "открыто",
    "locking": "запирается…", "unlocking": "открывается…",
    "heating": "обогрев", "cooling": "охлаждение", "drying": "сушка",
    "idle": "ожидание", "auto": "авто", "fan_only": "вентиляция",
    "heat_cool": "обогрев/охлаждение", "fan": "вентиляция",
    "playing": "играет", "paused": "пауза", "standby": "спит",
    "buffering": "буферизация",
    "cleaning": "убирает", "docked": "на базе", "returning": "возвращается",
    "error": "ошибка",
    "armed_away": "охрана: вне дома", "armed_home": "охрана: дома",
    "armed_night": "охрана: ночь", "armed_vacation": "охрана: отпуск",
    "armed_custom_bypass": "охрана (частично)", "disarmed": "снята",
    "triggered": "ТРЕВОГА", "arming": "становится на охрану…",
    "disarming": "снимается…",
}

BINARY_LABELS: dict[str, tuple[str, str]] = {
    "door": ("🚪 Открыта", "🚪 Закрыта"),
    "garage_door": ("🚗 Открыты", "🚗 Закрыты"),
    "window": ("🪟 Открыто", "🪟 Закрыто"),
    "opening": ("🚪 Открыто", "🚪 Закрыто"),
    "motion": ("🏃 Есть движение", "Нет движения"),
    "occupancy": ("🚶 Кто-то присутствует", "Никого нет"),
    "presence": ("👀 Кто-то дома", "Дома никого"),
    "moving": ("🏃 Движется", "Стоит"),
    "smoke": ("🚨 ДЫМ!", "Дымa нет"),
    "gas": ("☠️ УТЕЧКА ГАЗА!", "Газа нет"),
    "carbon_monoxide": ("☠️ УГАРНЫЙ ГАЗ!", "CO в норме"),
    "moisture": ("💧 Протечка!", "Сухо"),
    "safety": ("⚠️ Опасность!", "Безопасно"),
    "sound": ("🔊 Шум", "Тихо"),
    "vibration": ("📳 Вибрация", "Спокойно"),
    "connectivity": ("📶 На связи", "📶 Нет связи"),
    "plug": ("🔌 Включён в розетку", "Отключён"),
    "battery": ("🔋 Заряд низкий", "🔋 Заряд в норме"),
    "cold": ("🥶 Переохлаждение", "Температура в норме"),
    "heat": ("🥵 Перегрев", "Температура в норме"),
    "tamper": ("🔧 Попытка вскрытия!", "Корпус цел"),
    "running": ("▶️ Работает", "⏹ Остановлено"),
    "update": ("⬆️ Есть обновление", "✅ Актуальная версия"),
    "lock": ("🔓 Открыт", "🔒 Заперт"),
}
BINARY_DEFAULT = ("🟢 Активно", "⚪ Неактивно")

CLIMATE_MODE_LABELS: dict[str, str] = {
    "off": "⏹ Выключен", "heat": "🔥 Обогрев", "cool": "❄️ Охлаждение",
    "auto": "🤖 Авто", "dry": "💨 Осушение", "fan_only": "🌬 Вентиляция",
    "heat_cool": "🔀 Обогрев/охлаждение",
}

HVAC_ACTION_LABELS: dict[str, str] = {
    "off": "простой", "idle": "простой", "heating": "обогревает",
    "cooling": "охлаждает", "drying": "осушает", "fan": "проветривает",
}

WEATHER_LABELS: dict[str, str] = {
    "clear-night": "🌙 Ясно", "sunny": "☀️ Ясно", "partlycloudy": "⛅ Переменная облачность",
    "cloudy": "☁️ Облачно", "fog": "🌫 Туман", "hail": "🌧 Град",
    "rainy": "🌧 Дождь", "pouring": "🌧 Ливень", "snowy": "❄️ Снег",
    "snowy-rainy": "🌨 Мокрый снег", "lightning": "⛈ Гроза",
    "lightning-rainy": "⛈ Гроза с дождём", "windy": "💨 Ветрено",
    "windy-variant": "💨 Ветрено", "exceptional": "☀️ Ясно",
}

VACUUM_LABELS: dict[str, str] = {
    "cleaning": "🟢 Убирает", "docked": "⚪ На базе", "returning": "🏠 Едет на базу",
    "paused": "⏸ Пауза", "idle": "⚪ Ожидание", "error": "⚠️ Ошибка",
}


def label(state_value: str) -> str:
    return STATE_LABELS.get(state_value, state_value)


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


def section_text(section: str, states: list[dict], page: int = 1) -> str:
    ic, title = SECTION_TITLES.get(section, ("📄", section))
    total = len(states)
    if total == 0:
        return f"{ic} <b>{esc(title)}</b>\n\n<i>Устройств этого типа пока нет.</i>"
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
) -> str:
    eid = state.get("entity_id", "")
    domain = eid.split(".", 1)[0]
    attrs = state.get("attributes") or {}
    raw_name = attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").capitalize()
    st = state.get("state", "unknown")
    lines = [f"{icon(state)} <b>{esc(raw_name)}</b>", ""]

    if domain == "light":
        if st == "on":
            lines.append("🟢 <b>Включен</b>")
            raw_b = attrs.get("brightness")
            if raw_b is not None:
                pct = max(1, min(100, round(int(raw_b) / 255 * 100)))
                lines.append(f"✨ Яркость: {bar(pct, 0, 100)} <b>{pct}%</b>")
            kelvin = attrs.get("color_temp_kelvin")
            if kelvin:
                lines.append(f"🎨 Температура: <b>{fmt_num(int(kelvin), ' K')}</b>")
            if attrs.get("effect"):
                lines.append(f"✨ Эффект: {esc(attrs['effect'])}")
        elif st == "off":
            lines.append("⚪ <b>Выключен</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st))}</b>")

    elif domain in ("switch", "input_boolean"):
        if st == "on":
            lines.append("🟢 <b>Включено</b>")
        elif st == "off":
            lines.append("⚪ <b>Выключено</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st))}</b>")

    elif domain == "climate":
        lines.append(f"Режим: <b>{esc(CLIMATE_MODE_LABELS.get(st, st))}</b>")
        cur = attrs.get("current_temperature")
        if cur is not None:
            lines.append(f"🌡 Сейчас: <b>{fmt_num(cur, '°')}</b>")
        tgt = attrs.get("temperature")
        if tgt is not None:
            lines.append(f"🎯 Цель: <b>{fmt_num(tgt, '°')}</b>")
        hum = attrs.get("current_humidity")
        if hum is not None:
            lines.append(f"💧 Влажность: <b>{fmt_num(hum, '%')}</b>")
        act = attrs.get("hvac_action")
        if act:
            lines.append(f"⚙️ Действие: <i>{esc(HVAC_ACTION_LABELS.get(act, act))}</i>")

    elif domain == "sensor":
        if st in ("unavailable", "unknown"):
            lines.append(f"{dot(st)} <b>{esc(label(st))}</b>")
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
                        lines += ["", "⚠️ <i>Пора заменить батарею</i>"]
                elif dc == "humidity":
                    lines.append(f"💧 {bar(v, 0, 100)} <b>{fmt_num(v, '%')}</b>")
                elif dc == "illuminance":
                    lines.append(f"☀️ {bar(v, 0, 1000)}")
            if history and len(history) >= 2:
                sp = sparkline(history)
                if sp:
                    lines.append(f"📈 24 ч: <code>{sp}</code>")
                    lines.append(f"<i>мин {fmt_num(min(history))} · макс {fmt_num(max(history))}</i>")
            if alert_spec:
                lines.append(f"⚠️ <b>Порог:</b> {esc(threshold_text(alert_spec))}")

    elif domain == "binary_sensor":
        pair = BINARY_LABELS.get(attrs.get("device_class"), BINARY_DEFAULT)
        if st == "on":
            lines.append(f"🟢 <b>{esc(pair[0])}</b>")
        elif st == "off":
            lines.append(f"⚪ <b>{esc(pair[1])}</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st))}</b>")

    elif domain == "cover":
        if st == "open":
            lines.append("🟢 <b>Открыто</b>")
            pos = attrs.get("current_position")
            if pos is not None:
                lines.append(f"🪟 Положение: {bar(pos, 0, 100)} <b>{fmt_num(pos, '%')}</b>")
        elif st == "closed":
            lines.append("⚪ <b>Закрыто</b>")
        elif st in ("opening", "closing"):
            lines.append(f"🔶 <b>{esc(label(st))}</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st))}</b>")

    elif domain == "media_player":
        smap = {
            "playing": "▶️ <b>Играет</b>", "paused": "⏸ <b>Пауза</b>",
            "idle": "⚪ Ожидание", "standby": "😴 Спит", "off": "⚫ Выключен",
            "buffering": "⏳ Буферизация", "on": "🟢 Включен",
        }
        lines.append(smap.get(st, f"{dot(st)} <b>{esc(label(st))}</b>"))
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
            lines.append(f"🔊 Громкость: {bar(vp, 0, 100)} <b>{vp}%</b>")

    elif domain == "lock":
        lmap = {
            "locked": "🔒 <b>Заперт</b>", "unlocked": "🔓 <b>Открыт</b>",
            "locking": "🔒 Запирается…", "unlocking": "🔓 Открывается…",
        }
        lines.append(lmap.get(st, f"{dot(st)} <b>{esc(label(st))}</b>"))

    elif domain == "alarm_control_panel":
        em = "🔴" if st == "triggered" else "🟢" if st.startswith("armed") else "⚪"
        lines.append(f"{em} <b>{esc(label(st))}</b>")

    elif domain == "fan":
        if st == "on":
            lines.append("🟢 <b>Работает</b>")
            pct = attrs.get("percentage")
            if pct is not None:
                lines.append(f"🌀 Скорость: {bar(pct, 0, 100)} <b>{fmt_num(pct, '%')}</b>")
        elif st == "off":
            lines.append("⚪ <b>Выключен</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st))}</b>")

    elif domain == "vacuum":
        lines.append(f"<b>{esc(VACUUM_LABELS.get(st, st))}</b>")
        batt = attrs.get("battery_level")
        if batt is not None:
            lines.append(f"🔋 {bar(batt, 0, 100)} <b>{fmt_num(batt, '%')}</b>")

    elif domain == "weather":
        lines.append(f"<b>{esc(WEATHER_LABELS.get(st, st))}</b>")
        t = attrs.get("temperature")
        if t is not None:
            lines.append(f"🌡 <b>{fmt_num(t, '°')}</b>")
        feels = attrs.get("apparent_temperature")
        if feels is not None:
            lines.append(f"🥵 Ощущается: <b>{fmt_num(feels, '°')}</b>")
        h = attrs.get("humidity")
        if h is not None:
            lines.append(f"💧 Влажность: <b>{fmt_num(h, '%')}</b>")
        ws = attrs.get("wind_speed")
        if ws is not None:
            wu = attrs.get("wind_speed_unit") or ""
            lines.append(f"💨 Ветер: <b>{fmt_num(ws)} {esc(wu)}</b>")

    elif domain == "automation":
        if st == "on":
            lines.append("🟢 <b>Включена</b>")
        elif st == "off":
            lines.append("⚪ <b>Выключена</b>")
        else:
            lines.append(f"{dot(st)} <b>{esc(label(st))}</b>")
        lt = attrs.get("last_triggered")
        if lt:
            lines.append(f"⏱ Последний запуск: {esc(str(lt)[:16].replace('T', ' '))}")

    elif domain == "camera":
        lines.append(f"{'📷' if st == 'idle' else dot(st)} <b>{esc(label(st))}</b>")
        lines.append("Нажмите «📷 Снимок», чтобы получить фото в чат")

    elif domain in ("scene", "script", "button"):
        lines.append("Готов к запуску — нажмите кнопку ниже 👇")

    else:
        lines.append(f"{dot(st)} <b>{esc(label(st))}</b>")

    if st in ("unavailable", "unknown") and domain not in ("sensor", "binary_sensor"):
        lines += ["", "⚠️ <i>Устройство недоступно — проверьте связь в Home Assistant</i>"]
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
            "и назначьте им устройства. Бот берёт комнаты из area_registry.</i>"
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
