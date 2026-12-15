"""Тесты логики действий с mock-HA (без сети и токенов).

Запуск: python -X utf8 tests/test_actions.py
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot.actions import apply_action, turn_off_all

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


class FakeHA:
    """Минимальный клиент Home Assistant: отдаёт состояния и пишет вызовы."""

    def __init__(self, states: dict[str, dict]):
        self._states = states
        self.calls: list[tuple] = []

    async def state(self, entity_id):
        return self._states.get(entity_id)

    async def states(self):
        return list(self._states.values())

    async def call_service(self, domain, service, entity_id=None, **data):
        self.calls.append((domain, service, entity_id, data))
        self._apply(domain, service, entity_id, data)
        return []

    def _apply(self, domain, service, entity_id, data):
        """Как в HA: сервис меняет состояние сущности."""
        ids = entity_id if isinstance(entity_id, list) else [entity_id]
        for eid in ids:
            st = self._states.get(eid)
            if st is None:
                continue
            if domain == "light" and service == "turn_on":
                st["state"] = "on"
                pct = data.get("brightness_pct")
                if pct is not None:
                    st.setdefault("attributes", {})["brightness"] = int(round(pct * 255 / 100))
            elif domain == "light" and service == "turn_off":
                st["state"] = "off"
            elif domain == "fan" and service == "set_percentage":
                st.setdefault("attributes", {})["percentage"] = data.get("percentage")
            elif domain == "climate" and service == "set_temperature":
                st.setdefault("attributes", {})["temperature"] = data.get("temperature")


async def main() -> None:
    global _checks

    # ── свет ──
    ha = FakeHA({
        "light.a": {"entity_id": "light.a", "state": "on",
                    "attributes": {"brightness": 128, "friendly_name": "Люстра"}},
    })
    msg = await apply_action(ha, "light.a", "toggle", "")
    check("Переключено" in msg, f"toggle light: {msg}")
    check(ha.calls[-1] == ("homeassistant", "toggle", "light.a", {}), f"toggle call: {ha.calls[-1]}")

    msg = await apply_action(ha, "light.a", "bri", "50")
    check(ha.calls[-1] == ("light", "turn_on", "light.a", {"brightness_pct": 50}), f"bri preset: {ha.calls[-1]}")
    check("50%" in msg, f"bri message: {msg}")

    msg = await apply_action(ha, "light.a", "bri", "-10")
    check(ha.calls[-1][3]["brightness_pct"] == 40, f"bri -10: {ha.calls[-1]}")
    msg = await apply_action(ha, "light.a", "bri", "+10")
    check(ha.calls[-1][3]["brightness_pct"] == 50, f"bri +10: {ha.calls[-1]}")
    msg = await apply_action(ha, "light.a", "bri", "+10")
    check(ha.calls[-1][3]["brightness_pct"] == 60, f"bri +10 again: {ha.calls[-1]}")

    msg = await apply_action(ha, "light.a", "ct", "4000")
    check(ha.calls[-1][3]["color_temp_kelvin"] == 4000, f"color temp: {ha.calls[-1]}")

    # ── климат ──
    ha2 = FakeHA({
        "climate.a": {"entity_id": "climate.a", "state": "heat",
                      "attributes": {"temperature": 22.0, "current_temperature": 21.0}},
    })
    msg = await apply_action(ha2, "climate.a", "temp", "+0.5")
    check(ha2.calls[-1] == ("climate", "set_temperature", "climate.a", {"temperature": 22.5}), f"temp +: {ha2.calls[-1]}")
    msg = await apply_action(ha2, "climate.a", "temp", "-0.5")
    check(ha2.calls[-1][3]["temperature"] == 22.0, f"temp -: {ha2.calls[-1]}")
    msg = await apply_action(ha2, "climate.a", "hvac", "cool")
    check(ha2.calls[-1] == ("climate", "set_hvac_mode", "climate.a", {"hvac_mode": "cool"}), f"hvac: {ha2.calls[-1]}")

    # ── шторы ──
    ha3 = FakeHA({"cover.a": {"entity_id": "cover.a", "state": "open", "attributes": {}}})
    await apply_action(ha3, "cover.a", "op", "close")
    check(ha3.calls[-1][:3] == ("cover", "close_cover", "cover.a"), f"cover close: {ha3.calls[-1]}")
    await apply_action(ha3, "cover.a", "pos", "30")
    check(ha3.calls[-1] == ("cover", "set_cover_position", "cover.a", {"position": 30}), f"cover pos: {ha3.calls[-1]}")

    # ── медиа ──
    ha4 = FakeHA({"media_player.a": {"entity_id": "media_player.a", "state": "playing", "attributes": {}}})
    await apply_action(ha4, "media_player.a", "op", "playpause")
    check(ha4.calls[-1][:3] == ("media_player", "media_play_pause", "media_player.a"), f"media: {ha4.calls[-1]}")
    await apply_action(ha4, "media_player.a", "op", "volup")
    check(ha4.calls[-1][:3] == ("media_player", "volume_up", "media_player.a"), f"volume: {ha4.calls[-1]}")

    # ── замок ──
    ha5 = FakeHA({"lock.a": {"entity_id": "lock.a", "state": "locked", "attributes": {}}})
    msg = await apply_action(ha5, "lock.a", "unlock", "")
    check(ha5.calls[-1][:3] == ("lock", "unlock", "lock.a"), f"unlock: {ha5.calls[-1]}")
    check("Открыто" in msg, f"unlock message: {msg}")
    msg = await apply_action(ha5, "lock.a", "lock", "")
    check(ha5.calls[-1][:3] == ("lock", "lock", "lock.a"), f"lock: {ha5.calls[-1]}")

    # ── автоматизация и сцена ──
    ha6 = FakeHA({
        "automation.a": {"entity_id": "automation.a", "state": "on", "attributes": {}},
        "scene.a": {"entity_id": "scene.a", "state": "unknown", "attributes": {}},
        "button.a": {"entity_id": "button.a", "state": "unknown", "attributes": {}},
    })
    await apply_action(ha6, "automation.a", "run", "")
    check(ha6.calls[-1][:3] == ("automation", "trigger", "automation.a"), f"automation trigger: {ha6.calls[-1]}")
    await apply_action(ha6, "scene.a", "run", "")
    check(ha6.calls[-1][:3] == ("scene", "turn_on", "scene.a"), f"scene run: {ha6.calls[-1]}")
    await apply_action(ha6, "button.a", "run", "")
    check(ha6.calls[-1][:3] == ("button", "press", "button.a"), f"button press: {ha6.calls[-1]}")

    # ── вентилятор ──
    ha7 = FakeHA({"fan.a": {"entity_id": "fan.a", "state": "on", "attributes": {"percentage": 40}}})
    await apply_action(ha7, "fan.a", "bri", "75")
    check(ha7.calls[-1] == ("fan", "set_percentage", "fan.a", {"percentage": 75}), f"fan pct: {ha7.calls[-1]}")

    # ── пылесос ──
    ha8 = FakeHA({
        "vacuum.a": {"entity_id": "vacuum.a", "state": "docked", "attributes": {}},
        "media_player.a": {"entity_id": "media_player.a", "state": "playing", "attributes": {}},
    })
    await apply_action(ha8, "vacuum.a", "op", "start")
    check(ha8.calls[-1][:3] == ("vacuum", "start", "vacuum.a"), f"vacuum start: {ha8.calls[-1]}")

    # ── ошибки ──
    msg = await apply_action(ha8, "light.missing", "toggle", "")
    check("не найдено" in msg, f"missing entity: {msg}")
    msg = await apply_action(ha8, "vacuum.a", "unknown_action", "")
    check("Неизвестное" in msg, f"unknown action: {msg}")
    msg = await apply_action(ha8, "media_player.a", "op", "nonsense")
    check("не поддерживается" in msg, f"unsupported op: {msg}")

    # ── массовое выключение ──
    ha9 = FakeHA({
        "light.on": {"entity_id": "light.on", "state": "on", "attributes": {}},
        "light.off": {"entity_id": "light.off", "state": "off", "attributes": {}},
        "fan.on": {"entity_id": "fan.on", "state": "on", "attributes": {}},
        "switch.on": {"entity_id": "switch.on", "state": "on", "attributes": {}},
    })
    n_lights, n_fans = await turn_off_all(ha9)
    check((n_lights, n_fans) == (1, 1), f"turn_off_all counts: {n_lights},{n_fans}")
    domains = {(c[0], c[1]) for c in ha9.calls}
    check(("light", "turn_off") in domains and ("fan", "turn_off") in domains, f"turn_off services: {domains}")
    check(not any(c[0] == "switch" for c in ha9.calls), "розетки не трогаем")
    light_call = next(c for c in ha9.calls if c[0] == "light")
    check(light_call[2] == ["light.on"], f"выключается только включённый свет: {light_call}")

    # ── если выключать нечего ──
    ha10 = FakeHA({"light.off": {"entity_id": "light.off", "state": "off", "attributes": {}}})
    n_lights, n_fans = await turn_off_all(ha10)
    check((n_lights, n_fans) == (0, 0), "пусто — ноль выключений")
    check(not ha10.calls, "пусто — без вызовов сервисов")

    print(f"OK: {_checks} проверок действий пройдено")


asyncio.run(main())
