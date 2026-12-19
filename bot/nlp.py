"""Естественный язык: разбор простых команд вида «включи свет в гостиной».

Поддерживаются намерения:
  вкл/выкл для света, розеток, вентиляторов, штор;
  яркость («свет 50%»);
  температура («кондиционер 22»);
  открыть/закрыть шторы;
  запереть/открыть замок;
  вопрос про дом («что с домом»).
"""

from __future__ import annotations

import re
from typing import Any

from .aliases import match_alias, stem

DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "light": ("свет", "света", "лампа", "лампу", "лампочка", "люстра", "светильник", "торшер"),
    "switch": ("розетка", "розетку", "розетки", "выключатель", "пробка", "чайник", "кофемашина"),
    "fan": ("вентилятор", "вентилятора", "обдув"),
    "cover": ("штора", "шторы", "штору", "жалюзи", "ставни", "шторка"),
    "lock": ("замок", "замка", "дверь", "двери", "калитка"),
    "climate": ("кондиционер", "климат", "термостат", "температура", "температуру", "обогрев", "охлаждение"),
    "media_player": ("телевизор", "тв", "колонка", "музыка", "плеер", "кино"),
    "scene": ("сцена", "сцену", "режим"),
    "camera": ("камера", "камеру", "камеры"),
    "vacuum": ("пылесос", "пылесоса", "робот"),
}

ON_WORDS = ("включи", "включить", "включите", "взведи", "зажги", "гори", "вкл")
OFF_WORDS = ("выключи", "выключить", "выключите", "погаси", "гаси", "выкл", "потом выключи")
OPEN_WORDS = ("открой", "открыть", "откройте", "подними", "поднять")
CLOSE_WORDS = ("закрой", "закрыть", "закройте", "опусти", "опустить")
LOCK_WORDS = ("запри", "запереть", "закрой на ключ")
UNLOCK_WORDS = ("отопри", "отпереть", "открой замок")

NUM_RE = re.compile(r"(\d{1,3})")
PERCENT_RE = re.compile(r"(\d{1,3})\s*%")


def _clean(text: str) -> str:
    return re.sub(r"[^\w\sа-яёА-ЯЁ-]", " ", text.lower()).strip()


def detect_domain(text: str) -> str | None:
    """Определить домен по ключевым словам."""
    best: tuple[int, str] | None = None
    for domain, words in DOMAIN_KEYWORDS.items():
        for w in words:
            if w in text:
                score = len(w)
                if best is None or score > best[0]:
                    best = (score, domain)
    return best[1] if best else None


def parse(text: str) -> dict[str, Any] | None:
    """Разобрать команду. None — не поняли."""
    original = (text or "").strip()
    raw = _clean(original)
    if not raw:
        return None

    if any(w in raw for w in ("что с домом", "статус дома", "как дом", "что дома")):
        return {"intent": "status", "domain": None, "value": None, "query": None}

    domain = detect_domain(raw)

    # «свет 40%» — процент и домен без глагола
    m_pct = PERCENT_RE.search(original)
    if m_pct and domain:
        return {"intent": "brightness", "domain": domain, "value": int(m_pct.group(1)), "query": None}

    # яркость: «яркость 50», «свет на 50 процентов»
    if "яркост" in raw or "ярче" in raw or "темнее" in raw or "тусклее" in raw:
        m = NUM_RE.search(raw)
        value = int(m.group(1)) if m else 50
        return {"intent": "brightness", "domain": domain or "light", "value": max(1, min(100, value)), "query": None}

    # температура: «температура 22», «кондиционер 22 градуса»
    if "температур" in raw or "градус" in raw or "поставь" in raw and "22" in raw:
        m = NUM_RE.search(raw)
        if m:
            return {
                "intent": "temperature",
                "domain": domain or "climate",
                "value": float(m.group(1)),
                "query": None,
            }

    if any(w in raw for w in OFF_WORDS):
        return {"intent": "off", "domain": domain, "value": None, "query": _query_part(raw, OFF_WORDS)}
    if any(w in raw for w in ON_WORDS):
        return {"intent": "on", "domain": domain, "value": None, "query": _query_part(raw, ON_WORDS)}
    if any(w in raw for w in CLOSE_WORDS):
        return {"intent": "close", "domain": domain or "cover", "value": None, "query": _query_part(raw, CLOSE_WORDS)}
    if any(w in raw for w in OPEN_WORDS):
        return {"intent": "open", "domain": domain or "cover", "value": None, "query": _query_part(raw, OPEN_WORDS)}
    if any(w in raw for w in LOCK_WORDS):
        return {"intent": "lock", "domain": domain or "lock", "value": None, "query": None}
    if any(w in raw for w in UNLOCK_WORDS):
        return {"intent": "unlock", "domain": domain or "lock", "value": None, "query": None}

    # «свет 50%» — домен и процент без глагола
    return None


