"""Хранилище состояния бота в JSON-файле рядом с .env.

Хранит:
  * реестр callback-токенов (token → entity_id), чтобы кнопки в старых
    сообщениях продолжали работать после перезапуска бота;
  * подписки «Следить» (entity_id → раздел и список чатов).

Запись атомарная: сначала временный файл, затем os.replace — при падении
посреди сохранения прежнее состояние не теряется.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

EMPTY: dict[str, Any] = {"callbacks": {}, "watches": {}}


class StateStore:
    """Простое JSON-хранилище состояния бота."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)
        self._data: dict[str, Any] = {
            "callbacks": dict(EMPTY["callbacks"]),
            "watches": dict(EMPTY["watches"]),
        }
        self._dirty = False

    # ─────────────────────────── загрузка/сохранение ───────────────────────────

    def load(self) -> None:
        """Прочитать состояние из файла; отсутствие или порча файла не fatal."""
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            log.info("Файл состояния %s ещё не создан — начинаем с чистого листа", self.path)
            return
        except OSError as e:
            log.warning("Не удалось прочитать %s: %s", self.path, e)
            return
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            log.warning("Файл состояния %s повреждён (%s) — начинаем с чистого листа", self.path, e)
            return
        if not isinstance(data, dict):
            log.warning("Файл состояния %s имеет неверный формат — игнорируем", self.path)
            return
        cbs = data.get("callbacks")
        if isinstance(cbs, dict):
            self._data["callbacks"] = {str(k): str(v) for k, v in cbs.items()}
        wch = data.get("watches")
        if isinstance(wch, dict):
            self._data["watches"] = {
                str(k): v for k, v in wch.items() if isinstance(v, dict)
            }
        log.info(
            "Состояние загружено: callback-ов %d, подписок %d",
            len(self._data["callbacks"]), len(self._data["watches"]),
        )

    def ensure_file(self) -> None:
        """Создать пустой файл состояния, если его ещё нет (для наглядности)."""
        if self.path.exists():
            return
        self._dirty = True
        self.flush()

    def flush(self) -> None:
        """Записать изменения на диск, если они есть."""
        if not self._dirty:
            return
        try:
            parent = self.path.parent
            parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                dir=str(parent or "."), prefix=self.path.name + ".", suffix=".tmp"
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(self._data, fh, ensure_ascii=False, indent=2)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp_name, self.path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            self._dirty = False
        except OSError as e:
            log.warning("Не удалось сохранить состояние в %s: %s", self.path, e)

    # ─────────────────────────── реестр callback-ов ───────────────────────────

    def get_callback(self, token: str) -> str | None:
        return self._data["callbacks"].get(token)

    def get_callbacks(self) -> dict[str, str]:
        return dict(self._data["callbacks"])

    def set_callback(self, token: str, entity_id: str) -> None:
        if self._data["callbacks"].get(token) != entity_id:
            self._data["callbacks"][token] = entity_id
            self._dirty = True

    # ─────────────────────────── подписки слежения ───────────────────────────

    def get_watches(self) -> dict[str, dict[str, Any]]:
        return self._data["watches"]

    def set_watch(self, entity_id: str, section: str, chats: list[int]) -> None:
        self._data["watches"][entity_id] = {"section": section, "chats": sorted(set(chats))}
        self._dirty = True

    def remove_watch(self, entity_id: str) -> None:
        if entity_id in self._data["watches"]:
            del self._data["watches"][entity_id]
            self._dirty = True
