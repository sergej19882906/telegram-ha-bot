"""Эмодзи-иконки для доменов, классов устройств и состояний."""

from __future__ import annotations

DOMAIN_ICON: dict[str, str] = {
    "light": "💡", "switch": "🔌", "input_boolean": "🎛", "climate": "🌡",
    "sensor": "📊", "binary_sensor": "🛰", "cover": "🪟", "media_player": "📺",
    "scene": "🎭", "script": "📜", "lock": "🔒", "fan": "🌀", "vacuum": "🤖",
    "button": "🔘", "alarm_control_panel": "🛡", "weather": "🌤", "water_heater": "♨️",
    "humidifier": "💧", "siren": "🚨", "valve": "🚰", "remote": "🕹",
    "camera": "📷", "device_tracker": "📍", "person": "👤", "update": "⬆️",
    "number": "🎚", "select": "🎚", "lawn_mower": "🌱", "sun": "☀️",
    "automation": "🤖",
}

SENSOR_ICON: dict[str, str] = {
    "temperature": "🌡", "humidity": "💧", "battery": "🔋", "power": "⚡",
    "energy": "🔌", "voltage": "⚡", "current": "⚡", "apparent_power": "⚡",
    "carbon_dioxide": "🌬", "carbon_monoxide": "☠️", "pm25": "😷", "pm10": "😷",
    "pressure": "🧭", "illuminance": "☀️", "uv_index": "☀️", "moisture": "💧",
    "distance": "📏", "gas": "☠️", "aqi": "🌿", "speed": "💨",
    "precipitation": "🌧", "signal_strength": "📶", "timestamp": "🕒",
    "energy_storage": "🔋", "frequency": "⚡",
}

BINARY_SENSOR_ICON: dict[str, str] = {
    "door": "🚪", "garage_door": "🚗", "window": "🪟", "opening": "🚪",
    "motion": "🏃", "occupancy": "🚶", "presence": "👀", "moving": "🏃",
    "smoke": "🚨", "gas": "☠️", "carbon_monoxide": "☠️", "moisture": "💧",
    "safety": "⚠️", "sound": "🔊", "vibration": "📳", "connectivity": "📶",
    "plug": "🔌", "battery": "🔋", "cold": "🥶", "heat": "🥵", "tamper": "🔧",
    "lock": "🔒", "running": "▶️", "update": "⬆️",
}

WEATHER_ICON: dict[str, str] = {
    "clear-night": "🌙", "cloudy": "☁️", "exceptional": "☀️", "fog": "🌫",
    "hail": "🌧", "lightning": "⛈", "lightning-rainy": "⛈", "partlycloudy": "⛅",
    "pouring": "🌧", "rainy": "🌧", "snowy": "❄️", "snowy-rainy": "🌨",
    "sunny": "☀️", "windy": "💨", "windy-variant": "💨",
}

CLIMATE_ICON: dict[str, str] = {
    "off": "⏹", "heat": "🔥", "cool": "❄️", "auto": "🤖", "dry": "💨",
    "fan_only": "🌬", "heat_cool": "🔀",
}

MEDIA_ICON: dict[str, str] = {
    "tv": "📺", "speaker": "🔊", "receiver": "📻", "set_top_box": "📡",
}


def icon(state: dict) -> str:
    """Подобрать иконку по домену, классу устройства и состоянию."""
    entity_id = state.get("entity_id", "")
    domain = entity_id.split(".", 1)[0]
    attrs = state.get("attributes") or {}
    dc = attrs.get("device_class")
    st = state.get("state", "")
    if domain == "sensor" and dc:
        return SENSOR_ICON.get(dc, DOMAIN_ICON["sensor"])
    if domain == "binary_sensor" and dc:
        return BINARY_SENSOR_ICON.get(dc, DOMAIN_ICON["binary_sensor"])
    if domain == "weather":
        return WEATHER_ICON.get(st, "🌤")
    if domain == "climate":
        return CLIMATE_ICON.get(st, "🌡")
    if domain == "media_player" and dc:
        return MEDIA_ICON.get(dc, DOMAIN_ICON["media_player"])
    if domain == "light":
        return "💡" if st == "on" else "🌑"
    if domain == "lock":
        return "🔒" if st == "locked" else "🔓"
    if domain == "cover" and dc == "garage":
        return "🚗"
    return DOMAIN_ICON.get(domain, "❔")
