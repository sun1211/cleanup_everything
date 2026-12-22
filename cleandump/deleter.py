"""The only place that removes anything.

Before each removal every KEEP guard runs again, plus checks that the path is
still the same folder (device + inode) the scan measured, that its owners are
still not running, and that it is still owned by the user and on the same disk.
Removal never follows links and never crosses into another mounted disk.
"""

from __future__ import annotations

import os
import stat
import time
from dataclasses import dataclass

from . import owners as owners_mod
from .model import Item
from .platforms import run


@dataclass
class Outcome:
    item: Item
    status: str  # removed | would-remove | skipped | failed
    freed: int = 0
    message: str = ""


class Deleter:
    def __init__(self, plat, guards, log_path: str | None, dry_run: bool = False):
        self.plat = plat
        self.guards = guards
        self.log_path = log_path
        self.dry_run = dry_run

    def run(self, items: list[Item], progress=None) -> list[Outcome]:
        running = self.plat.snapshot()  # fresh: things change between scan and delete
        out = []
        for n, it in enumerate(items, 1):
            if progress:
                progress(n, len(items), it)
            try:
                o = self._one(it, running)
            except Exception as e:
                o = Outcome(it, "failed", 0, f"{type(e).__name__}: {e}")
            out.append(o)
            self._log(o)
        return out

    def _one(self, it: Item, running) -> Outcome:
        if not it.deletable:
            return Outcome(it, "skipped", 0, "review-only item")
        s, who = owners_mod.state(it.owners, running, self.plat)
        if s is True:
            return Outcome(it, "skipped", 0, f"{who} is running")
        if s is None:
            return Outcome(it, "skipped", 0, f"could not tell whether {who} runs")

        if it.kind == "command" and it.action == "command" and not os.path.isabs(it.path):
            return self._command(it)
        try:
            st = os.lstat(it.path)
        except FileNotFoundError:
            return Outcome(it, "skipped", 0, "already gone")
        reason = self.guards.check(it.path, rules_scope=it.rules_scope, st=st)
        if reason:
            return Outcome(it, "skipped", 0, reason)
        if it.identity and (st.st_dev, st.st_ino) != tuple(it.identity):
            return Outcome(it, "skipped", 0, "changed since the scan")
        if not self.plat.owned_by_me(st):
            return Outcome(it, "skipped", 0, "owned by another user")
        if it.dev is not None and st.st_dev != it.dev:
            return Outcome(it, "skipped", 0, "on another disk")
        if it.action == "command":
            return self._command(it)
        if self.dry_run:
            return Outcome(it, "would-remove", it.size or 0)

        if stat.S_ISDIR(st.st_mode) and not self.plat.is_link(st):
            errors = remove_tree(it.path, st.st_dev, self.plat)
            if errors:
                return Outcome(it, "failed", 0, f"{len(errors)} entries left, first: {errors[0]}")
        else:
            _unlink(it.path, st, self.plat)
        return Outcome(it, "removed", it.size or 0)

    def _command(self, it: Item) -> Outcome:
        if self.dry_run:
            return Outcome(it, "would-remove", it.size or 0, "would run: " + " ".join(it.command))
        rc, _ = run(it.command, timeout=900)
        if rc == 0:
            return Outcome(it, "removed", it.size or 0, "ran: " + " ".join(it.command))
        return Outcome(it, "failed", 0, f"command exited {rc}")

    def _log(self, o: Outcome) -> None:
        if not self.log_path or o.status == "would-remove":
            return
        try:
            os.makedirs(os.path.dirname(self.log_path), mode=0o700, exist_ok=True)
            line = "\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), o.status, str(o.freed),
                              o.item.rule_id, _esc(o.item.path), _esc(o.message)])
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


def _esc(s: str) -> str:
    return "".join(c if ord(c) >= 32 else f"\\x{ord(c):02x}" for c in s)


def _unlink(path: str, st: os.stat_result, plat) -> None:
    if plat.is_link(st) and stat.S_ISDIR(st.st_mode):
        os.rmdir(path)  # Windows directory link / junction: removes the link only
        return
    try:
        os.unlink(path)
    except PermissionError:
        if os.name != "nt":
            raise
        os.chmod(path, stat.S_IWRITE)  # read-only file on Windows
        os.unlink(path)


def remove_tree(root: str, dev: int, plat) -> list[str]:
    """Remove root and everything below; links removed, never followed; other disks kept."""
    errors: list[str] = []

    def rm(d: str) -> bool:
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError as e:
            errors.append(f"{d}: {e.strerror}")
            return False
        ok = True
        for e in entries:
            try:
                st = e.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            except OSError as ex:
                errors.append(f"{e.path}: {ex.strerror}")
                ok = False
                continue
            try:
                if plat.is_link(st):
                    _unlink(e.path, st, plat)
                elif stat.S_ISDIR(st.st_mode):
                    if st.st_dev != dev:
                        errors.append(f"{e.path}: another disk is mounted here; kept")
                        ok = False
                    elif rm(e.path):
                        os.rmdir(e.path)
                    else:
                        ok = False
                else:
                    _unlink(e.path, st, plat)
            except FileNotFoundError:
                continue
            except OSError as ex:
                errors.append(f"{e.path}: {ex.strerror}")
                ok = False
        return ok

    if rm(root):
        try:
            os.rmdir(root)
        except OSError as e:
            errors.append(f"{root}: {e.strerror}")
    return errors
