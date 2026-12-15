"""Разделы меню: порядок, заголовки и домены сущностей."""

from __future__ import annotations

SECTION_TITLES: dict[str, tuple[str, str]] = {
    "lights": ("💡", "Свет"),
    "climate": ("🌡", "Климат"),
    "switches": ("🔌", "Розетки"),
    "sensors": ("📊", "Датчики"),
    "covers": ("🪟", "Шторы"),
    "media": ("📺", "Медиа"),
    "scenes": ("🎭", "Сцены"),
    "security": ("🔐", "Охрана"),
    "devices": ("🌀", "Устройства"),
    "automations": ("🤖", "Автоматизации"),
    "cameras": ("📷", "Камеры"),
    "presence": ("👥", "Люди"),
    "macros": ("⭐", "Макросы"),
    "schedules": ("🕐", "Расписание"),
    "calendar": ("📅", "Календарь"),
    "rooms": ("🏠", "Комнаты"),
}

SECTION_ORDER: list[str] = [
    "lights", "climate", "switches", "sensors", "covers",
    "media", "scenes", "security", "devices", "automations", "cameras",
    "presence", "macros", "schedules", "calendar", "rooms",
]

SECTION_DOMAINS: dict[str, tuple[str, ...]] = {
    "lights": ("light",),
    "climate": ("climate",),
    "switches": ("switch", "input_boolean"),
    "sensors": ("sensor", "binary_sensor", "weather"),
    "covers": ("cover",),
    "media": ("media_player",),
    "scenes": ("scene", "script"),
    "security": ("lock", "alarm_control_panel"),
    "devices": ("fan", "vacuum", "button", "siren", "valve", "remote", "humidifier", "water_heater"),
    "automations": ("automation",),
    "cameras": ("camera",),
    "presence": ("person", "device_tracker"),
}

PAGE_SIZE = 6  # устройств на одной странице списка
