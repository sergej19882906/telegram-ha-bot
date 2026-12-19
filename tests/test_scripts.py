"""Проверка скриптов эксплуатации: синтаксис и ключевые сценарии.

Запуск: python -X utf8 tests/test_scripts.py
"""

import os
import re
import shutil
import subprocess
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


# ── скрипты существуют и не пустые ──
for name in ("install.sh", "uninstall.sh", "start.sh", "stop.sh", "status.sh", "deploy.sh"):
    path = ROOT / "scripts" / name
    check(path.exists(), f"есть scripts/{name}")
    check(path.stat().st_size > 100, f"scripts/{name} не пустой")
for name in ("install.bat", "uninstall.bat", "start.bat", "stop.bat", "status.bat"):
    path = ROOT / "scripts" / name
    check(path.exists(), f"есть scripts/{name}")

# ── синтаксис shell ──
def _working_shell():
    for candidate in ("bash", "sh"):
        path = shutil.which(candidate)
        if not path:
            continue
        probe = subprocess.run([path, "-c", "echo ok"], capture_output=True, text=True)
        if probe.returncode == 0 and "ok" in probe.stdout:
            return path
    return None


sh = _working_shell()
if sh:
    for name in ("install.sh", "uninstall.sh", "start.sh", "stop.sh", "status.sh", "deploy.sh"):
        proc = subprocess.run(
            [sh, "-n", str(ROOT / "scripts" / name)], capture_output=True, text=True
        )
        check(proc.returncode == 0, f"синтаксис scripts/{name}: {proc.stderr.strip()[:200]}")
else:
    print("рабочий POSIX-shell недоступен — проверка синтаксиса shell пропущена")

# ── deploy.sh содержит логику отката и проверки ──
deploy = (ROOT / "scripts" / "deploy.sh").read_text(encoding="utf-8")
check("git pull" in deploy, "deploy делает git pull")
check("healthcheck.py" in deploy, "deploy проверяет живость")
check("checkout" in deploy and "PREV_SHA" in deploy, "deploy умеет откатываться")
check("pip install" in deploy, "deploy обновляет зависимости")
check("systemctl restart" in deploy or "nohup" in deploy, "deploy перезапускает бота")

# ── healthcheck корректен ──
health = (ROOT / "healthcheck.py").read_text(encoding="utf-8")
check("state.json" in health, "healthcheck читает state.json")
check("heartbeat" in health, "healthcheck смотрит heartbeat")
proc = subprocess.run(
    [sys.executable, str(ROOT / "healthcheck.py")], capture_output=True, text=True
)
check(proc.returncode == 1, f"healthcheck без файла состояния возвращает 1: {proc.returncode}")

# ── systemd-юнит и переменные окружения ──
unit = (ROOT / "scripts" / "ha-bot.service").read_text(encoding="utf-8")
check("ExecStart" in unit and "-m bot" in unit, "юнит запускает python -m bot")
check("EnvironmentFile" in unit, "юнит читает .env")

env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
for var in ("TELEGRAM_BOT_TOKEN", "HA_TOKEN", "ALLOWED_USER_IDS", "STATE_FILE"):
    check(re.search(rf"^{var}=", env_example, re.M), f"в .env.example есть {var}")

# ── версии согласованы ──
pkg = re.search(r'__version__ = "([\d.]+)"', (ROOT / "bot" / "__init__.py").read_text(encoding="utf-8")).group(1)
toml = re.search(r'^version = "([\d.]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
check(pkg == toml, f"версии согласованы: {pkg} vs {toml}")

print(f"OK: {_checks} проверок пройдено")
