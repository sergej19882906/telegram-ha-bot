"""Безопасная разбивка длинных сообщений под лимит Telegram (4096 символов).

HTML-теги не разрываются: каждый фрагмент самодостаточен — открытые теги
в нём закрываются, а в следующем фрагменте открываются заново.
"""

from __future__ import annotations

import re

MAX_LENGTH = 4096

_TAG_RE = re.compile(r"^</?[a-zA-Z0-9]+[^>]*>$")
_VOID_TAGS = {"br", "hr", "img", "meta", "link", "input"}


def _tag_name(tag: str) -> str:
    match = re.match(r"</?([a-zA-Z0-9]+)", tag)
    return match.group(1).lower() if match else ""


def _open_tags(fragment: str) -> list[str]:
    """Незакрытые теги фрагмента в порядке открытия."""
    stack: list[str] = []
    for match in re.finditer(r"</?[a-zA-Z0-9]+[^>]*>", fragment):
        tag = match.group(0)
        name = _tag_name(tag)
        if not name or name in _VOID_TAGS:
            continue
        if tag.startswith("</"):
            if name in stack:
                while stack and stack.pop() != name:
                    continue
        elif not tag.endswith("/>"):
            stack.append(name)
    return stack


def _close_tags(stack: list[str]) -> str:
    """Закрыть перечисленные теги."""
    return "".join(f"</{tag}>" for tag in reversed(stack))


def _reopen(stack: list[str]) -> str:
    """Открыть теги заново в начале следующего фрагмента."""
    return "".join(f"<{tag}>" for tag in stack)


def split_html(text: str, limit: int = MAX_LENGTH) -> list[str]:
    """Разбить HTML-текст на части не длиннее limit символов.

    Каждый фрагмент — корректный HTML: теги внутри закрыты, открытые
    в предыдущем фрагменте переоткрыты в следующем.
    """
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    tokens = re.split(r"(<[^>]+>)", text)
    fragments: list[str] = []
    current = ""
    stack: list[str] = []

    for token in tokens:
        if not token:
            continue
        while len(token) > 0:
            room = limit - len(current) - len(_close_tags(stack)) - 8
            if room <= 16:
                opened = list(stack)
                current += _close_tags(opened)
                fragments.append(current)
                stack = opened
                current = _reopen(opened)
                room = limit - len(current) - len(_close_tags(stack)) - 8
                if room <= 16:
                    # фрагмент не помещается даже с пустым содержимым
                    fragments.append(current)
                    current = ""
                    stack = []
                    room = limit - 32
            if len(token) <= room:
                current += token
                if _TAG_RE.match(token):
                    name = _tag_name(token)
                    if name and name not in _VOID_TAGS:
                        if token.startswith("</"):
                            if name in stack:
                                while stack and stack.pop() != name:
                                    continue
                        elif not token.endswith("/>"):
                            stack.append(name)
                token = ""
                continue
            # токен не помещается — режем его
            current += token[:room]
            token = token[room:]
            opened = list(stack)
            current += _close_tags(opened)
            fragments.append(current)
            stack = opened
            current = _reopen(opened)

    if current.strip():
        fragments.append(current + _close_tags(stack))
    return [f for f in fragments if f.strip()]


def split_message(text: str, limit: int = MAX_LENGTH) -> list[str]:
    """Псевдоним для совместимости с привычным именем."""
    return split_html(text, limit)


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    """Обрезать текст до limit символов с многоточием."""
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))].rstrip() + suffix