def _query_part(text: str, command_words: tuple[str, ...]) -> str | None:
    """Остаток фразы после команды — возможное имя устройства."""
    rest = text
    for w in command_words:
        rest = rest.replace(w, " ")
    rest = re.sub(r"\b(в|на|у|с|и)\b", " ", rest)
    for words in DOMAIN_KEYWORDS.values():
        for w in words:
            rest = rest.replace(w, " ")
    rest = re.sub(r"\s+", " ", rest).strip()
    return rest or None


def resolve(
    states: list[dict],
    parsed: dict[str, Any],
    aliases: dict[str, list[str]] | None = None,
) -> list[dict]:
    """Найти сущности под команду (точный псевдоним имеет высший приоритет)."""
    domain = parsed.get("domain")
    query = (parsed.get("query") or "").strip()
    q_lower = query.lower()

    # точный псевдоним — высший приоритет, даже если домен угадан неверно
    if aliases and q_lower:
        by_id = {str(s.get("entity_id")): s for s in states}
        a_exact, a_partial = match_alias(aliases, q_lower)
        if a_exact:
            picked = [by_id[e] for e in a_exact if e in by_id]
            if picked:
                return picked
        # псевдоним по корню слова: «включи кухню» → «кухня»
        if a_partial:
            picked = [by_id[e] for e in a_partial if e in by_id]
            if domain:
                picked = [s for s in picked if str(s.get("entity_id")).startswith(domain + ".")]
            if picked:
                return picked

    candidates = [
        s for s in states
        if domain and str(s.get("entity_id", "")).startswith(domain + ".")
    ]
    if not query:
        return candidates
    words = [w for w in re.split(r"\s+", query.lower()) if len(w) > 2]
    if not words:
        return candidates
    scored: list[tuple[int, dict]] = []
    for s in candidates:
        attrs = s.get("attributes") or {}
        name = str(attrs.get("friendly_name") or s.get("entity_id", "")).lower()
        eid = str(s.get("entity_id", "")).lower()
        alias_list = [a.lower() for a in (aliases or {}).get(str(s.get("entity_id")), [])]
        score = sum(1 for w in words if w in name)
        if score == 0:
            score = sum(1 for w in words if w in eid) // 2
        for a in alias_list:
            if any(w in a for w in words):
                score += 5
            elif any(stem(w) and stem(w) in stem(a) for w in words):
                score += 3
        if score:
            scored.append((score, s))
    if not scored:
        return []
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored]


def intent_label(parsed: dict[str, Any]) -> str:
    """Человекочитаемое описание намерения."""
    intent = parsed.get("intent")
    domain = parsed.get("domain") or ""
    names = {
        "light": "свет", "switch": "розетки", "fan": "вентилятор", "cover": "шторы",
        "lock": "замок", "climate": "климат", "media_player": "медиа", "scene": "сцена",
        "camera": "камера", "vacuum": "пылесос",
    }
    obj = names.get(domain, domain or "устройство")
    return {
        "on": f"включить {obj}",
        "off": f"выключить {obj}",
        "open": f"открыть {obj}",
        "close": f"закрыть {obj}",
        "lock": f"запереть {obj}",
        "unlock": f"отпереть {obj}",
        "brightness": f"яркость ({obj})",
        "temperature": f"температура ({obj})",
        "status": "статус дома",
    }.get(str(intent), str(intent))
