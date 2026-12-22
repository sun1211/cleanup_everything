"""Platform layer: everything that differs between operating systems lives here.

Adding a platform = one subclass registered in REGISTRY (optional: unknown
POSIX systems fall back to `Platform`) plus a `rules/<name>.toml` file.
Every probe answers True / False / None, and None (unknown) always keeps.
"""

from __future__ import annotations

import fnmatch
import glob as _glob
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
from typing import Callable, Iterable


def run(argv, timeout: float = 10.0, env: dict | None = None) -> tuple[int, str]:
    """Run a command without a shell. 127 = missing, 124 = timeout."""
    try:
        p = subprocess.run(list(argv), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           errors="replace", timeout=timeout, env=env)
        return p.returncode, p.stdout
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:
        return 126, ""


def norm_proc(name: str) -> str:
    n = name.strip().lower()
    return n[:-4] if n.endswith(".exe") else n


OWNER_KINDS = ("proc", "bundle", "cmd", "lock")


def split_owner(spec: str) -> tuple[str, str]:
    kind, sep, value = spec.partition(":")
    if sep and kind in OWNER_KINDS:
        return kind, value
    return "proc", spec


class Running:
    """One snapshot of running processes. names=None means the list was unreadable."""

    def __init__(self, names: Iterable[str] | None, bundles: Iterable[str] | None = None,
                 cmdlines: Callable[[], list[str] | None] | None = None):
        self.ok = names is not None
        self.names = {norm_proc(n) for n in (names or ()) if n.strip()}
        self.bundles_ok = bundles is not None
        self.bundles = {b.lower() for b in (bundles or ())}
        self._loader = cmdlines
        self._cmdlines: list[str] | None = None
        self._loaded = False

    def cmdlines(self) -> list[str] | None:
        if not self._loaded:
            self._loaded = True
            self._cmdlines = self._loader() if self._loader else None
        return self._cmdlines

    def proc_state(self, pattern: str) -> bool | None:
        if not self.ok:
            return None
        p = norm_proc(pattern)
        if any(c in p for c in "*?["):
            return any(fnmatch.fnmatchcase(n, p) for n in self.names)
        return p in self.names

    def bundle_state(self, bundle: str) -> bool | None:
        if not self.bundles_ok:
            return None
        v = bundle.lower()
        for b in self.bundles:
            if v == b or v.startswith(b + "."):
                return True
            if b.startswith(v + ".") and v.count(".") >= 2:
                return True
        return False

    def cmd_state(self, regex: str) -> bool | None:
        lines = self.cmdlines()
        if lines is None:
            return None
        try:
            rx = re.compile(regex, re.I)
        except re.error:
            return None
        return any(rx.search(line) for line in lines)


