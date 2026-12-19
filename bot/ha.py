"""Асинхронный клиент REST и WebSocket API Home Assistant."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import aiohttp

from .retry import with_retry

log = logging.getLogger(__name__)

# Идемпотентные сервисы: запрос можно безопасно повторить при временном сбое
IDEMPOTENT_SERVICES = {
    "turn_on", "turn_off", "toggle", "lock", "unlock",
    "set_percentage", "set_temperature", "open_cover", "close_cover",
    "open", "close", "set_brightness",
}


class HomeAssistantError(Exception):
    """Ошибка API Home Assistant (неверный токен, 404 и т.п.)."""


class HomeAssistantConnectionError(HomeAssistantError):
    """Нет связи с сервером Home Assistant."""


def token_fingerprint(token: str) -> str:
    """Отпечаток токена для логов: первые и последние 4 символа хэша.

    Сам токен в лог не попадает — по отпечатку можно понять, какой именно
    токен используется, не раскрывая его.
    """
    if not token:
        return "----"
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return f"{digest[:4]}…{digest[-4:]}"


class HomeAssistantClient:
    """Тонкая обёртка над /api/states и /api/services."""

    def __init__(self, base_url: str, token: str, timeout: float = 10.0) -> None:
        self._base = base_url.rstrip("/")
        self._token = token
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._session: aiohttp.ClientSession | None = None

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                headers={"Authorization": f"Bearer {self._token}"},
                timeout=self._timeout,
            )
        return self._session

    async def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        ok_404: bool = False,
    ) -> Any:
        session = await self._ensure_session()
        url = f"{self._base}{path}"
        try:
            async with session.request(method, url, json=payload) as resp:
                if resp.status == 404 and ok_404:
                    return None
                if resp.status == 401:
                    log.error(
                        "Home Assistant отклонил токен (HTTP 401), отпечаток=%s — проверьте HA_TOKEN",
                        token_fingerprint(self._token),
                    )
                    raise HomeAssistantError(
                        "Home Assistant отклонил токен (HTTP 401) — проверьте HA_TOKEN"
                    )
                if resp.status == 404:
                    raise HomeAssistantError(f"Home Assistant: путь не найден (HTTP 404): {path}")
                resp.raise_for_status()
                if resp.content_type and resp.content_type.startswith("application/json"):
                    return await resp.json()
                return await resp.text()
        except asyncio.TimeoutError as e:
            raise HomeAssistantConnectionError("Таймаут запроса к Home Assistant") from e
        except aiohttp.ClientError as e:
            raise HomeAssistantConnectionError(
                f"Нет связи с Home Assistant ({type(e).__name__})"
            ) from e

    async def ping(self) -> dict[str, Any]:
        """Быстрая проверка доступности API."""
        return await self._request("GET", "/api/")

    async def config(self) -> dict[str, Any]:
        """Конфигурация HA: версия, имя дома и т.д."""
        return await self._request("GET", "/api/config")

    async def states(self) -> list[dict[str, Any]]:
        """Все сущности и их состояния."""
        return await self._request("GET", "/api/states")

    async def state(self, entity_id: str) -> dict[str, Any] | None:
        """Состояние одной сущности (None, если не найдена)."""
        return await self._request("GET", f"/api/states/{entity_id}", ok_404=True)

    async def call_service(
        self,
        domain: str,
        service: str,
        entity_id: str | list[str] | None = None,
        **data: Any,
    ) -> list[dict[str, Any]]:
        """Вызов сервиса, например light.turn_on."""
        payload: dict[str, Any] = {}
        if entity_id:
            payload["entity_id"] = entity_id
        payload.update(data)
        path = f"/api/services/{domain}/{service}"

        async def do() -> list[dict[str, Any]]:
            result = await self._request("POST", path, payload=payload)
            return result if isinstance(result, list) else []

        if service in IDEMPOTENT_SERVICES:
            return await with_retry(do, attempts=3, delay=0.6)
        return await do()

    async def camera_snapshot(self, entity_id: str) -> bytes | None:
        """JPEG-снимок камеры через /api/camera_proxy (None, если недоступно)."""
        session = await self._ensure_session()
        url = f"{self._base}/api/camera_proxy/{entity_id}"
        try:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return None
                return await resp.read()
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return None

    async def ws_command(self, command: str, timeout: float = 15.0) -> Any:
        """Выполнить команду через WebSocket API (config/*_registry/list и др.).

        В свежих версиях Home Assistant REST-эндпоинты реестров недоступны,
        а WebSocket работает всегда.
        """
        session = await self._ensure_session()
        ws_url = self._base.replace("https://", "wss://").replace("http://", "ws://")
        ws_url = f"{ws_url}/api/websocket"
        try:
            async with session.ws_connect(
                ws_url, heartbeat=30, timeout=aiohttp.ClientWSTimeout(ws_close=timeout)
            ) as ws:
                # 1) сервер требует авторизации
                msg = await asyncio.wait_for(ws.receive_json(), timeout=timeout)
                if msg.get("type") != "auth_required":
                    raise HomeAssistantError(f"Неожиданный ответ WebSocket: {msg.get('type')}")
                # 2) авторизация токеном
                await ws.send_json({"type": "auth", "access_token": self._token})
                msg = await asyncio.wait_for(ws.receive_json(), timeout=timeout)
                if msg.get("type") == "auth_invalid":
                    raise HomeAssistantError("WebSocket: токен отклонён")
                if msg.get("type") != "auth_ok":
                    raise HomeAssistantError(f"WebSocket: авторизация не удалась ({msg.get('type')})")
                # 3) команда
                await ws.send_json({"id": 1, "type": command})
                while True:
                    msg = await asyncio.wait_for(ws.receive_json(), timeout=timeout)
                    if msg.get("type") == "result" and msg.get("id") == 1:
                        if not msg.get("success"):
                            raise HomeAssistantError(
                                f"WebSocket: команда {command} не выполнена — {msg.get('error')}"
                            )
                        return msg.get("result")
                    if msg.get("type") == "event":
                        continue
        except asyncio.TimeoutError as e:
            raise HomeAssistantConnectionError(f"Таймаут WebSocket-команды {command}") from e
        except aiohttp.ClientError as e:
            raise HomeAssistantConnectionError(f"WebSocket недоступен: {e}") from e
        raise HomeAssistantError(f"WebSocket: не дождались результата {command}")

    async def history(self, entity_id: str, hours: int = 24) -> list[float]:
        """Числовой ряд состояний сущности за последние часы."""
        start = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
        path = (
            f"/api/history/period/{start}"
            f"?filter_entity_id={entity_id}&significant_changes_only=1"
        )
        data = await self._request("GET", path, ok_404=True)
        return parse_history(data)


def parse_history(data: Any) -> list[float]:
    """Ответ /api/history/period → плоский числовой ряд."""
    values: list[float] = []
    if not isinstance(data, list):
        return values
    for series in data:
        if not isinstance(series, list):
            continue
        for item in series:
            if not isinstance(item, dict):
                continue
            try:
                values.append(float(str(item.get("state")).replace(",", ".")))
            except (TypeError, ValueError):
                continue
    return values
