"""Regenerate docs/screenshots/*.svg and docs/social-preview.svg.

    python3 docs/make_screenshots.py                     # demo home (what the README uses)
    python3 docs/make_screenshots.py --real [--projects DIR ...]   # your own machine, read-only

The default builds a demo home folder in the temp folder (sample caches, logs and
projects, macOS rules, a fixed process list) so the pictures are reproducible and
show nobody's real files. Sizes in the demo are sample values, not measured.

The interactive screen is driven with scripted keys through a fake terminal and
each captured frame is drawn as an SVG terminal window. The deleter given to the
UI raises if it is ever called, so making screenshots cannot remove anything.
The demo home is removed afterwards unless CLEAN_DUMP_KEEP_FIXTURES=1.
"""

from __future__ import annotations

import argparse
import copy
import html
import os
import re
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from cleandump import report  # noqa: E402
from cleandump import scanner as scanner_mod  # noqa: E402
from cleandump.guards import Guards  # noqa: E402
from cleandump.platforms import MacOS, Running, detect  # noqa: E402
from cleandump.providers import PROVIDERS  # noqa: E402
from cleandump.rules import builtin_rules_dir, load  # noqa: E402
from cleandump.scanner import Context, scan  # noqa: E402
from cleandump.selectors import SELECTORS  # noqa: E402
from cleandump.term import FakeTerminal  # noqa: E402
from cleandump.tui import App  # noqa: E402

OUT = os.path.join(HERE, "screenshots")
COLS, ROWS = 112, 30
CW, LH, FS, PAD, TOP = 8.4, 19, 14, 16, 40  # cell width, line height, font size, padding, title bar
BG, FG = "#1e1f29", "#d8dae6"
COLORS = {31: "#ff6e6e", 32: "#69dd8b", 33: "#f1d36b", 36: "#6fd3e8"}
SGR = re.compile(r"\x1b\[([0-9;]*)m")


class NoDelete:
    def run(self, items, progress=None):
        raise RuntimeError("screenshots never delete")


# ------------------------------------------------------------------ demo home ----

MB, GB = 1024 ** 2, 1024 ** 3
DEMO_HOME_SHOWN = "/Users/you"
# (path under home, sample size in bytes, age in days). A path ending in "/" is a folder.
DEMO = [
    ("Library/Caches/CocoaPods/", 2.4 * GB, 9),
    ("Library/Caches/com.spotify.client/", 1.9 * GB, 0),
    ("Library/Caches/Yarn/", 880 * MB, 12),
    ("Library/Caches/org.swift.swiftpm/", 640 * MB, 3),
    ("Library/Caches/com.figma.Desktop/", 450 * MB, 1),
    ("Library/Caches/electron/", 310 * MB, 40),
    ("Library/Caches/pip/", 210 * MB, 18),
    ("Library/Caches/node-gyp/", 120 * MB, 60),
    ("Library/Caches/com.apple.Safari/", 96 * MB, 0),
    ("Library/Caches/com.tinyspeck.slackmacgap/", 380 * MB, 0),   # kept: Slack is running
    ("Library/Caches/Homebrew/downloads/", 520 * MB, 21),
    ("Library/Caches/ms-playwright/", 1.1 * GB, 30),
    ("Library/Logs/DiagnosticReports/old-crash.ips", 2 * MB, 45),
    ("Library/Logs/com.example.sync/sync.log", 38 * MB, 20),
    ("Library/Logs/fresh.log", 1 * MB, 1),                          # kept: newer than 7 days
    ("Library/Application Support/Code/CachedData/", 410 * MB, 6),
    ("Library/Application Support/Code/Cache/", 180 * MB, 6),
    ("Library/Application Support/Code/logs/", 24 * MB, 2),
    ("Library/Application Support/Slack/Cache/", 260 * MB, 0),     # kept: Slack is running
    ("Library/Application Support/Google/Chrome/Default/Code Cache/", 330 * MB, 1),
    ("Library/Application Support/Google/Chrome/Default/GPUCache/", 12 * MB, 1),
    ("Library/Application Support/Google/Chrome/Profile 1/Code Cache/", 96 * MB, 4),
    ("Library/Application Support/Google/Chrome/Default/Cookies", 1 * MB, 0),  # never touched
    ("Library/Developer/Xcode/DerivedData/Weather-abcdef/", 3.2 * GB, 14),
    ("Library/Developer/Xcode/DerivedData/Notes-123456/", 1.1 * GB, 50),
    ("Library/Saved Application State/com.example.Editor.savedState/", 1 * MB, 90),
    (".npm/_cacache/content-v2/", 1.3 * GB, 5),
    (".npm/_cacache/index-v5/", 42 * MB, 5),
    (".cache/prisma/master/", 160 * MB, 33),
    (".gradle/caches/", 6.8 * GB, 2),
    (".cargo/registry/", 1.4 * GB, 8),
    (".ollama/models/", 9.6 * GB, 20),
    ("Downloads/Xcode_16.xip", 3.4 * GB, 120),
    ("Downloads/Docker.dmg", 610 * MB, 75),
    ("Projects/shop-web/package.json", 1024, 3),
    ("Projects/shop-web/node_modules/", 720 * MB, 21),
    ("Projects/shop-web/node_modules/.package-lock.json", 1024, 21),
    ("Projects/shop-web/.next/", 310 * MB, 21),
    ("Projects/api/Cargo.toml", 1024, 30),
    ("Projects/api/target/", 2.1 * GB, 30),
    ("Projects/ml-notebooks/requirements.txt", 1024, 90),
    ("Projects/ml-notebooks/.venv/pyvenv.cfg", 1024, 90),
    ("Projects/ml-notebooks/.venv/", 1.2 * GB, 90),
    ("Projects/ml-notebooks/src/__pycache__/", 3 * MB, 90),
    ("Projects/mobile-app/package.json", 1024, 40),
    ("Projects/mobile-app/node_modules/", 540 * MB, 40),
    ("Projects/mobile-app/node_modules/.package-lock.json", 1024, 40),
    ("Projects/mobile-app/ios/Podfile", 1024, 40),
    ("Projects/mobile-app/ios/Pods/", 830 * MB, 40),
    ("Projects/blog/package.json", 1024, 0),
    ("Projects/blog/node_modules/", 230 * MB, 0),                  # kept: used today
    ("Projects/blog/node_modules/.package-lock.json", 1024, 0),
]


