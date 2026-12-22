"""Regenerate docs/screenshots/*.svg from a real, read-only scan.

    python3 docs/make_screenshots.py [--projects DIR ...]

The interactive screen is driven with scripted keys through a fake terminal
and each captured frame is drawn as an SVG terminal window. The deleter given
to the UI raises if it is ever called, so making screenshots cannot remove
anything.
"""

from __future__ import annotations

import argparse
import copy
import html
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from cleandump import report  # noqa: E402
from cleandump.guards import Guards  # noqa: E402
from cleandump.platforms import detect  # noqa: E402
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


def to_svg(lines: list[str], title: str) -> str:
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
    ap.add_argument("--projects", action="append", default=[])
    a = ap.parse_args()
    os.environ.setdefault("NO_COLOR", "")
    plat = detect()
    rs = load([builtin_rules_dir()], set(SELECTORS), set(PROVIDERS))
    eff = rs.effective(plat)
    guards = Guards(plat, eff.protect, eff.protect_rules, [])
    print("scanning (read-only)…")
    result = scan(Context(plat, eff, guards, extra_roots=[os.path.abspath(p) for p in a.projects]))
    os.makedirs(OUT, exist_ok=True)

    shot(result, [], "01-tree.svg", "clean_dump — results after the scan")
    shot(result, ["down", "right", "down", "down", " ", "down", " ", "down", " ", "down"],
         "02-expand-select.svg", "clean_dump — open a group, Space selects items")
    shot(result, ["/"] + list("node_modules") + ["enter", "down", "down", " "],
         "03-filter.svg", "clean_dump — / filters by text")
    shot(result, ["a", "d"], "04-confirm.svg", "clean_dump — d shows everything selected, then asks for yes")
    shot(result, ["down", "right", "down", "enter"], "05-details.svg", "clean_dump — Enter shows an item's details")
    shot(result, ["?"], "06-help.svg", "clean_dump — ? lists the keys")

    text = report.text(result, color=True).splitlines()
    lines = text[:ROWS - 2] + ["\x1b[2m  … (the report lists every item; shortened here)"]
    with open(os.path.join(OUT, "07-report.svg"), "w", encoding="utf-8") as f:
        f.write(to_svg(lines, "clean_dump --report"))
    print("wrote docs/screenshots/07-report.svg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
