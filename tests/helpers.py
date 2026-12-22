"""Shared test fixtures. Fixtures live in a fresh temp folder; set
CLEAN_DUMP_KEEP_FIXTURES=1 to leave them in place after the run."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import textwrap
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cleandump.guards import Guards  # noqa: E402
from cleandump.platforms import Platform, Running  # noqa: E402
from cleandump.providers import PROVIDERS  # noqa: E402
from cleandump.rules import load  # noqa: E402
from cleandump.scanner import Context, scan  # noqa: E402
from cleandump.selectors import SELECTORS  # noqa: E402


class FakePlatform(Platform):
    name = "testos"

    def __init__(self, home, running=(), cwds=None):
        super().__init__(home, {"HOME": home, "PATH": os.environ.get("PATH", "")})
        self._running = list(running)
        self._cwds = [] if cwds is None else cwds

    def snapshot(self):
        return Running(self._running, None, lambda: list(self._running))

    def project_cwds(self):
        return self._cwds


def make_home(testcase) -> str:
    home = os.path.realpath(tempfile.mkdtemp(prefix="cdhome-"))
    if not os.environ.get("CLEAN_DUMP_KEEP_FIXTURES"):
        testcase.addCleanup(shutil.rmtree, home, True)
    return home


def under(home: str, rel: str) -> str:
    """home + a "/"-separated relative path, in this OS's own form."""
    return os.path.normpath(os.path.join(home, *rel.split("/")))


def symlink_or_skip(testcase, src: str, dst: str) -> None:
    try:
        os.symlink(src, dst, target_is_directory=os.path.isdir(src))
    except (OSError, NotImplementedError) as e:  # Windows without Developer Mode
        testcase.skipTest(f"cannot create symlinks here: {e}")


def touch(path: str, size: int = 4096, age_days: float = 0) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * size)
    if age_days:
        t = time.time() - age_days * 86400
        os.utime(path, (t, t))
    return path


def write_rules(dirpath: str, name: str, body: str) -> str:
    os.makedirs(dirpath, exist_ok=True)
    p = os.path.join(dirpath, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(textwrap.dedent(body))
    return p


def run_scan(plat, rules_dir, whitelist=(), extra_roots=()):
    rs = load([rules_dir], set(SELECTORS), set(PROVIDERS))
    eff = rs.effective(plat)
    guards = Guards(plat, eff.protect, eff.protect_rules, list(whitelist))
    ctx = Context(plat, eff, guards, extra_roots=extra_roots, size_timeout=10, workers=2)
    ctx.issues.extend(rs.issues)
    return scan(ctx), guards, eff
