"""Редактор конфигов: макросы, расписание, пороги.

Правила:
  * валидация по схеме до записи — невалидный JSON не попадает в файл;
  * запись атомарная (временный файл + os.replace);
  * перед записью сохраняется резервная копия `.bak`, её можно вернуть;
  * имена файлов фиксированы в конфиге — произвольный путь из запроса не принимается;
  * правки применяются сразу: загрузчики читают файлы при каждом обращении,
    перезапуск бота не нужен.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .schedules import CronSpec

log = logging.getLogger(__name__)

KINDS = ("macros", "schedules", "alerts")

MAX_BYTES = 256 * 1024
MAX_STEPS = 30
MAX_ITEMS = 100
MAX_NAME = 60

_ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
_SERVICE_RE = re.compile(r"^[a-z_]+$")


class ConfigError(Exception):
    """Ошибка валидации или записи конфига."""


def _read_json(path: Path) -> Any:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(f"Файл повреждён: {e}") from e
    except OSError as e:
        raise ConfigError(f"Не удалось прочитать файл: {e}") from e


def _atomic_write(path: Path, content: str) -> None:
    """Записать файл атомарно (временный файл рядом + os.replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)  # noqa: PTH105 — атомарная замена файла
    except Exception:
        try:
            Path(tmp_name).unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _validate_step(step: Any, index: int, errors: list[str]) -> None:
    if not isinstance(step, dict):
        errors.append(f"Шаг {index + 1}: должен быть объектом")
        return
    domain = str(step.get("domain", ""))
    service = str(step.get("service", ""))
    if not domain or not _SERVICE_RE.match(domain):
        errors.append(f"Шаг {index + 1}: неверный домен «{domain}»")
    if not service or not _SERVICE_RE.match(service):
        errors.append(f"Шаг {index + 1}: неверный сервис «{service}»")
    entity = step.get("entity_id")
    if entity is not None and not isinstance(entity, str):
        errors.append(f"Шаг {index + 1}: entity_id должен быть строкой")
    if "temperature" in step and not isinstance(step["temperature"], (int, float)):
        errors.append(f"Шаг {index + 1}: temperature должно быть числом")


def _validate_macros(data: Any) -> tuple[dict, list[str]]:
    errors: list[str] = []
    if isinstance(data, list):
        data = {"macros": data}
    if not isinstance(data, dict):
        return {}, ["Файл должен содержать объект с ключом macros"]
    items = data.get("macros")
    if not isinstance(items, list):
        return {}, ["Ключ macros должен содержать список"]
    if len(items) > MAX_ITEMS:
        errors.append(f"Слишком много сценариев (максимум {MAX_ITEMS})")
    clean: list[dict[str, Any]] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"Сценарий {i + 1}: должен быть объектом")
            continue
        name = str(item.get("name", "")).strip()
        if not name:
            errors.append(f"Сценарий {i + 1}: пустое имя")
        elif len(name) > MAX_NAME:
            errors.append(f"Сценарий {i + 1}: имя длиннее {MAX_NAME} символов")
        steps = item.get("steps")
        if not isinstance(steps, list) or not steps:
            errors.append(f"Сценарий {i + 1}: нужен хотя бы один шаг")
            continue
        if len(steps) > MAX_STEPS:
            errors.append(f"Сценарий {i + 1}: слишком много шагов (максимум {MAX_STEPS})")
        for j, step in enumerate(steps):
            _validate_step(step, j, errors)
        clean.append({
            "name": name,
            "icon": str(item.get("icon") or "⭐")[:4],
            "steps": steps,
            "confirm": bool(item.get("confirm", True)),
        })
    return {"macros": clean}, errors


def _validate_schedules(data: Any) -> tuple[dict, list[str]]:
    errors: list[str] = []
    if isinstance(data, list):
        data = {"schedules": data}
    if not isinstance(data, dict):
        return {}, ["Файл должен содержать объект с ключом schedules"]
    items = data.get("schedules")
    if not isinstance(items, list):
        return {}, ["Ключ schedules должен содержать список"]
    if len(items) > MAX_ITEMS:
        errors.append(f"Слишком много задач (максимум {MAX_ITEMS})")
    clean: list[dict[str, Any]] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"Задача {i + 1}: должна быть объектом")
            continue
        name = str(item.get("name", "")).strip()
        if not name:
            errors.append(f"Задача {i + 1}: пустое имя")
        elif len(name) > MAX_NAME:
            errors.append(f"Задача {i + 1}: имя длиннее {MAX_NAME} символов")
        expression = str(item.get("cron", "")).strip()
        try:
            CronSpec(expression)
        except ValueError as e:
            errors.append(f"Задача {i + 1}: неверное cron-выражение ({e})")
        steps = item.get("steps")
        if not isinstance(steps, list) or not steps:
            errors.append(f"Задача {i + 1}: нужен хотя бы один шаг")
            continue
        for j, step in enumerate(steps):
            _validate_step(step, j, errors)
        clean.append({
            "name": name,
            "icon": str(item.get("icon") or "🕐")[:4],
            "cron": expression,
            "steps": steps,
            "notify": bool(item.get("notify", True)),
        })
    return {"schedules": clean}, errors


