"""Path templates used in rule files.

    ~/x                      the user's home
    ${VAR}                   an environment variable (rule skipped when unset)
    ${VAR:-default}          the variable, or the default when unset or empty

Templates are written with "/" on every platform; normpath turns them into
the native form.
"""

from __future__ import annotations

import os
import re

_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_()]*)(?::-([^}]*))?\}")


class MissingVar(Exception):
    pass


def expand(template: str, env: dict, home: str) -> str:
    s = template
    if s == "~" or s.startswith("~/") or s.startswith("~\\"):
        s = home + s[1:]

    def rep(m: re.Match) -> str:
        name, default = m.group(1), m.group(2)
        val = _env_get(env, name)
        if val:
            return val
        if default is not None:
            return expand(default, env, home)
        raise MissingVar(name)

    s = _VAR.sub(rep, s)
    return os.path.normpath(s)


def _env_get(env: dict, name: str) -> str | None:
    if name in env:
        return env[name]
    if os.name == "nt":  # Windows variables are case-insensitive
        low = name.lower()
        for k, v in env.items():
            if k.lower() == low:
                return v
    return None


def try_expand(template: str, env: dict, home: str) -> str | None:
    try:
        return expand(template, env, home)
    except MissingVar:
        return None
