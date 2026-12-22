"""Formatting helpers: sizes, ages, home-relative paths and terminal cell widths."""

from __future__ import annotations

import os
import time
import unicodedata


def human(n: int | None, partial: bool = False) -> str:
    if n is None:
        return "?"
    plus = "+" if partial else ""
    if n >= 1024**3:
        return f"{n / 1024**3:.2f} GB{plus}"
    if n >= 1024**2:
        return f"{n / 1024**2:.1f} MB{plus}"
    if n >= 1024:
        return f"{n // 1024} KB{plus}"
    return f"{n} B{plus}"


def age(newest: float | None, now: float | None = None) -> str:
    if newest is None:
        return ""
    days = ((now or time.time()) - newest) / 86400
    if days < 1:
        return "today"
    if days < 14:
        return f"{int(days)}d"
    if days < 60:
        return f"{int(days // 7)}w"
    if days < 730:
        return f"{int(days // 30)}mo"
    return f"{int(days // 365)}y"


def tilde(path: str, home: str) -> str:
    if path == home:
        return "~"
    if path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def char_width(ch: str) -> int:
    if unicodedata.combining(ch) or unicodedata.category(ch) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def width(s: str) -> int:
    if s.isascii():
        return len(s)
    return sum(char_width(c) for c in s)


def truncate(s: str, w: int) -> str:
    """Cut s to at most w cells, keeping the start."""
    if width(s) <= w:
        return s
    if w <= 1:
        return "…"[:w]
    out, used = [], 0
    for c in s:
        cw = char_width(c)
        if used + cw > w - 1:
            break
        out.append(c)
        used += cw
    return "".join(out) + "…"


def truncate_middle(s: str, w: int) -> str:
    """Cut s to at most w cells, keeping both ends (paths keep their tail)."""
    if width(s) <= w:
        return s
    if w <= 3:
        return truncate(s, w)
    keep = w - 1
    head_w = keep // 3
    tail_w = keep - head_w
    head, used = [], 0
    for c in s:
        cw = char_width(c)
        if used + cw > head_w:
            break
        head.append(c)
        used += cw
    tail, used = [], 0
    for c in reversed(s):
        cw = char_width(c)
        if used + cw > tail_w:
            break
        tail.append(c)
        used += cw
    return "".join(head) + "…" + "".join(reversed(tail))


def pad(s: str, w: int) -> str:
    s = truncate(s, w)
    return s + " " * max(0, w - width(s))