def _validate_alerts(data: Any) -> tuple[dict, list[str]]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return {}, ["Файл должен содержать объект: ключ — entity_id, значение — пороги"]
    clean: dict[str, dict[str, Any]] = {}
    for entity_id, spec in data.items():
        eid = str(entity_id)
        if not _ENTITY_RE.match(eid):
            errors.append(f"«{eid}»: ожидается entity_id вида light.kitchen")
            continue
        if not isinstance(spec, dict):
            errors.append(f"«{eid}»: значение должно быть объектом")
            continue
        item: dict[str, Any] = {}
        for key in ("above", "below"):
            if key in spec and spec[key] is not None:
                value = spec[key]
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    errors.append(f"«{eid}»: {key} должно быть числом")
                elif not -273 <= float(value) <= 100000:
                    errors.append(f"«{eid}»: {key} вне разумного диапазона")
                else:
                    item[key] = float(value)
        if "label" in spec and spec["label"] is not None:
            item["label"] = str(spec["label"])[:MAX_NAME]
        action = spec.get("action")
        if action is not None:
            if not isinstance(action, dict):
                errors.append(f"«{eid}»: action должен быть объектом")
            else:
                domain = str(action.get("domain", ""))
                service = str(action.get("service", ""))
                if not _SERVICE_RE.match(domain) or not _SERVICE_RE.match(service):
                    errors.append(f"«{eid}»: в action нужны корректные domain и service")
                else:
                    item["action"] = {
                        "domain": domain,
                        "service": service,
                        "entity_id": str(action.get("entity_id", "")),
                    }
        clean[eid] = item
    return clean, errors


VALIDATORS = {
    "macros": _validate_macros,
    "schedules": _validate_schedules,
    "alerts": _validate_alerts,
}


class ConfigEditor:
    """Чтение, проверка и запись файлов конфигурации."""

    def __init__(self, files: dict[str, str]) -> None:
        # kind -> путь к файлу (пути фиксированы в конфиге, из запроса не берутся)
        self.files = dict(files)
        for kind in KINDS:
            self.files.setdefault(kind, f"{kind}.json")

    # ─────────────────────────── чтение ───────────────────────────

    def path(self, kind: str) -> Path:
        if kind not in self.files:
            raise ConfigError(f"Неизвестный раздел «{kind}»")
        return Path(self.files[kind])

    def backup_path(self, kind: str) -> Path:
        return self.path(kind).with_suffix(self.path(kind).suffix + ".bak")

    def read(self, kind: str) -> dict[str, Any]:
        """Текущее содержимое (пустое, если файла нет)."""
        data = _read_json(self.path(kind))
        return data if isinstance(data, dict) else {}

    def read_raw(self, kind: str) -> str:
        path = self.path(kind)
        if not path.exists():
            return ""
        try:
            return path.read_text(encoding="utf-8")
        except OSError as e:
            raise ConfigError(f"Не удалось прочитать файл: {e}") from e

    # ─────────────────────────── проверка ───────────────────────────

    def validate(self, kind: str, data: Any) -> tuple[dict[str, Any], list[str]]:
        """Проверить данные по схеме раздела."""
        validator = VALIDATORS.get(kind)
        if validator is None:
            raise ConfigError(f"Неизвестный раздел «{kind}»")
        clean, errors = validator(data)
        return clean, errors

    def preview(self, kind: str, data: Any) -> dict[str, Any]:
        """Что изменится: список отличий от текущего содержимого."""
        clean, errors = self.validate(kind, data)
        try:
            current, _current_errors = self.validate(kind, self.read(kind))
        except ConfigError:
            current = {}
        changes: list[str] = []
        if kind == "alerts":
            old_ids = set(current)
            new_ids = set(clean)
            for eid in sorted(new_ids - old_ids):
                changes.append(f"+ порог для {eid}")
            for eid in sorted(old_ids - new_ids):
                changes.append(f"− порог для {eid}")
            for eid in sorted(old_ids & new_ids):
                if current[eid] != clean[eid]:
                    changes.append(f"~ изменён порог {eid}")
        else:
            key = "macros" if kind == "macros" else "schedules"
            old_items = {
                str(i.get("name", "")): i for i in (current.get(key) or []) if isinstance(i, dict)
            }
            new_items = {
                str(i.get("name", "")): i for i in (clean.get(key) or []) if isinstance(i, dict)
            }
            old_names = set(old_items)
            new_names = set(new_items)
            for name in sorted(new_names - old_names):
                changes.append(f"+ {name}")
            for name in sorted(old_names - new_names):
                changes.append(f"− {name}")
            for name in sorted(old_names & new_names):
                if old_items[name] != new_items[name]:
                    changes.append(f"~ {name}")
        return {"valid": not errors, "errors": errors, "changes": changes, "data": clean}

    # ─────────────────────────── запись ───────────────────────────

    def save(self, kind: str, data: Any) -> dict[str, Any]:
        """Проверить, сделать бэкап и записать атомарно."""
        clean, errors = self.validate(kind, data)
        if errors:
            # валидный файл не заменяем — это и есть откат
            raise ConfigError("; ".join(errors))
        path = self.path(kind)
        content = json.dumps(clean, ensure_ascii=False, indent=2) + "\n"
        if len(content.encode("utf-8")) > MAX_BYTES:
            raise ConfigError("Файл слишком большой")
        backup = self.backup_path(kind)
        if path.exists():
            try:
                shutil.copy2(path, backup)
            except OSError as e:
                log.warning("Не удалось сделать резервную копию %s: %s", backup, e)
        _atomic_write(path, content)
        log.info("Конфиг %s обновлён (%d байт)", path, len(content))
        return {"ok": True, "bytes": len(content), "backup": str(backup) if backup.exists() else None}

    def rollback(self, kind: str) -> dict[str, Any]:
        """Вернуть резервную копию."""
        path = self.path(kind)
        backup = self.backup_path(kind)
        if not backup.exists():
            raise ConfigError("Резервной копии нет")
        content = backup.read_text(encoding="utf-8")
        _atomic_write(path, content)
        log.info("Конфиг %s откатан из резервной копии", path)
        return {"ok": True}

    def has_backup(self, kind: str) -> bool:
        return self.backup_path(kind).exists()
