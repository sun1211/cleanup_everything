"""Selectors decide which entries under a rule root become candidates.

Register a new one with @selector("name"); rule files can use it at once and
rules naming an unknown selector are disabled without affecting others.
Signature: fn(rule, root, ctx) -> iterator of absolute paths.
"""

from __future__ import annotations

import glob
import json
import os
import stat

from . import pathmatch

SELECTORS: dict = {}
FILES_CAP = 200_000


def selector(name: str):
    def deco(fn):
        SELECTORS[name] = fn
        return fn
    return deco


def _type_ok(st: os.stat_result, want: str) -> bool:
    if want == "dir":
        return stat.S_ISDIR(st.st_mode)
    if want == "file":
        return stat.S_ISREG(st.st_mode)
    return True


@selector("self")
def sel_self(rule, root, ctx):
    yield root


@selector("children")
def sel_children(rule, root, ctx):
    ci = ctx.plat.case_insensitive
    try:
        with os.scandir(root) as it:
            entries = sorted(it, key=lambda e: e.name)
    except OSError as e:
        ctx.issue(f"cannot list {root}: {e.strerror}")
        return
    for e in entries:
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if not _type_ok(st, rule.type):
            continue
        if rule.include and not pathmatch.match_any(rule.include, e.name, ci):
            continue
        yield e.path


@selector("glob")
def sel_glob(rule, root, ctx):
    seen = set()
    base = glob.escape(root)
    for pat in rule.patterns:
        try:
            matches = glob.glob(os.path.join(base, pat), recursive=True, include_hidden=True)
        except TypeError:  # Python < 3.11
            matches = glob.glob(os.path.join(base, pat), recursive=True)
        for p in sorted(matches):
            p = os.path.normpath(p)
            if p in seen or p == root:
                continue
            if rule.max_depth and len(pathmatch.split(os.path.relpath(p, root))) > rule.max_depth:
                continue
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if not _type_ok(st, rule.type):
                continue
            seen.add(p)
            yield p


@selector("files")
def sel_files(rule, root, ctx):
    """Every regular file below root; never through links or into other disks."""
    ci = ctx.plat.case_insensitive
    try:
        root_dev = os.lstat(root).st_dev
    except OSError:
        return
    count = 0
    stack = [(root, 0)]
    while stack:
        d, depth = stack.pop()
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            continue
        for e in sorted(entries, key=lambda e: e.name):
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if ctx.plat.is_link(st):
                continue
            if stat.S_ISDIR(st.st_mode):
                if st.st_dev == root_dev and (rule.max_depth is None or depth + 1 < rule.max_depth):
                    stack.append((e.path, depth + 1))
            elif stat.S_ISREG(st.st_mode):
                if rule.include and not pathmatch.match_any(rule.include, e.name, ci):
                    continue
                yield e.path
                count += 1
                if count >= FILES_CAP:
                    ctx.issue(f"{rule.id}: stopped at {FILES_CAP} files under {root}")
                    return


@selector("vscode-obsolete")
def sel_vscode_obsolete(rule, root, ctx):
    """Extension folders an editor marked `true` in its .obsolete file."""
    f = os.path.join(root, ".obsolete")
    try:
        if os.path.getsize(f) > 1_000_000:
            return
        with open(f, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    for name, flag in sorted(data.items()):
        if flag is not True or not isinstance(name, str):
            continue
        if not name or name in (".", "..") or "/" in name or "\\" in name:
            continue
        p = os.path.join(root, name)
        if os.path.isdir(p) and not os.path.islink(p):
            yield p
