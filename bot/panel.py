"""Веб-панель управления: JSON API и статика.

Панель живёт на том же aiohttp-сервере, что и приёмник уведомлений:
  /panel          — статика (одна страница)
  /login /logout  — вход и выход
  /api/*          — JSON API

Доступ: два токена в .env —
  PANEL_TOKEN       — админ (управление устройствами);
  PANEL_READ_TOKEN  — только просмотр.
После входа выдаётся сессия в cookie HttpOnly; изменяющие запросы требуют
заголовок X-Panel-Request (простая защита от CSRF вместе с SameSite=Strict).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from aiohttp import web

from . import __version__, actions, alerts, cards, energy, logbook, macros, presence, rooms, schedules
from .config import Config
from .config_editor import ConfigEditor, ConfigError
from .ha import HomeAssistantClient
from .storage import StateStore

log = logging.getLogger(__name__)

SESSION_TTL = 24 * 3600  # сутки
COOKIE_NAME = "ha_panel"
CSRF_HEADER = "X-Panel-Request"
PAGE_SIZE = 60

SAFE_ATTRIBUTES = (
    "friendly_name", "unit", "device_class", "brightness", "color_temp_kelvin",
    "supported_color_modes", "current_temperature", "temperature",
    "current_humidity", "hvac_modes", "hvac_action", "current_position",
    "volume_level", "media_title", "media_artist", "effect", "percentage",
    "battery_level", "position", "preset_mode", "fan_mode", "swing_mode",
)

DOMAIN_ICONS = {
    "light": "💡", "switch": "🔌", "input_boolean": "🎛", "climate": "🌡",
    "sensor": "📊", "binary_sensor": "🛰", "cover": "🪟", "media_player": "📺",
    "scene": "🎭", "script": "📜", "lock": "🔒", "fan": "🌀", "vacuum": "🤖",
    "button": "🔘", "alarm_control_panel": "🛡", "camera": "📷",
    "person": "👤", "device_tracker": "📍", "automation": "🤖", "water_heater": "♨️",
}


class Session:
    """Сессия панели: роль и срок действия."""

    __slots__ = ("role", "expires")

    def __init__(self, role: str) -> None:
        self.role = role
        self.expires = time.time() + SESSION_TTL

    @property
    def expired(self) -> bool:
        return time.time() > self.expires


class RateLimiter:
    """Простой лимитер: N обращений в окне на одного клиента."""

    def __init__(self, limit: int = 120, window: float = 60.0) -> None:
        self.limit = limit
        self.window = window
        self._hits: dict[str, tuple[int, float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        count, started = self._hits.get(key, (0, now))
        if now - started > self.window:
            count, started = 0, now
        count += 1
        self._hits[key] = (count, started)
        if len(self._hits) > 512:
            self._hits = {k: v for k, v in self._hits.items() if now - v[1] < self.window}
        return count <= self.limit


class Panel:
    """Состояние и обработчики веб-панели."""

    def __init__(self, cfg: Config, ha: HomeAssistantClient, store: StateStore) -> None:
        self.cfg = cfg
        self.ha = ha
        self.store = store
        self.sessions: dict[str, Session] = {}
        self.limiter = RateLimiter()
        self.editor = ConfigEditor({
            "macros": cfg.macros_file,
            "schedules": cfg.schedules_file,
            "alerts": cfg.alerts_file,
        })

    # ─────────────────────────── авторизация ───────────────────────────

    def role_for_token(self, token: str) -> str | None:
        """Роль по токену: admin / viewer / None."""
        token = token.strip()
        if not token:
            return None
        if self.cfg.panel_token and secrets.compare_digest(token, self.cfg.panel_token):
            return "admin"
        if self.cfg.panel_read_token and secrets.compare_digest(token, self.cfg.panel_read_token):
            return "viewer"
        return None

    def _session(self, request: web.Request) -> Session | None:
        sid = request.cookies.get(COOKIE_NAME, "")
        session = self.sessions.get(sid)
        if session is None:
            return None
        if session.expired:
            self.sessions.pop(sid, None)
            return None
        return session

    def _require(self, request: web.Request) -> tuple[Session | None, web.Response | None]:
        client = request.remote or "?"
        if not self.limiter.allow(client):
            return None, web.json_response({"error": "too many requests"}, status=429)
        session = self._session(request)
        if session is None:
            return None, web.json_response({"error": "unauthorized"}, status=401)
        return session, None

    def _require_admin(self, request: web.Request) -> tuple[Session | None, web.Response | None]:
        session, error = self._require(request)
        if error is not None or session is None:
            return None, error or web.json_response({"error": "unauthorized"}, status=401)
        if session.role != "admin":
            return None, web.json_response({"error": "forbidden"}, status=403)
        return session, None

    @staticmethod
    def _csrf_ok(request: web.Request) -> bool:
        return request.headers.get(CSRF_HEADER, "") != ""

    # ─────────────────────────── маршруты ───────────────────────────

    async def handle_login(self, request: web.Request) -> web.Response:
        try:
            payload = await request.json()
        except Exception:
            return web.json_response({"error": "invalid json"}, status=400)
        token = str((payload or {}).get("token", ""))
        role = self.role_for_token(token)
        if role is None:
            log.warning("Панель: попытка входа с неверным токеном")
            return web.json_response({"error": "invalid token"}, status=401)
        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = Session(role)
        response = web.json_response({"ok": True, "role": role})
        response.set_cookie(
            COOKIE_NAME,
            sid,
            httponly=True,
            samesite="Strict",
            secure=self.cfg.panel_host not in ("127.0.0.1", "localhost"),
            max_age=SESSION_TTL,
        )
        return response

    async def handle_logout(self, request: web.Request) -> web.Response:
        sid = request.cookies.get(COOKIE_NAME, "")
        self.sessions.pop(sid, None)
        response = web.json_response({"ok": True})
        response.del_cookie(COOKIE_NAME)
        return response

    async def handle_whoami(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        return web.json_response({"role": session.role})

    async def handle_overview(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None:
            return error
        try:
            return web.json_response(await self._overview())
        except Exception as e:
            log.warning("Панель: обзор не собран: %s", e)
            return web.json_response({"error": str(e)}, status=502)

    async def _overview(self) -> dict[str, Any]:
        conf = await self.ha.config()
        states = await self.ha.states()

        def by_domain(domain: str) -> list[dict]:
            return [s for s in states if str(s.get("entity_id", "")).startswith(domain + ".")]

        lights = by_domain("light")
        lights_on = [s for s in lights if s.get("state") == "on"]
        locks = by_domain("lock")
        locked = [s for s in locks if s.get("state") == "locked"]

        climate = {}
        climates = by_domain("climate")
        if climates:
            attrs = climates[0].get("attributes") or {}
            climate = {
                "name": attrs.get("friendly_name") or climates[0].get("entity_id"),
                "current": attrs.get("current_temperature"),
                "target": attrs.get("temperature"),
                "mode": climates[0].get("state"),
            }

        power_w = 0.0
        for s in by_domain("sensor"):
            attrs = s.get("attributes") or {}
            if attrs.get("device_class") != "power":
                continue
            try:
                power_w += float(str(s.get("state")).replace(",", "."))
            except (TypeError, ValueError):
                continue

        people = presence.collect(states)
        home = [p["name"] for p in people if presence.is_home(p)]
        away = [p["name"] for p in people if not presence.is_home(p)]

        problems = []
        for s in states:
            if s.get("state") in ("unavailable", "unknown"):
                attrs = s.get("attributes") or {}
                problems.append({
                    "entity_id": s.get("entity_id"),
                    "name": attrs.get("friendly_name") or s.get("entity_id"),
                    "state": s.get("state"),
                })

        alerts = []
        for s in states:
            attrs = s.get("attributes") or {}
            dc = attrs.get("device_class")
            if s.get("entity_id", "").startswith("binary_sensor.") and s.get("state") == "on" and dc in (
                "moisture", "gas", "smoke", "carbon_monoxide", "safety", "tamper",
            ):
                alerts.append({
                    "entity_id": s.get("entity_id"),
                    "name": attrs.get("friendly_name") or s.get("entity_id"),
                    "text": cards.binary_label(dc, True, "ru"),
                })

        return {
            "location": (conf.get("location") or {}).get("name") or "Умный дом",
            "ha_version": conf.get("version"),
            "entities_total": len(states),
            "lights": {"on": len(lights_on), "total": len(lights)},
            "climate": climate,
            "locks": {"locked": len(locked), "total": len(locks)},
            "power_w": round(power_w, 1),
            "presence": {"home": home, "away": away},
            "problems": problems[:20],
            "alerts": alerts,
            "generated_at": time.time(),
        }

    async def handle_entities(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None:
            return error
        try:
            states = await self.ha.states()
        except Exception as e:
            return web.json_response({"error": str(e)}, status=502)

        domain = request.query.get("domain", "").strip()
        query = request.query.get("q", "").strip().lower()
        page = max(1, int(request.query.get("page", "1") or 1))
        size = min(200, max(1, int(request.query.get("size", str(PAGE_SIZE)) or PAGE_SIZE)))

        items = []
        for s in states:
            eid = str(s.get("entity_id", ""))
            dom = eid.split(".", 1)[0]
            if domain and dom != domain:
                continue
            attrs = s.get("attributes") or {}
            name = str(attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").capitalize())
            if query and query not in name.lower() and query not in eid.lower():
                continue
            items.append({
                "entity_id": eid,
                "name": name,
                "domain": dom,
                "icon": DOMAIN_ICONS.get(dom, "•"),
                "state": s.get("state"),
                "unit": attrs.get("unit"),
                "brightness": _brightness_pct(attrs),
            })

        total = len(items)
        start = (page - 1) * size
        return web.json_response({
            "items": items[start:start + size],
            "total": total,
            "page": page,
            "size": size,
            "pages": max(1, (total + size - 1) // size),
        })

    async def handle_entity(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        eid = request.match_info.get("entity_id", "")
        try:
            state = await self.ha.state(eid)
        except Exception as e:
            return web.json_response({"error": str(e)}, status=502)
        if state is None:
            return web.json_response({"error": "not found"}, status=404)
        attrs = state.get("attributes") or {}
        domain = eid.split(".", 1)[0]
        spec = self.store.get_alerts().get(eid)
        history: list[float] = []
        if domain == "sensor":
            try:
                history = await self.ha.history(eid, hours=24)
            except Exception:
                history = []
        return web.json_response({
            "entity_id": eid,
            "name": attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").capitalize(),
            "domain": domain,
            "icon": DOMAIN_ICONS.get(domain, "•"),
            "state": state.get("state"),
            "attributes": {k: attrs.get(k) for k in SAFE_ATTRIBUTES if k in attrs},
            "history": history,
            "threshold": spec,
            "can_control": session.role == "admin" and domain in CONTROLLABLE,
            "actions": CONTROLLABLE.get(domain, []),
        })

    async def handle_action(self, request: web.Request) -> web.Response:
        session, error = self._require_admin(request)
        if error is not None:
            return error
        if not self._csrf_ok(request):
            return web.json_response({"error": "missing X-Panel-Request header"}, status=400)
        eid = request.match_info.get("entity_id", "")
        try:
            payload = await request.json()
        except Exception:
            return web.json_response({"error": "invalid json"}, status=400)
        action = str((payload or {}).get("action", ""))
        arg = str((payload or {}).get("arg", ""))
        if action not in CONTROLLABLE.get(eid.split(".", 1)[0], []):
            return web.json_response({"error": "unsupported action"}, status=400)
        try:
            message = await actions.apply_action(self.ha, eid, action, arg)
        except Exception as e:
            log.warning("Панель: действие %s (%s) не выполнено: %s", action, eid, e)
            return web.json_response({"error": str(e)}, status=502)
        state = await self.ha.state(eid)
        return web.json_response({
            "ok": True,
            "message": message,
            "state": (state or {}).get("state"),
        })

    async def handle_rooms(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        try:
            items, err = await rooms.load_rooms(self.ha)
        except Exception as e:
            return web.json_response({"error": str(e)}, status=502)
        return web.json_response({
            "rooms": [
                {
                    "area_id": r["area_id"],
                    "name": r["name"],
                    "icon": r["icon"],
                    "count": len(r["items"]),
                    "items": r["items"][:30],
                }
                for r in items
            ],
            "error": err,
        })

    async def handle_energy(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        try:
            return web.json_response(await energy.summary(self.ha))
        except Exception as e:
            return web.json_response({"error": str(e)}, status=502)

    async def handle_logbook(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        hours = min(168, max(1, int(request.query.get("hours", "24") or 24)))
        try:
            return web.json_response(await logbook.summary(self.ha, hours=hours))
        except Exception as e:
            return web.json_response({"error": str(e)}, status=502)

    async def handle_macros(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        items = macros.load(self.cfg.macros_file)
        return web.json_response({
            "macros": [
                {
                    "index": i,
                    "name": m["name"],
                    "icon": m["icon"],
                    "steps": [macros.step_text(s) for s in m["steps"]],
                }
                for i, m in enumerate(items)
            ],
            "can_run": session.role == "admin",
        })

    async def handle_macro_run(self, request: web.Request) -> web.Response:
        session, error = self._require_admin(request)
        if error is not None:
            return error
        if not self._csrf_ok(request):
            return web.json_response({"error": "missing X-Panel-Request header"}, status=400)
        try:
            index = int(request.match_info.get("index", "-1"))
        except ValueError:
            index = -1
        items = macros.load(self.cfg.macros_file)
        if index < 0 or index >= len(items):
            return web.json_response({"error": "macro not found"}, status=404)
        macro = items[index]
        try:
            states = await self.ha.states()
            results = await macros.run_macro(self.ha, macro, states)
        except Exception as e:
            return web.json_response({"error": str(e)}, status=502)
        ok = sum(1 for _, good in results if good)
        return web.json_response({
            "ok": True,
            "name": macro["name"],
            "done": ok,
            "total": len(results),
            "steps": [{"text": t, "ok": good} for t, good in results],
        })

    async def handle_schedules(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        items = schedules.load(self.cfg.schedules_file)
        now = datetime.now()
        return web.json_response({
            "schedules": [
                {
                    "name": s["name"],
                    "icon": s["icon"],
                    "cron": s["cron"].expression,
                    "description": s["cron"].describe(),
                    "next_run": (
                        s["cron"].next_run(now).strftime("%d.%m %H:%M")
                        if s["cron"].next_run(now) else None
                    ),
                    "steps": len(s["steps"]),
                }
                for s in items
            ],
        })

    async def handle_thresholds(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        specs = dict(self.store.get_alerts())
        try:
            specs.update(alerts.load_file(self.cfg.alerts_file))
        except Exception:
            pass
        return web.json_response({
            "thresholds": [
                {"entity_id": eid, **spec} for eid, spec in specs.items()
            ],
            "can_edit": session.role == "admin",
        })

    async def handle_threshold_set(self, request: web.Request) -> web.Response:
        session, error = self._require_admin(request)
        if error is not None:
            return error
        if not self._csrf_ok(request):
            return web.json_response({"error": "missing X-Panel-Request header"}, status=400)
        try:
            payload = await request.json()
        except Exception:
            return web.json_response({"error": "invalid json"}, status=400)
        eid = str((payload or {}).get("entity_id", ""))
        mode = str((payload or {}).get("mode", ""))
        if not eid or mode not in ("above", "below", "off"):
            return web.json_response({"error": "bad request"}, status=400)
        spec = dict(self.store.get_alerts().get(eid) or {})
        if mode == "off":
            self.store.remove_alert(eid)
            spec = {}
        else:
            try:
                spec[mode] = float((payload or {}).get("value"))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return web.json_response({"error": "bad value"}, status=400)
            self.store.set_alert(eid, spec)
        self.store.flush()
        return web.json_response({"ok": True, "entity_id": eid, "spec": spec})

    async def handle_settings(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        try:
            conf = await self.ha.config()
            entities = len(await self.ha.states())
        except Exception:
            conf, entities = {}, 0
        return web.json_response({
            "role": session.role,
            "bot_version": __version__,
            "ha_version": conf.get("version"),
            "location": (conf.get("location") or {}).get("name"),
            "entities": entities,
            "ha_url": self.cfg.ha_base_url,
            "panel_host": self.cfg.panel_host,
            "notify_enabled": bool(self.cfg.notify_port),
            "watchdog_interval": self.cfg.watchdog_interval,
            "watchdog_command": self.cfg.watchdog_command,
            "default_lang": self.cfg.default_lang,
            "files": {
                "state": self.cfg.state_file,
                "macros": self.cfg.macros_file,
                "schedules": self.cfg.schedules_file,
                "alerts": self.cfg.alerts_file,
            },
        })

    # ─────────────────────── редактор конфигов ───────────────────────

    async def handle_config_get(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        kind = request.match_info.get("kind", "")
        try:
            data = self.editor.read(kind)
        except ConfigError as e:
            return web.json_response({"error": str(e)}, status=400)
        return web.json_response({
            "kind": kind,
            "data": data,
            "raw": self.editor.read_raw(kind),
            "has_backup": self.editor.has_backup(kind),
            "can_edit": session.role == "admin",
        })

    async def _config_payload(self, request: web.Request) -> Any:
        try:
            payload = await request.json()
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        return payload.get("data")

    async def handle_config_preview(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        kind = request.match_info.get("kind", "")
        data = await self._config_payload(request)
        if data is None:
            return web.json_response({"error": "invalid json"}, status=400)
        try:
            return web.json_response(self.editor.preview(kind, data))
        except ConfigError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_config_save(self, request: web.Request) -> web.Response:
        session, error = self._require_admin(request)
        if error is not None:
            return error
        if not self._csrf_ok(request):
            return web.json_response({"error": "missing X-Panel-Request header"}, status=400)
        kind = request.match_info.get("kind", "")
        data = await self._config_payload(request)
        if data is None:
            return web.json_response({"error": "invalid json"}, status=400)
        try:
            result = self.editor.save(kind, data)
        except ConfigError as e:
            return web.json_response({"error": str(e), "saved": False}, status=400)
        return web.json_response(result)

    async def handle_config_rollback(self, request: web.Request) -> web.Response:
        session, error = self._require_admin(request)
        if error is not None:
            return error
        if not self._csrf_ok(request):
            return web.json_response({"error": "missing X-Panel-Request header"}, status=400)
        kind = request.match_info.get("kind", "")
        try:
            return web.json_response(self.editor.rollback(kind))
        except ConfigError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def handle_config_delete(self, request: web.Request) -> web.Response:
        session, error = self._require_admin(request)
        if error is not None:
            return error
        if not self._csrf_ok(request):
            return web.json_response({"error": "missing X-Panel-Request header"}, status=400)
        kind = request.match_info.get("kind", "")
        item = request.match_info.get("item", "")
        try:
            current = self.editor.read(kind)
        except ConfigError as e:
            return web.json_response({"error": str(e)}, status=400)
        if kind == "alerts":
            if item not in current:
                return web.json_response({"error": "not found"}, status=404)
            current.pop(item)
        else:
            key = "macros" if kind == "macros" else "schedules"
            items = current.get(key)
            if not isinstance(items, list):
                return web.json_response({"error": "not found"}, status=404)
            try:
                index = int(item)
            except ValueError:
                return web.json_response({"error": "not found"}, status=404)
            if index < 0 or index >= len(items):
                return web.json_response({"error": "not found"}, status=404)
            items.pop(index)
            current[key] = items
        try:
            result = self.editor.save(kind, current)
        except ConfigError as e:
            return web.json_response({"error": str(e), "saved": False}, status=400)
        return web.json_response(result)

    async def handle_notifications(self, request: web.Request) -> web.Response:
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        try:
            limit = min(200, max(1, int(request.query.get("limit", "60") or 60)))
        except ValueError:
            limit = 60
        return web.json_response({"items": self.store.get_notifications(limit)})

    async def handle_history(self, request: web.Request) -> web.Response:
        """Ряды истории по числовым датчикам — для графиков."""
        session, error = self._require(request)
        if error is not None or session is None:
            return error or web.json_response({"error": "unauthorized"}, status=401)
        try:
            hours = min(720, max(1, int(request.query.get("hours", "24") or 24)))
        except ValueError:
            hours = 24
        domain = request.query.get("domain", "sensor")
        try:
            states = await self.ha.states()
        except Exception as e:
            return web.json_response({"error": str(e)}, status=502)

        wanted = {"temperature", "humidity", "power", "energy", "battery", "pressure", "illuminance"}
        items: list[dict[str, Any]] = []
        for s in states:
            eid = str(s.get("entity_id", ""))
            attrs = s.get("attributes") or {}
            if domain and not eid.startswith(domain + "."):
                continue
            if attrs.get("device_class") not in wanted:
                continue
            try:
                float(str(s.get("state")).replace(",", "."))
            except (TypeError, ValueError):
                continue
            items.append({
                "entity_id": eid,
                "name": attrs.get("friendly_name") or eid.split(".", 1)[-1],
                "unit": attrs.get("unit") or "",
                "device_class": attrs.get("device_class"),
            })
            if len(items) >= 15:
                break

        series: list[dict[str, Any]] = []
        for item in items:
            try:
                values = await self.ha.history(item["entity_id"], hours=hours)
            except Exception:
                values = []
            if len(values) < 2:
                continue
            series.append({
                **item,
                "values": values,
                "min": min(values),
                "max": max(values),
                "avg": round(sum(values) / len(values), 2),
            })
        return web.json_response({"items": series, "hours": hours})

    async def handle_miniapp(self, request: web.Request) -> web.Response:
        """Вход в панель как Mini App: проверка initData от Telegram."""
        try:
            payload = await request.json()
        except Exception:
            return web.json_response({"error": "invalid json"}, status=400)
        init_data = str((payload or {}).get("initData", ""))
        user = self.verify_miniapp(init_data)
        if user is None:
            return web.json_response({"error": "invalid initData"}, status=401)
        uid = user.get("id")
        role = self.role_for_user(uid)
        if role is None:
            return web.json_response({"error": "forbidden"}, status=403)
        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = Session(role)
        response = web.json_response({"ok": True, "role": role})
        response.set_cookie(
            COOKIE_NAME,
            sid,
            httponly=True,
            samesite="Strict",
            secure=self.cfg.panel_host not in ("127.0.0.1", "localhost"),
            max_age=SESSION_TTL,
        )
        return response

    def role_for_user(self, user_id: Any) -> str | None:
        """Роль по Telegram ID пользователя."""
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return None
        if self.cfg.allowed_user_ids and uid in self.cfg.allowed_user_ids:
            return "admin"
        if self.cfg.view_only_user_ids and uid in self.cfg.view_only_user_ids:
            return "viewer"
        return None

    def verify_miniapp(self, init_data: str) -> dict[str, Any] | None:
        """Проверить подпись initData (Telegram Mini App)."""
        if not init_data or not self.cfg.bot_token:
            return None
        pairs: dict[str, str] = {}
        for chunk in init_data.split("&"):
            if "=" not in chunk:
                continue
            key, _, value = chunk.partition("=")
            # значения в initData URL-кодированы, а подпись считается по декодированным
            pairs[key] = unquote(value)
        received = pairs.pop("hash", "")
        if not received:
            return None
        check_string = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
        secret = hmac.new(b"WebAppData", self.cfg.bot_token.encode("utf-8"), hashlib.sha256).digest()
        expected = hmac.new(secret, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, received):
            return None
        raw_user = pairs.get("user")
        if not raw_user:
            return None
        try:
            user = json.loads(raw_user)
        except json.JSONDecodeError:
            return None
        return user if isinstance(user, dict) else None

    async def handle_index(self, request: web.Request) -> web.Response:
        """Статика панели."""
        path = ui_file()
        if path is None:
            return web.Response(text="UI not packaged", status=404)
        return web.Response(
            body=path.read_bytes(),
            content_type="text/html",
            charset="utf-8",
        )

    # ─────────────────────────── регистрация ───────────────────────────

    def register(self, app: web.Application) -> None:
        app.router.add_post("/login", self.handle_login)
        app.router.add_post("/logout", self.handle_logout)
        app.router.add_get("/api/whoami", self.handle_whoami)
        app.router.add_get("/api/overview", self.handle_overview)
        app.router.add_get("/api/entities", self.handle_entities)
        app.router.add_get("/api/entity/{entity_id}", self.handle_entity)
        app.router.add_post("/api/entity/{entity_id}/action", self.handle_action)
        app.router.add_get("/api/rooms", self.handle_rooms)
        app.router.add_get("/api/energy", self.handle_energy)
        app.router.add_get("/api/logbook", self.handle_logbook)
        app.router.add_get("/api/macros", self.handle_macros)
        app.router.add_post("/api/macros/{index}/run", self.handle_macro_run)
        app.router.add_get("/api/schedules", self.handle_schedules)
        app.router.add_get("/api/thresholds", self.handle_thresholds)
        app.router.add_post("/api/thresholds", self.handle_threshold_set)
        app.router.add_get("/api/settings", self.handle_settings)
        app.router.add_get("/api/notifications", self.handle_notifications)
        app.router.add_get("/api/history", self.handle_history)
        app.router.add_post("/api/miniapp", self.handle_miniapp)
        app.router.add_get("/api/config/{kind}", self.handle_config_get)
        app.router.add_post("/api/config/{kind}/preview", self.handle_config_preview)
        app.router.add_put("/api/config/{kind}", self.handle_config_save)
        app.router.add_post("/api/config/{kind}/rollback", self.handle_config_rollback)
        app.router.add_delete("/api/config/{kind}/{item}", self.handle_config_delete)
        app.router.add_get("/panel", self.handle_index)
        app.router.add_get("/panel/", self.handle_index)


CONTROLLABLE: dict[str, list[str]] = {
    "light": ["toggle", "bri", "ct"],
    "switch": ["toggle"],
    "input_boolean": ["toggle"],
    "fan": ["toggle", "bri"],
    "cover": ["op", "pos"],
    "climate": ["temp", "hvac"],
    "media_player": ["op"],
    "lock": ["lock", "unlock"],
    "automation": ["toggle", "run"],
    "scene": ["run"],
    "script": ["run"],
    "button": ["run"],
    "vacuum": ["op"],
}


def _brightness_pct(attrs: dict[str, Any]) -> int | None:
    raw = attrs.get("brightness")
    if raw is None:
        return None
    try:
        return max(1, min(100, round(int(raw) / 255 * 100)))
    except (TypeError, ValueError):
        return None


def ui_file() -> Path | None:
    """Путь к index.html панели (в собранном бинарнике — в _MEIPASS)."""
    import sys

    base = getattr(sys, "_MEIPASS", None)
    candidates = []
    if base:
        candidates.append(Path(base) / "bot" / "webui" / "index.html")
    candidates.append(Path(__file__).resolve().parent / "webui" / "index.html")
    for path in candidates:
        if path.exists():
            return path
    return None
