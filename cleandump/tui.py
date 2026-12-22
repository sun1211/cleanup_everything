"""Interactive tree: tier > group > item. Every item is reachable; groups expand and collapse."""

from __future__ import annotations

import os
import re
import time

from . import fmt
from .model import TIERS, Item, ScanResult
from .term import supports_unicode


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}" + ("" if count == 1 else "s")


TIER_TITLES = {
    "safe": "SAFE · rebuildable caches and old logs",
    "project": "PROJECT · build output in idle projects",
    "review": "REVIEW · large data, your call",
}
AUTO_EXPAND = 6
SORTS = ("size", "path", "age")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class Style:
    def __init__(self, color: bool):
        c = color
        self.bold = "\x1b[1m" if c else ""
        self.dim = "\x1b[2m" if c else ""
        self.rev = "\x1b[7m"
        self.reset = "\x1b[0m"
        self.tier = {"safe": "\x1b[32m", "project": "\x1b[36m", "review": "\x1b[33m"} if c else {t: "" for t in TIERS}
        self.red = "\x1b[31m" if c else ""
        self.yellow = "\x1b[33m" if c else ""
        self.green = "\x1b[32m" if c else ""


class Node:
    __slots__ = ("kind", "label", "tier", "children", "item", "expanded", "parent")

    def __init__(self, kind, label, tier, parent=None, item=None):
        self.kind, self.label, self.tier, self.parent, self.item = kind, label, tier, parent, item
        self.children: list[Node] = []
        self.expanded = False


class Model:
    def __init__(self, items: list[Item]):
        self.sort = "size"
        self.filter = ""
        self.root = Node("root", "", None)
        self.items: list[Item] = []
        self.set_items(items)

    def set_items(self, items: list[Item]) -> None:
        open_groups = {(g.tier, g.label) for t in self.root.children for g in t.children if g.expanded}
        closed_tiers = {t.tier for t in self.root.children if not t.expanded}
        first_build = not self.root.children
        self.items = list(items)
        tiers = {t: Node("tier", TIER_TITLES[t], t, self.root) for t in TIERS}
        groups: dict[tuple[str, str], Node] = {}
        for it in self.items:
            g = groups.get((it.tier, it.category))
            if g is None:
                g = Node("group", it.category, it.tier, tiers[it.tier])
                groups[(it.tier, it.category)] = g
                tiers[it.tier].children.append(g)
            g.children.append(Node("item", it.path, it.tier, g, it))
        for key, g in groups.items():
            g.expanded = (len(g.children) <= AUTO_EXPAND) if first_build else key in open_groups
        for t, node in tiers.items():
            node.expanded = t not in closed_tiers
        self.root.children = [tiers[t] for t in TIERS if tiers[t].children]

    # -- filter / sort -----------------------------------------------------------
    def item_visible(self, it: Item) -> bool:
        if not self.filter:
            return True
        f = self.filter.casefold()
        return f in it.path.casefold() or f in it.category.casefold()

    def visible_items(self, node: Node) -> list[Item]:
        if node.kind == "item":
            return [node.item] if self.item_visible(node.item) else []
        out = []
        for c in node.children:
            out.extend(self.visible_items(c))
        return out

    def _item_key(self, n: Node):
        it = n.item
        if self.sort == "path":
            return it.path.casefold()
        if self.sort == "age":
            return it.newest if it.newest is not None else float("inf")
        return -(it.size or 0)

    def rows(self) -> list[tuple[Node, int]]:
        out = []
        for tier in self.root.children:
            groups = [g for g in tier.children if self.visible_items(g)]
            if not groups:
                continue
            out.append((tier, 0))
            if not tier.expanded:
                continue
            groups.sort(key=lambda g: -sum(i.size or 0 for i in self.visible_items(g)))
            for g in groups:
                out.append((g, 1))
                if g.expanded or self.filter:
                    kids = [c for c in g.children if self.item_visible(c.item)]
                    kids.sort(key=self._item_key)
                    out.extend((c, 2) for c in kids)
        return out

    # -- selection ---------------------------------------------------------------
    def check(self, node: Node) -> str:
        its = [i for i in self.visible_items(node) if i.selectable]
        if not its:
            return "none"
        n = sum(1 for i in its if i.selected)
        return "all" if n == len(its) else "some" if n else "none"

    def toggle(self, node: Node) -> None:
        its = [i for i in self.visible_items(node) if i.selectable]
        target = self.check(node) != "all"
        for i in its:
            i.selected = target

    def select_all(self, tiers) -> None:
        for i in self.items:
            if i.tier in tiers and i.selectable and self.item_visible(i):
                i.selected = True

    def select_none(self) -> None:
        for i in self.items:
            i.selected = False

    def selected(self) -> list[Item]:
        return [i for i in self.items if i.selected]

    def remove(self, gone: set[int]) -> None:
        self.set_items([i for i in self.items if id(i) not in gone])

    def set_expanded(self, value: bool) -> None:
        for t in self.root.children:
            for g in t.children:
                g.expanded = value