class Platform:
    """Generic POSIX behaviour; also the fallback for systems with no subclass."""

    name = "posix"
    family = "posix"
    case_insensitive = False
    cwd_probe = True
    shims: tuple[str, ...] = ()

    def __init__(self, home: str | None = None, env: dict | None = None):
        self.env = dict(os.environ) if env is None else dict(env)
        self.home = os.path.normpath(home or os.path.expanduser("~"))
        if home:
            self.env["HOME"] = self.home
        self.env.setdefault("HOME", self.home)
        self.real_home = os.path.realpath(self.home)

    # -- identity -----------------------------------------------------------
    def applies(self, platforms: Iterable[str]) -> bool:
        for p in platforms:
            p = p.lower()
            if p in ("*", "all", self.name, self.family):
                return True
        return False

    def key(self, path: str) -> str:
        return path.casefold() if self.case_insensitive else path

    def config_dir(self) -> str:
        base = self.env.get("XDG_CONFIG_HOME") or os.path.join(self.home, ".config")
        return os.path.join(base, "clean_dump")

    def state_dir(self) -> str:
        base = self.env.get("XDG_STATE_HOME") or os.path.join(self.home, ".local", "state")
        return os.path.join(base, "clean_dump")

    # -- file facts -----------------------------------------------------------
    def is_link(self, st: os.stat_result) -> bool:
        return stat.S_ISLNK(st.st_mode)

    def owned_by_me(self, st: os.stat_result) -> bool:
        return st.st_uid == os.getuid()

    def tool_usable(self, tool: str) -> bool:
        path = shutil.which(tool, path=self.env.get("PATH"))
        if not path:
            return False
        if tool in self.shims and os.path.realpath(path) == f"/usr/bin/{tool}":
            return self.developer_tools_present()
        return True

    def developer_tools_present(self) -> bool:
        return True

    # -- processes --------------------------------------------------------------
    def snapshot(self) -> Running:
        rc, out = run(["ps", "-axo", "comm="])
        names = [line.rsplit("/", 1)[-1] for line in out.splitlines()] if rc == 0 and out.strip() else None
        return Running(names, None, self._ps_cmdlines)

    def _ps_cmdlines(self) -> list[str] | None:
        rc, out = run(["ps", "-axo", "command="])
        return out.splitlines() if rc == 0 else None

    def project_cwds(self) -> list[str] | None:
        rc, out = run(["lsof", "-a", "-d", "cwd", "-u", str(os.getuid()), "-Fn"], timeout=15)
        if rc not in (0, 1) or not out.strip():
            return None
        return [line[1:] for line in out.splitlines() if line.startswith("n")]

    def lock_file_state(self, path: str) -> bool | None:
        """Chromium/Electron SingletonLock: a symlink to '<host>-<pid>'."""
        try:
            target = os.readlink(path)
        except FileNotFoundError:
            return False
        except OSError:
            return None if os.path.lexists(path) else False
        m = re.search(r"-(\d+)$", target)
        if not m:
            return None
        host = target[: m.start()]
        local = socket.gethostname()
        if host and host.split(".")[0] != local.split(".")[0]:
            return None  # written by another machine (network home): cannot check
        try:
            os.kill(int(m.group(1)), 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return None

    lock_names = ("SingletonLock",)

    def lock_dir_state(self, d: str) -> bool | None:
        """Any lock up to two folders below d held? None when one cannot be read."""
        unknown = False
        for depth in ("", "*", os.path.join("*", "*")):
            for name in self.lock_names:
                for lock in _glob.glob(os.path.join(_glob.escape(d), depth, name)):
                    s = self.lock_file_state(lock)
                    if s is True:
                        return True
                    if s is None:
                        unknown = True
        return None if unknown else False


class MacOS(Platform):
    name = "macos"
    case_insensitive = True
    shims = ("git", "xcrun", "python3", "make", "clang", "swift")

    def developer_tools_present(self) -> bool:
        # /usr/bin/git and friends open an install dialog without developer tools.
        return run(["/usr/bin/xcode-select", "-p"])[0] == 0

    def snapshot(self) -> Running:
        snap = super().snapshot()
        rc, out = run(["/usr/bin/lsappinfo", "list"])
        if rc == 0:
            snap.bundles_ok = True
            snap.bundles = {b.lower() for b in re.findall(r'bundleID="([^"]+)"', out)}
        return snap


class Linux(Platform):
    name = "linux"

    def snapshot(self) -> Running:
        if not os.path.isdir("/proc"):
            return super().snapshot()
        names: set[str] = set()
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace") as f:
                    names.add(f.read().strip())
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    argv0 = f.read().split(b"\0", 1)[0].decode(errors="replace")
                if argv0:
                    names.add(os.path.basename(argv0))
            except OSError:
                continue
        return Running(names, None, self._proc_cmdlines)

    def _proc_cmdlines(self) -> list[str] | None:
        out = []
        for pid in os.listdir("/proc"):
            if pid.isdigit():
                try:
                    with open(f"/proc/{pid}/cmdline", "rb") as f:
                        out.append(f.read().replace(b"\0", b" ").decode(errors="replace"))
                except OSError:
                    continue
        return out

    def project_cwds(self) -> list[str] | None:
        if not os.path.isdir("/proc"):
            return super().project_cwds()
        uid, out = os.getuid(), []
        for pid in os.listdir("/proc"):
            if pid.isdigit():
                try:
                    if os.stat(f"/proc/{pid}").st_uid == uid:
                        out.append(os.readlink(f"/proc/{pid}/cwd"))
                except OSError:
                    continue
        return out


class Windows(Platform):
    name = "windows"
    family = "windows"
    case_insensitive = True
    cwd_probe = False  # Windows exposes no other process's working folder
    lock_names = ("lockfile", "parent.lock")

    def config_dir(self) -> str:
        return os.path.join(self.env.get("APPDATA") or os.path.join(self.home, "AppData", "Roaming"), "clean_dump")

    def state_dir(self) -> str:
        return os.path.join(self.env.get("LOCALAPPDATA") or os.path.join(self.home, "AppData", "Local"), "clean_dump")

    def is_link(self, st: os.stat_result) -> bool:
        # Symlinks and junctions are both reparse points.
        return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)

    def owned_by_me(self, st: os.stat_result) -> bool:
        return True

    def snapshot(self) -> Running:
        import csv
        import io
        rc, out = run(["tasklist", "/fo", "csv", "/nh"], timeout=15)
        names = [row[0] for row in csv.reader(io.StringIO(out)) if row] if rc == 0 and out.strip() else None
        return Running(names, None, self._cim_cmdlines)

    def _cim_cmdlines(self) -> list[str] | None:
        rc, out = run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                       "Get-CimInstance Win32_Process | ForEach-Object { $_.CommandLine }"], timeout=30)
        return out.splitlines() if rc == 0 else None

    def project_cwds(self) -> list[str] | None:
        return None

    def lock_file_state(self, path: str) -> bool | None:
        """A file another process holds open without sharing = in use."""
        if not os.path.lexists(path):
            return False
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        h = k32.CreateFileW(path, 0x80000000, 0, None, 3, 0x02000000, None)
        if h == wintypes.HANDLE(-1).value:
            err = ctypes.get_last_error()
            if err in (32, 33):  # sharing / lock violation
                return True
            return False if err in (2, 3) else None
        k32.CloseHandle(h)
        return False


REGISTRY: dict[str, type[Platform]] = {"macos": MacOS, "linux": Linux, "windows": Windows}


def current_name() -> str:
    if sys.platform == "darwin":
        return "macos"
    if sys.platform in ("win32", "cygwin"):
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    return re.sub(r"\d+$", "", sys.platform)  # freebsd14 -> freebsd


def detect(home: str | None = None, env: dict | None = None, name: str | None = None) -> Platform:
    n = name or current_name()
    cls = REGISTRY.get(n)
    if cls:
        return cls(home, env)
    plat = Platform(home, env)
    plat.name = n
    return plat
