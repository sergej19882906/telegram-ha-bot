"""Тесты мелочей этапа 3: одиночный ALLOWED_USER_ID, отпечаток токена, pip в CI.

Запуск: python -X utf8 tests/test_misc.py
"""

import os
import pathlib
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from bot.config import Config, _parse_allowed_users
from bot.ha import token_fingerprint

_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"FAIL: {msg}")


ROOT = pathlib.Path(__file__).resolve().parent.parent

# ── отпечаток токена: не раскрывает сам токен ──
token = "1234567890:AAabcdefghijklmnopqrstuvwxyz"
fp = token_fingerprint(token)
check(fp != token, "отпечаток не равен токену")
check(token not in fp, "токен не попадает в отпечаток")
check(len(fp) == 9 and "…" in fp, f"формат отпечатка: {fp}")
check(fp == token_fingerprint(token), "отпечаток стабилен")
check(token_fingerprint(token) != token_fingerprint(token + "x"), "разные токены — разные отпечатки")
check(token_fingerprint("") == "----", "пустой токен")

# ── ALLOWED_USER_ID как одиночный fallback ──
saved = {k: os.environ.get(k) for k in ("ALLOWED_USER_IDS", "ALLOWED_USER_ID")}
try:
    os.environ["ALLOWED_USER_IDS"] = "111,222"
    os.environ["ALLOWED_USER_ID"] = "333"
    users = _parse_allowed_users()
    check(users == frozenset({111, 222, 333}), f"список + одиночный: {users}")

    os.environ["ALLOWED_USER_IDS"] = ""
    os.environ["ALLOWED_USER_ID"] = "333"
    check(_parse_allowed_users() == frozenset({333}), "только одиночный")

    os.environ["ALLOWED_USER_ID"] = "не-число"
    check(_parse_allowed_users() == frozenset(), "мусорный одиночный игнорируется")

    os.environ.pop("ALLOWED_USER_ID", None)
    os.environ["ALLOWED_USER_IDS"] = "111"
    check(_parse_allowed_users() == frozenset({111}), "без одиночного работает список")
finally:
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value

# ── конфиг целиком ──
os.environ["TELEGRAM_BOT_TOKEN"] = "t"
os.environ["ALLOWED_USER_ID"] = "444"
os.environ["ALLOWED_USER_IDS"] = ""
cfg = Config.load()
check(cfg.allowed_user_ids == frozenset({444}), f"Config подхватил одиночный ID: {cfg.allowed_user_ids}")
os.environ.pop("ALLOWED_USER_ID", None)

# ── pip обновляется во всех сборках ──
for wf in ("tests.yml", "build.yml"):
    text = (ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8")
    check("pip install --upgrade pip" in text, f"{wf} обновляет pip")
dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
check("pip install --upgrade pip" in dockerfile, "Dockerfile обновляет pip")

# ── токен не пишется в лог ──
ha_src = (ROOT / "bot" / "ha.py").read_text(encoding="utf-8")
check("token_fingerprint(self._token)" in ha_src, "401 логирует отпечаток")
check("log.info(self._token)" not in ha_src and "log.debug(self._token)" not in ha_src,
      "токен не пишется в лог напрямую")

print(f"OK: {_checks} проверок пройдено")
