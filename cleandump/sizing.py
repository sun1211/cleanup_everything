"""Measure what deleting a path frees: allocated blocks, no links, one disk."""

from __future__ import annotations

import os
import stat
import time


def allocated(st: os.stat_result) -> int:
    blocks = getattr(st, "st_blocks", None)
    return blocks * 512 if blocks is not None else st.st_size


def measure(path: str, timeout: float, plat) -> tuple[int | None, bool, float | None]:
    """(bytes, partial, newest file mtime). partial=True when the walk timed out."""
    deadline = time.monotonic() + timeout
    try:
        st = os.lstat(path)
    except OSError:
        return None, False, None
    if not stat.S_ISDIR(st.st_mode) or plat.is_link(st):
        return allocated(st), False, st.st_mtime
    total, newest, partial = 0, None, False
    seen: set[tuple[int, int]] = set()
    dev = st.st_dev
    stack = [path]
    while stack:
        if time.monotonic() > deadline:
            partial = True
            break
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            continue
        for e in entries:
            try:
                s = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISDIR(s.st_mode) and not plat.is_link(s):
                if s.st_dev == dev:
                    stack.append(e.path)
                continue
            if s.st_nlink > 1 and stat.S_ISREG(s.st_mode):
                k = (s.st_dev, s.st_ino)
                if k in seen:
                    continue
                seen.add(k)
            total += allocated(s)
            if stat.S_ISREG(s.st_mode) and (newest is None or s.st_mtime > newest):
                newest = s.st_mtime
    return total, partial, newest
