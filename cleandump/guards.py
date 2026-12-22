"""KEEP guards. Each answers "why must this path stay?" or None.

They run when a candidate is found and again immediately before it is
deleted. A guard in code (home floor, links) cannot be switched off by a rule
file; the data lists (protect, whitelist) only ever add protection.
"""

from __future__ import annotations

import os
import stat

from . import pathmatch
from .rules import Protect
from .templates import try_expand


class Guards:
    def __init__(self, plat, protect: Protect, protect_rules: Protect, whitelist: list[str],
                 self_paths: list[str] | None = None):
        self.plat = plat
        self.ci = plat.case_insensitive
        self.home = plat.home
        self.khome = plat.key(plat.home)
        self.real_home = plat.real_home

        def paths(templates):
            out = []
            for t in templates:
                p = try_expand(t, plat.env, plat.home)
                if p:
                    out.append(plat.key(p))
            return out

        self.trees = paths(protect.trees) + [plat.key(p) for p in (self_paths or [])]
        self.exact = paths(protect.exact)
        self.segments = [[s.casefold() for s in pathmatch.split(x)] for x in protect.segments]
        self.keywords = [k.casefold() for k in protect.keywords]
        self.rule_segments = [[s.casefold() for s in pathmatch.split(x)] for x in protect_rules.segments]
        self.rule_keywords = [k.casefold() for k in protect_rules.keywords]
        self.rule_trees = paths(protect_rules.trees)
        self.whitelist = []
        for w in whitelist:
            p = try_expand(w, plat.env, plat.home)
            if p:
                self.whitelist.append(p)

    # -- lexical -----------------------------------------------------------------
    def lexical(self, path: str, *, rules_scope: bool = True, allow_exact: bool = False) -> str | None:
        if not path or not os.path.isabs(path):
            return "invalid path"
        if any(ord(c) < 32 for c in path):
            return "control characters in name"
        if os.path.normpath(path) != path:
            return "unnormalized path"
        if self.plat.family == "windows":
            for comp in pathmatch.split(path)[1:]:
                if comp.endswith((".", " ")) or ":" in comp:
                    return "ambiguous Windows spelling"
        k = self.plat.key(path)
        if k == self.khome:
            return "home folder"
        if not k.startswith(self.khome + os.sep):
            return "outside home"
        for t in self.trees + (self.rule_trees if rules_scope else []):
            if k == t or k.startswith(t + os.sep):
                return "protected"
        if not allow_exact and k in self.exact:
            return "protected folder"
        comps = [c.casefold() for c in pathmatch.split(path[len(self.home):])]
        segs = self.segments + (self.rule_segments if rules_scope else [])
        for seg in segs:
            n = len(seg)
            if n and any(comps[i:i + n] == seg for i in range(len(comps) - n + 1)):
                return f"protected ({'/'.join(seg)})"
        low = path.casefold()
        for kw in self.keywords + (self.rule_keywords if rules_scope else []):
            if kw in low:
                return f"protected ({kw})"
        for w in self.whitelist:
            if pathmatch.covers(w, path, self.ci):
                return "whitelisted"
        return None

    # -- links -------------------------------------------------------------------
    def link_reason(self, path: str, st: os.stat_result | None = None) -> str | None:
        try:
            st = st or os.lstat(path)
        except FileNotFoundError:
            return "gone"
        except OSError:
            return "cannot read"
        if self.plat.is_link(st):
            return "is a link"
        parent = os.path.dirname(path)
        rel = os.path.relpath(parent, self.home)
        expected = self.real_home if rel == "." else os.path.join(self.real_home, rel)
        try:
            real_parent = os.path.realpath(parent)
        except OSError:
            return "cannot resolve parent"
        if self.plat.key(real_parent) != self.plat.key(expected):
            return "a folder above is a link"
        return None

    def check(self, path: str, *, rules_scope: bool = True, allow_exact: bool = False,
              st: os.stat_result | None = None) -> str | None:
        return (self.lexical(path, rules_scope=rules_scope, allow_exact=allow_exact)
                or self.link_reason(path, st))


def has_socket(path: str, depth: int = 2) -> bool:
    """A UNIX socket within `depth` levels means a live daemon owns the folder."""
    stack = [(path, 0)]
    while stack:
        d, lvl = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        s = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISSOCK(s.st_mode):
                        return True
                    if stat.S_ISDIR(s.st_mode) and lvl + 1 < depth:
                        stack.append((e.path, lvl + 1))
        except OSError:
            continue
    return False