class DemoMac(MacOS):
    """macOS rules on the demo home, with a fixed process list: only Slack runs."""

    def snapshot(self):
        names = ["Slack", "Finder", "zsh"]
        return Running(names, ["com.tinyspeck.slackmacgap", "com.apple.finder"], lambda: list(names))

    def project_cwds(self):
        return []

    def developer_tools_present(self):
        return False


def build_demo_home() -> tuple[str, dict]:
    home = os.path.realpath(tempfile.mkdtemp(prefix="cd-demo-"))
    sizes = {}
    now = time.time()
    for rel, size, age in DEMO:
        t = now - age * 86400
        if rel.endswith("/"):
            path = os.path.join(home, rel.rstrip("/"))
            os.makedirs(path, exist_ok=True)
            leaf = os.path.join(path, "data.bin")
            if not os.path.exists(leaf):
                with open(leaf, "wb") as f:
                    f.write(b"x" * 512)
                os.utime(leaf, (t, t))
        else:
            path = os.path.join(home, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"x" * 512)
            os.utime(path, (t, t))
        sizes[os.path.normpath(path)] = int(size)
    # folders get the age of their entry too ("." in a target's age_from reads the folder itself)
    for rel, _size, age in sorted(DEMO, key=lambda e: -e[0].count("/")):
        path = os.path.join(home, rel.rstrip("/"))
        t = now - age * 86400
        os.utime(path if rel.endswith("/") else os.path.dirname(path), (t, t))
    return home, sizes


def demo_scan():
    home, sizes = build_demo_home()
    real_measure = scanner_mod.measure

    def sample_measure(path, timeout, plat):
        n, partial, newest = real_measure(path, timeout, plat)
        return sizes.get(os.path.normpath(path), n), partial, newest

    scanner_mod.measure = sample_measure
    try:
        plat = DemoMac(home, {"HOME": home, "PATH": os.environ.get("PATH", "")})
        rs = load([builtin_rules_dir()], set(SELECTORS), set(PROVIDERS))
        eff = rs.effective(plat)
        # rules that ask the real system (simulators, brew, go) stay out of the demo
        eff.rules = [r for r in eff.rules if not r.provider == "mac-unavailable-simulators"
                     and r.action != "command"]
        guards = Guards(plat, eff.protect, eff.protect_rules, [])
        result = scan(Context(plat, eff, guards, size_timeout=10, workers=4))
    finally:
        scanner_mod.measure = real_measure
    return result, home


def real_scan(projects):
    plat = detect()
    rs = load([builtin_rules_dir()], set(SELECTORS), set(PROVIDERS))
    eff = rs.effective(plat)
    guards = Guards(plat, eff.protect, eff.protect_rules, [])
    return scan(Context(plat, eff, guards, extra_roots=[os.path.abspath(p) for p in projects])), None


class ScriptedTerminal(FakeTerminal):
    """Stops the UI (via KeyboardInterrupt, which App.run treats as quit) when keys run out."""

    def read_key(self, timeout=None):
        if not self.keys:
            raise KeyboardInterrupt
        return self.keys.pop(0)


