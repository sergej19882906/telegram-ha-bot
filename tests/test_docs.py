"""Аудит документации: README, .env.example и структура против кода.

Проверяет, что счётчики, перечни разделов, переменные окружения, файлы проекта,
команды, вкладки панели и API не разошлись с кодом.

Запуск: python -X utf8 tests/test_docs.py
"""

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


readme = (ROOT / "README.md").read_text(encoding="utf-8")
env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
structure = (ROOT / "PROJECT_STRUCTURE.md").read_text(encoding="utf-8")
notes = (ROOT / "UPDATE_NOTES.md").read_text(encoding="utf-8")

from bot.sections import SECTION_ORDER, SECTION_TITLES  # noqa: E402

# ── счётчик разделов ──
m = re.search(r"\*\*(\d+) разделов\*\*", readme)
check(m is not None, "в README нет счётчика разделов")
if m:
    check(int(m.group(1)) == len(SECTION_ORDER),
          f"README обещает {m.group(1)} разделов, в коде {len(SECTION_ORDER)}")
for _key, (_ic, title) in SECTION_TITLES.items():
    check(title.lower() in readme.lower(), f"раздел «{title}» не упомянут в README")

# ── переменные окружения ──
cfg_vars = set(re.findall(r'os\.getenv\("([A-Z_]+)"\)', (ROOT / "bot" / "config.py").read_text(encoding="utf-8")))
for name in ("alerts.py", "watcher.py", "handlers.py", "main.py"):
    src = (ROOT / "bot" / name).read_text(encoding="utf-8")
    cfg_vars |= set(re.findall(r'os\.getenv\("([A-Z_]+)"\)', src))
env_vars = set(re.findall(r"^([A-Z_]+)=", env_example, re.M))
check(not (cfg_vars - env_vars), f"читаются, но не описаны: {sorted(cfg_vars - env_vars)}")
check(not (env_vars - cfg_vars), f"описаны, но не читаются: {sorted(env_vars - cfg_vars)}")

# ── структура проекта ──
for path in sorted((ROOT / "bot").glob("*.py")):
    check(path.stem in structure, f"модуль bot/{path.name} не упомянут в PROJECT_STRUCTURE.md")
for extra in ("docs/ha-panel-card.md", "bot/webui", "requirements.lock",
              "requirements-dev.txt", "pyproject.toml", "alerts.json.example",
              "macros.json.example", "schedules.json.example"):
    check(extra in structure or extra in readme, f"{extra} не упомянут в документации")

# ── тесты: перечислены и прогоняются в CI ──
wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
for path in sorted((ROOT / "tests").glob("test_*.py")):
    check(path.name in structure, f"тест {path.name} не упомянут в PROJECT_STRUCTURE.md")
    check(path.name in wf, f"тест {path.name} не прогоняется в CI")

# ── команды бота ──
handlers = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")
for cmd in sorted(set(re.findall(r'Command\("([a-z]+)"', handlers))):
    check(f"/{cmd}" in readme or f"/{cmd}" in notes, f"команда /{cmd} не описана")

# ── вкладки панели ──
ui = (ROOT / "bot" / "webui" / "index.html").read_text(encoding="utf-8")
tabs = re.search(r"const TABS = \[(.*?)\]", ui, re.S)
tab_list = re.findall(r'"([a-z]+)"', tabs.group(1)) if tabs else []
check(len(tab_list) >= 9, f"вкладок панели: {len(tab_list)}")
for tab in tab_list:
    label = re.search(rf'"tab\.{tab}":"([^"]+)"', ui)
    if label:
        check(label.group(1).lower() in readme.lower()
              or label.group(1).lower() in notes.lower(),
              f"вкладка «{label.group(1)}» не описана")

# ── API панели ──
panel = (ROOT / "bot" / "panel.py").read_text(encoding="utf-8")


def normalize_route(text: str) -> str:
    """Привести плейсхолдер к единому виду: /api/entity/<id> → /api/entity/{}."""
    return re.sub(r"[<{]\w+[>}]", "{}", text)


doc_routes = {
    normalize_route(r)
    for r in re.findall(r"/api/[^\s`|,\]\)]+", readme + "\n" + notes)
}
for route in sorted(set(re.findall(r'add_(?:get|post|put|delete)\("(/api/[^"]+)"', panel))):
    check(normalize_route(route) in doc_routes,
          f"маршрут {route} не упомянут в документации")

# ── версия ──
import bot  # noqa: E402

ver = bot.__version__
check(ver in notes, f"версия {ver} не упомянута в UPDATE_NOTES.md")

# ── платформенные инструкции не устарели ──
for name in ("README_LINUX.md", "README_WINDOWS.md", "README_DOCKER.md"):
    text = (ROOT / name).read_text(encoding="utf-8")
    check("requirements" in text, f"{name} не упоминает зависимости")
    check("PANEL" in text or "панел" in text.lower(), f"{name} не упоминает панель")

print(f"OK: {_checks} проверок пройдено")