class App:
    def __init__(self, result: ScanResult, term, deleter=None, rescan=None, dry_run: bool = False,
                 color: bool | None = None):
        self.result = result
        self.model = Model(result.items)
        self.term = term
        self.deleter = deleter
        self.rescan = rescan
        self.dry_run = dry_run
        self.home = result.home
        self.cursor = 0
        self.offset = 0
        self.message = ""
        if color is None:
            color = not os.environ.get("NO_COLOR")
        self.s = Style(color)
        uni = supports_unicode()
        self.open_glyph, self.closed_glyph = ("▾", "▸") if uni else ("-", "+")

    # -- main loop ---------------------------------------------------------------
    def run(self) -> None:
        try:
            while True:
                rows = self.model.rows()
                self._clamp(rows)
                self.render(rows)
                k = self.term.read_key(timeout=0.5)
                if k is None:
                    continue
                if not self.handle(k, rows):
                    return
        except KeyboardInterrupt:
            return

    def _clamp(self, rows) -> None:
        self.cursor = max(0, min(self.cursor, len(rows) - 1)) if rows else 0

    def body_height(self) -> int:
        return max(3, self.term.size()[1] - 5)

    def handle(self, k: str, rows) -> bool:
        node = rows[self.cursor][0] if rows else None
        h = self.body_height()
        if k in ("q", "ctrl-c", "eof"):
            return False
        if k == "esc":
            if self.model.filter:
                self.model.filter = ""
                return True
            return False
        if k in ("up", "k"):
            self.cursor -= 1
        elif k in ("down", "j"):
            self.cursor += 1
        elif k in ("pgup", "ctrl-b"):
            self.cursor -= h
        elif k in ("pgdn", "ctrl-f"):
            self.cursor += h
        elif k in ("home", "g"):
            self.cursor = 0
        elif k in ("end", "G"):
            self.cursor = len(rows) - 1
        elif k in ("right", "l") and node is not None:
            if node.kind != "item":
                if not node.expanded:
                    node.expanded = True
                elif self.cursor + 1 < len(rows):
                    self.cursor += 1
        elif k in ("left", "h") and node is not None:
            if node.kind != "item" and node.expanded:
                node.expanded = False
            else:
                self._go_parent(rows, node)
        elif k == "enter" and node is not None:
            if node.kind == "item":
                self.info(node.item)
            else:
                node.expanded = not node.expanded
        elif k == "i" and node is not None and node.kind == "item":
            self.info(node.item)
        elif k == " " and node is not None:
            self.model.toggle(node)
        elif k == "a":
            self.model.select_all(("safe", "project"))
        elif k == "A":
            self.model.select_all(TIERS)
        elif k == "n":
            self.model.select_none()
        elif k == "e":
            self.model.set_expanded(True)
        elif k == "c":
            self.model.set_expanded(False)
            if node is not None and node.kind == "item":
                self._go_parent(rows, node)
        elif k == "s":
            self.model.sort = SORTS[(SORTS.index(self.model.sort) + 1) % len(SORTS)]
            self.message = f"Sorted by {self.model.sort}"
        elif k == "/":
            self.filter_prompt()
            self.cursor = 0
        elif k in ("d", "delete"):
            self.delete_flow()
        elif k == "r" and self.rescan:
            self.do_rescan()
        elif k == "?":
            self.help()
        return True

    def _go_parent(self, rows, node) -> None:
        if node is None or node.parent is None or node.parent.kind == "root":
            return
        for i, (n, _) in enumerate(rows):
            if n is node.parent:
                self.cursor = i
                return

    # -- rendering ----------------------------------------------------------------
    def render(self, rows) -> None:
        cols, lines = self.term.size()
        h = self.body_height()
        if self.cursor < self.offset:
            self.offset = self.cursor
        elif self.cursor >= self.offset + h:
            self.offset = self.cursor - h + 1
        self.offset = max(0, min(self.offset, max(0, len(rows) - h)))
        s = self.s
        total = sum(i.size or 0 for i in self.model.items)
        left = f" clean_dump · {self.result.platform} · {len(self.model.items)} items · {fmt.human(total)}"
        right = "DRY RUN " if self.dry_run else ""
        out = [s.bold + self._fit2(left, right, cols)]
        out.append(s.dim + fmt.truncate(" Space select  →← open/close  a all  n none  e/c expand  / filter  "
                                        "s sort  d delete  ? help  q quit", cols))
        if not rows:
            out.append("")
            out.append("  Nothing to clean." if not self.model.filter else "  No item matches the filter.")
        for i in range(self.offset, min(len(rows), self.offset + h)):
            out.append(self.fmt_row(rows[i], cols, i == self.cursor))
        while len(out) < h + 2:
            out.append("")
        sel = self.model.selected()
        sel_txt = f" Selected {len(sel)} · {fmt.human(sum(i.size or 0 for i in sel))}"
        pos = f"{self.cursor + 1 if rows else 0}/{len(rows)}  sort:{self.model.sort}"
        if self.model.filter:
            pos = f"filter:'{self.model.filter}'  " + pos
        out.append(s.bold + self._fit2(sel_txt, pos + " ", cols))
        out.append(s.yellow + fmt.truncate(" " + self.message, cols) if self.message else "")
        self.term.draw(out)

    def _fit2(self, left: str, right: str, cols: int) -> str:
        room = cols - fmt.width(right)
        return fmt.pad(left, max(0, room)) + right

    def _box(self, state: str, selectable: bool = True) -> str:
        if not selectable:
            return " · "
        return {"all": "[x]", "some": "[-]", "none": "[ ]"}[state]

    def fmt_row(self, row, cols: int, cursor: bool) -> str:
        node, depth = row
        s = self.s
        if node.kind == "tier":
            its = self.model.visible_items(node)
            arrow = self.open_glyph if node.expanded else self.closed_glyph
            left = f" {arrow} {self._box(self.model.check(node), any(i.selectable for i in its))} {node.label}"
            right = f"{len(its)} items  {fmt.human(sum(i.size or 0 for i in its)):>10} "
            text = self._fit2(left, right, cols)
            style = s.bold + s.tier.get(node.tier, "")
        elif node.kind == "group":
            its = self.model.visible_items(node)
            arrow = self.open_glyph if (node.expanded or self.model.filter) else self.closed_glyph
            selbytes = sum(i.size or 0 for i in its if i.selected)
            left = f"   {arrow} {self._box(self.model.check(node), any(i.selectable for i in its))} {node.label} ({len(its)})"
            right = (f"sel {fmt.human(selbytes)}  " if selbytes else "") + f"{fmt.human(sum(i.size or 0 for i in its)):>10} "
            text = self._fit2(left, right, cols)
            style = s.bold
        else:
            it: Item = node.item
            box = self._box("all" if it.selected else "none", it.selectable)
            size = fmt.human(it.size, it.partial)
            tag = "" if it.selectable else "  view only"
            if it.action == "command":
                tag += "  runs " + it.command[0]
            prefix = f"       {box} {size:>10}  {fmt.age(it.newest):>5}  "
            room = cols - fmt.width(prefix) - fmt.width(tag) - 1
            path = fmt.tilde(it.path, self.home)
            text = prefix + fmt.truncate_middle(path, max(8, room)) + tag
            style = "" if it.selectable else s.dim
        text = fmt.pad(text, cols)
        if cursor:
            return s.rev + text + s.reset
        return style + text + s.reset

    # -- screens ------------------------------------------------------------------
    def _wait_screen(self, lines: list[str]) -> None:
        """Scrollable full-screen text; Esc/q/Enter returns."""
        top = 0
        while True:
            cols, rows = self.term.size()
            h = rows - 2
            top = max(0, min(top, max(0, len(lines) - h)))
            view = [fmt.truncate(x, cols) for x in lines[top: top + h]]
            while len(view) < h:
                view.append("")
            more = f"  lines {top + 1}-{min(len(lines), top + h)} of {len(lines)} · ↑↓ PgUp PgDn scroll · Enter/Esc back"
            self.term.draw(view + ["", self.s.dim + fmt.truncate(more, cols)])
            k = self.term.read_key(timeout=0.5)
            if k in ("q", "esc", "enter", "ctrl-c", "eof"):
                return
            if k in ("up", "k"):
                top -= 1
            elif k in ("down", "j"):
                top += 1
            elif k == "pgup":
                top -= h
            elif k == "pgdn":
                top += h
            elif k in ("home", "g"):
                top = 0
            elif k in ("end", "G"):
                top = len(lines)

    def info(self, it: Item) -> None:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(it.newest)) if it.newest else "unknown"
        lines = [
            self.s.bold + " Item details",
            "",
            f"  Path      {it.path}",
            f"  Tier      {it.tier.upper()}",
            f"  Group     {it.category}",
            f"  Rule      {it.rule_id}",
            f"  Size      {fmt.human(it.size, it.partial)}" + ("  (timed out: at least this much)" if it.partial else ""),
            f"  Newest    {when}",
            f"  Action    {'runs ' + ' '.join(it.command) if it.action == 'command' else 'delete'}",
            f"  Deletable {'yes' if it.deletable else 'no (view only)'}",
        ]
        if it.note:
            lines += ["", f"  Note      {it.note}"]
        self._wait_screen(lines)

    def help(self) -> None:
        self._wait_screen([
            self.s.bold + " Keys", "",
            "  ↑ ↓  j k          move               PgUp PgDn  g G   page / top / bottom",
            "  → l   ← h         open / close a group (← on an item jumps to its group)",
            "  Enter             open/close a group, details of an item (also i)",
            "  Space             select an item, or every item in a group or tier",
            "  a                 select every SAFE and PROJECT item (REVIEW stays as it is)",
            "  A                 select every deletable item, REVIEW included",
            "  n                 select nothing",
            "  e / c             expand / collapse all groups",
            "  /                 filter by text in path or group (Esc clears)",
            "  s                 sort items by size, path or age",
            "  d                 delete the selection: you see the full list, then type yes",
            "  r                 scan again",
            "  q                 quit",
            "", self.s.bold + " Tiers", "",
            "  SAFE     caches and logs that rebuild themselves",
            "  PROJECT  build output (node_modules, target, dist…) in projects idle for 7+ days",
            "  REVIEW   big data only you can judge; some rows are view only",
            "", "  Every guard runs again right before each delete. See README.md for all rules.",
        ])

    def filter_prompt(self) -> None:
        text = self.model.filter
        while True:
            self.model.filter = text
            rows = self.model.rows()
            self.cursor = 0
            self.message = f"Filter: {text}_   (Enter keeps, Esc clears)"
            self.render(rows)
            k = self.term.read_key(timeout=0.5)
            if k is None:
                continue
            if k == "enter":
                self.message = ""
                return
            if k in ("esc", "ctrl-c", "eof"):
                self.model.filter = ""
                self.message = ""
                return
            if k == "backspace":
                text = text[:-1]
            elif len(k) == 1 and k.isprintable():
                text += k

    def confirm(self, sel: list[Item]) -> bool:
        total = sum(i.size or 0 for i in sel)
        review = [i for i in sel if i.tier == "review"]
        cmds = [i for i in sel if i.action == "command"]
        head = [self.s.bold + f" Delete {_n(len(sel), 'item')} · {fmt.human(total)}"
                + ("   (DRY RUN: nothing will be removed)" if self.dry_run else "")]
        if review:
            head.append(self.s.red + f" ! {_n(len(review), 'REVIEW item')}: large data you may not get back")
        if cmds:
            head.append(self.s.yellow + f" ! {_n(len(cmds), 'item')} {'runs' if len(cmds) == 1 else 'run'} a command instead (e.g. {' '.join(cmds[0].command)})")
        head.append(" Items are deleted permanently, not moved to the Trash. Caches rebuild; REVIEW data may not.")
        head.append("")
        body = [f"  {i.tier[:4].upper():4} {fmt.human(i.size, i.partial):>10}  {fmt.tilde(i.path, self.home)}"
                for i in sorted(sel, key=lambda x: -(x.size or 0))]
        typed, top = "", 0
        while True:
            cols, rows = self.term.size()
            h = max(3, rows - len(head) - 3)
            top = max(0, min(top, max(0, len(body) - h)))
            view = [fmt.truncate(x, cols) for x in head]
            view += [fmt.truncate(x, cols) for x in body[top: top + h]]
            while len(view) < len(head) + h:
                view.append("")
            view.append(self.s.dim + f"  {top + 1}-{min(len(body), top + h)} of {len(body)} · ↑↓ PgUp PgDn scroll")
            view.append(self.s.bold + f" Type yes and press Enter to delete, Esc to cancel: {typed}_")
            self.term.draw(view)
            k = self.term.read_key(timeout=0.5)
            if k is None:
                continue
            if k in ("esc", "ctrl-c", "eof"):
                return False
            if k == "enter":
                return typed.strip().lower() == "yes"
            if k == "backspace":
                typed = typed[:-1]
            elif k == "up":
                top -= 1
            elif k == "down":
                top += 1
            elif k == "pgup":
                top -= h
            elif k == "pgdn":
                top += h
            elif len(k) == 1 and k.isprintable() and len(typed) < 10:
                typed += k

    def delete_flow(self) -> None:
        sel = self.model.selected()
        if not sel:
            self.message = "Nothing selected. Space selects an item or group, a selects all SAFE and PROJECT."
            return
        if self.deleter is None:
            self.message = "Deleting is not available here."
            return
        if not self.confirm(sel):
            self.message = "Cancelled. Nothing was removed."
            return

        def progress(n, total, it):
            cols, _ = self.term.size()
            self.term.draw([self.s.bold + f" {'Checking' if self.dry_run else 'Removing'} {n}/{total}",
                            "", fmt.truncate("  " + fmt.tilde(it.path, self.home), cols)])

        outcomes = self.deleter.run(sel, progress)
        removed = [o for o in outcomes if o.status == "removed"]
        would = [o for o in outcomes if o.status == "would-remove"]
        skipped = [o for o in outcomes if o.status == "skipped"]
        failed = [o for o in outcomes if o.status == "failed"]
        freed = sum(o.freed for o in removed + would)
        verb = "Would free" if self.dry_run else "Freed"
        summary = (f"{verb} {fmt.human(freed)} · {len(removed) + len(would)} done · "
                   f"{len(skipped)} kept · {len(failed)} failed")
        mark = {"removed": "removed", "would-remove": "would remove", "skipped": "kept", "failed": "FAILED"}
        lines = [self.s.bold + " " + summary, ""]
        for o in outcomes:
            msg = f"  ({o.message})" if o.message else ""
            lines.append(f"  {mark[o.status]:13} {fmt.human(o.item.size):>10}  {fmt.tilde(o.item.path, self.home)}{msg}")
        self._wait_screen(lines)
        self.model.remove({id(o.item) for o in removed})
        self.model.select_none()
        self.message = summary

    def do_rescan(self) -> None:
        def progress(msg):
            cols, _ = self.term.size()
            self.term.draw([self.s.bold + " Scanning…", "", fmt.truncate("  " + msg, cols)])
        self.result = self.rescan(progress)
        self.model.set_items(self.result.items)
        self.message = f"Scanned again: {len(self.result.items)} items"


def plain(s: str) -> str:
    return _ANSI.sub("", s)