def spans(line: str):
    """Split an ANSI line into (text, style) runs."""
    style = {"bold": False, "dim": False, "rev": False, "fg": None}
    pos = 0
    for m in SGR.finditer(line):
        if m.start() > pos:
            yield line[pos:m.start()], dict(style)
        for code in [int(c) for c in (m.group(1) or "0").split(";") if c]:
            if code == 0:
                style = {"bold": False, "dim": False, "rev": False, "fg": None}
            elif code == 1:
                style["bold"] = True
            elif code == 2:
                style["dim"] = True
            elif code == 7:
                style["rev"] = True
            elif code in COLORS:
                style["fg"] = COLORS[code]
        pos = m.end()
    if pos < len(line):
        yield line[pos:], dict(style)
    if not line:
        return


HIDE: list[tuple[str, str]] = []  # (real text, shown text): the demo home becomes /Users/you


def to_svg(lines: list[str], title: str) -> str:
    for real, shown in HIDE:
        lines = [ln.replace(real, shown) for ln in lines]
    w = int(PAD * 2 + COLS * CW)
    h = int(TOP + PAD + len(lines) * LH)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        f'<rect width="{w}" height="{h}" rx="10" fill="{BG}"/>',
        f'<rect width="{w}" height="28" rx="10" fill="#2b2d3a"/><rect y="18" width="{w}" height="10" fill="#2b2d3a"/>',
        '<circle cx="18" cy="14" r="6" fill="#ff5f57"/><circle cx="38" cy="14" r="6" fill="#febc2e"/>'
        '<circle cx="58" cy="14" r="6" fill="#28c840"/>',
        f'<text x="{w / 2}" y="18" fill="#9a9db0" font-family="Menlo, Consolas, monospace" font-size="12" '
        f'text-anchor="middle">{html.escape(title)}</text>',
        f'<g font-family="Menlo, Consolas, \'DejaVu Sans Mono\', monospace" font-size="{FS}" xml:space="preserve">',
    ]
    for row, line in enumerate(lines):
        y = TOP + PAD + row * LH
        col = 0
        for text, st in spans(line):
            if not text:
                continue
            x = PAD + col * CW
            if not text.strip() and not st["rev"]:
                col += len(text)
                continue
            fg = st["fg"] or FG
            if st["rev"]:
                out.append(f'<rect x="{x:.1f}" y="{y - LH + 5}" width="{len(text) * CW:.1f}" height="{LH}" fill="{FG}"/>')
                fg = BG
            attrs = f'fill="{fg}"'
            if st["bold"]:
                attrs += ' font-weight="bold"'
            if st["dim"]:
                attrs += ' opacity="0.6"'
            # Each run is pinned to its own cells (x + textLength), so columns stay aligned and
            # nothing is cut off whatever monospace font the viewer falls back to. Spaces become
            # no-break spaces because SVG viewers collapse runs of ordinary spaces.
            body = html.escape(text).replace(" ", "\u00a0")
            out.append(f'<text x="{x:.1f}" y="{y}" textLength="{len(text) * CW:.1f}" '
                       f'lengthAdjust="spacingAndGlyphs" {attrs}>{body}</text>')
            col += len(text)
    out.append("</g></svg>")
    return "\n".join(out)


def shot(result, keys, name, title):
    term = ScriptedTerminal(keys, COLS, ROWS)
    App(copy.deepcopy(result), term, deleter=NoDelete(), color=True).run()  # fresh selection per shot
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(to_svg(term.frames[-1], title))
    print("wrote", os.path.relpath(path, os.path.dirname(HERE)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", action="store_true", help="scan this machine instead of the demo home")
    ap.add_argument("--projects", action="append", default=[], help="with --real: extra project roots")
    a = ap.parse_args()
    os.environ.setdefault("NO_COLOR", "")
    print("scanning (read-only)…")
    result, home = real_scan(a.projects) if a.real else demo_scan()
    if home:
        HIDE.append((home, DEMO_HOME_SHOWN))
        result.home = home
    os.makedirs(OUT, exist_ok=True)
    try:
        shot(result, [], "01-tree.svg", "clean_dump — results after the scan")
        shot(result, ["down", "right", "down", "down", " ", "down", " ", "down", " ", "down"],
             "02-expand-select.svg", "clean_dump — open a group, Space selects items")
        shot(result, ["/"] + list("node_modules") + ["enter", "down", "down", " "],
             "03-filter.svg", "clean_dump — / filters by text")
        shot(result, ["a", "d"], "04-confirm.svg", "clean_dump — d shows everything selected, then asks for yes")
        shot(result, ["down", "right", "down", "enter"], "05-details.svg",
             "clean_dump — Enter shows an item's details")
        shot(result, ["?"], "06-help.svg", "clean_dump — ? lists the keys")

        text = report.text(result, color=True).splitlines()
        lines = text[:ROWS - 2] + ["\x1b[2m  … (the report lists every item; shortened here)"]
        with open(os.path.join(OUT, "07-report.svg"), "w", encoding="utf-8") as f:
            f.write(to_svg(lines, "clean_dump --report"))
        print("wrote docs/screenshots/07-report.svg")
    finally:
        if home and not os.environ.get("CLEAN_DUMP_KEEP_FIXTURES"):
            shutil.rmtree(home, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
