"""Terminal UI and deleter tests. No test here removes a file: the UI tests
use a recording fake deleter, and the deleter tests run in dry-run mode or
exercise refusals, then check the files are still there."""

import os
import unittest

from helpers import FakePlatform, make_home, touch

from cleandump.deleter import Deleter
from cleandump.guards import Guards
from cleandump.model import Item, ScanResult
from cleandump.rules import Protect
from cleandump.term import FakeTerminal
from cleandump.tui import App, plain


def items(n_per_group=3):
    out = []
    for g in range(3):
        for i in range(n_per_group):
            out.append(Item(path=f"/home/u/cache{g}/item{i}", rule_id="r", tier="safe",
                            category=f"Group {g}", size=(i + 1) * 1024 * 1024))
    out.append(Item(path="/home/u/big", rule_id="rv", tier="review", category="Stores", size=5 * 1024**3))
    out.append(Item(path="/home/u/models", rule_id="m", tier="review", category="Models", size=1024**3,
                    deletable=False))
    return out


class FakeDeleter:
    def __init__(self):
        self.calls = []

    def run(self, its, progress=None):
        from cleandump.deleter import Outcome
        self.calls.append(list(its))
        return [Outcome(i, "would-remove", i.size or 0) for i in its]


def app_with(keys, its=None, cols=90, rows=24):
    res = ScanResult("testos", "/home/u", its if its is not None else items(), [], [])
    term = FakeTerminal(keys, cols, rows)
    deleter = FakeDeleter()
    app = App(res, term, deleter=deleter, color=False)
    app.run()
    return app, term, deleter


class TuiTest(unittest.TestCase):
    def test_every_line_fits_the_width(self):
        _, term, _ = app_with(["e", "down", "down", "q"], items(40), cols=60, rows=15)
        for frame in term.frames:
            for line in frame:
                self.assertLessEqual(len(plain(line)), 60, line)

    def test_large_groups_start_collapsed_and_expand_shows_all(self):
        app, term, _ = app_with(["q"], items(40))
        text = "\n".join(plain(x) for x in term.frames[-1])
        self.assertNotIn("item39", text)
        app, _, _ = app_with(["e", "q"], items(40))
        paths = [n.item.path for n, _ in app.model.rows() if n.kind == "item"]
        self.assertEqual(len(paths), 122)  # every item reachable, none cut off

    def test_select_all_skips_review_and_view_only(self):
        app, _, _ = app_with(["a", "q"])
        sel = app.model.selected()
        self.assertEqual(len(sel), 9)
        self.assertTrue(all(i.tier == "safe" for i in sel))
        app, _, _ = app_with(["A", "q"])
        self.assertEqual(len(app.model.selected()), 10)  # view-only item never selectable

    def test_space_on_group_toggles_its_items(self):
        # rows: tier(0) group(1) ...
        app, _, _ = app_with(["down", " ", "q"])
        self.assertEqual(len(app.model.selected()), 3)
        app, _, _ = app_with(["down", " ", " ", "q"])
        self.assertEqual(app.model.selected(), [])

    def test_filter_narrows_rows(self):
        app, _, _ = app_with(["/", "i", "t", "e", "m", "2", "enter", "q"])
        paths = [n.item.path for n, _ in app.model.rows() if n.kind == "item"]
        self.assertEqual(len(paths), 3)
        self.assertTrue(all(p.endswith("item2") for p in paths))

    def test_delete_needs_typed_yes(self):
        _, _, d = app_with(["a", "d", "esc", "q"])
        self.assertEqual(d.calls, [])
        _, _, d = app_with(["a", "d", "n", "o", "enter", "q"])
        self.assertEqual(d.calls, [])
        app, _, d = app_with(["a", "d", "y", "e", "s", "enter", "enter", "q"])
        self.assertEqual(len(d.calls), 1)
        self.assertEqual(len(d.calls[0]), 9)

    def test_nothing_selected_never_calls_deleter(self):
        app, _, d = app_with(["d", "q"])
        self.assertEqual(d.calls, [])
        self.assertIn("Nothing selected", app.message)


class DeleterDryRunTest(unittest.TestCase):
    def setUp(self):
        self.home = make_home(self)
        self.plat = FakePlatform(self.home)
        self.guards = Guards(self.plat, Protect(trees=["~/keep"]), Protect(), [])

    def item(self, rel, **kw):
        p = os.path.join(self.home, rel)
        st = os.lstat(p)
        return Item(path=p, rule_id="t", tier="safe", category="T", identity=(st.st_dev, st.st_ino),
                    dev=st.st_dev, size=st.st_size, **kw)

    def test_dry_run_removes_nothing(self):
        touch(os.path.join(self.home, "c/a/f"))
        it = self.item("c/a")
        out = Deleter(self.plat, self.guards, None, dry_run=True).run([it])
        self.assertEqual(out[0].status, "would-remove")
        self.assertTrue(os.path.exists(os.path.join(self.home, "c/a/f")))

    def test_refusals_before_any_removal(self):
        touch(os.path.join(self.home, "keep/x"))
        touch(os.path.join(self.home, "c/b/f"))
        touch(os.path.join(self.home, "c/r/f"))
        protected = self.item("keep/x")
        changed = self.item("c/b")
        changed.identity = (changed.identity[0], changed.identity[1] + 999999)
        running = self.item("c/r", owners=["busyapp"])
        view_only = self.item("c/r", deletable=False)
        plat = FakePlatform(self.home, running=["busyapp"])
        out = Deleter(plat, self.guards, None, dry_run=True).run([protected, changed, running, view_only])
        self.assertEqual([o.status for o in out], ["skipped"] * 4)
        self.assertEqual([o.message for o in out],
                         ["protected", "changed since the scan", "busyapp is running", "review-only item"])
        for rel in ("keep/x", "c/b/f", "c/r/f"):
            self.assertTrue(os.path.exists(os.path.join(self.home, rel)))


if __name__ == "__main__":
    unittest.main()
