"""Owner specs: who must not be running while their files go.

    chrome / proc:chrome     process name (glob allowed: electron[0-9]*)
    bundle:com.google.Chrome macOS bundle id (also matches its helpers)
    cmd:REGEX                full command line
    lock:PATH                a lock file, or a folder holding SingletonLock/lockfile
"""

from __future__ import annotations

import os

from .platforms import split_owner


def describe(spec: str, home: str = "") -> str:
    kind, val = split_owner(spec)
    if kind == "cmd":
        return f"a process matching {val}"
    if kind == "lock":
        short = "~" + val[len(home):] if home and val.startswith(home) else val
        return f"the app locking {short}"
    return val


def state(specs, running, plat) -> tuple[bool | None, str]:
    """(True, who) running, (None, who) cannot tell, (False, '') none running."""
    unknown = ""
    for spec in specs:
        kind, val = split_owner(spec)
        if kind == "proc":
            s = running.proc_state(val)
        elif kind == "bundle":
            s = running.bundle_state(val) if plat.name == "macos" else False
        elif kind == "cmd":
            s = running.cmd_state(val)
        else:
            s = plat.lock_dir_state(val) if os.path.isdir(val) else plat.lock_file_state(val)
        if s is True:
            return True, describe(spec, plat.home)
        if s is None and not unknown:
            unknown = describe(spec, plat.home)
    if unknown:
        return None, unknown
    return False, ""
