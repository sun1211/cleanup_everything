"""Component-wise glob matching.

A `*` never spans a path separator; `**` matches zero or more whole
components. Used for whitelist entries, rule include/exclude lists and
project markers, so one matcher decides every "does this name match" question.
"""

from __future__ import annotations

import fnmatch
import re

_SEP = re.compile(r"[\\/]+")


def split(path: str) -> list[str]:
    return [p for p in _SEP.split(path) if p and p != "."]


def _eq(pat: str, name: str, ci: bool) -> bool:
    if ci:
        return fnmatch.fnmatchcase(name.casefold(), pat.casefold())
    return fnmatch.fnmatchcase(name, pat)


def _match(pp: list[str], sp: list[str], ci: bool) -> bool:
    if not pp:
        return not sp
    if pp[0] == "**":
        return any(_match(pp[1:], sp[i:], ci) for i in range(len(sp) + 1))
    if not sp:
        return False
    return _eq(pp[0], sp[0], ci) and _match(pp[1:], sp[1:], ci)


def _above(pp: list[str], sp: list[str], ci: bool) -> bool:
    """True when sp is a proper ancestor of something pp can match."""
    if not sp:
        return bool(pp)
    if not pp:
        return False
    if pp[0] == "**":
        return True
    return _eq(pp[0], sp[0], ci) and _above(pp[1:], sp[1:], ci)


def _is_abs(p: str) -> bool:
    return p.startswith(("/", "\\")) or bool(re.match(r"^[A-Za-z]:[\\/]", p))


def match(pattern: str, path: str, ci: bool = False) -> bool:
    """pattern matches path exactly."""
    return _match(split(pattern), split(path), ci)


def match_any(patterns, path: str, ci: bool = False) -> bool:
    return any(match(p, path, ci) for p in patterns)


def covers(pattern: str, path: str, ci: bool = False) -> bool:
    """path is a match, below a match, or above a match of pattern.

    Deleting an ancestor of a protected path deletes the protected path too,
    so a whitelist entry protects the folders above it as well.
    """
    if _is_abs(path) and not _is_abs(pattern):
        return False  # "*" or "com.example.*" is not a path and never matches one
    pp, sp = split(pattern), split(path)
    if not pp:
        return False
    for i in range(1, len(sp) + 1):
        if _match(pp, sp[:i], ci):
            return True
    return _above(pp, sp, ci)
