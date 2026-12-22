import os
import subprocess
import unittest

from helpers import FakePlatform, make_home, run_scan, symlink_or_skip, touch, under, write_rules

from cleandump.guards import Guards
from cleandump.rules import Protect


class GuardsTest(unittest.TestCase):
    def setUp(self):
        self.home = make_home(self)
        self.plat = FakePlatform(self.home)
        prot = Protect(trees=["~/.ssh", "~/keep"], exact=["~/.cache"], segments=[".git"], keywords=["1password"])
        rules_only = Protect(segments=["Cookies"])
        self.g = Guards(self.plat, prot, rules_only, ["~/mine/*/precious"])

    def why(self, rel, **kw):
        return self.g.lexical(under(self.home, rel) if rel else self.home, **kw)

    def test_home_and_outside(self):
        self.assertEqual(self.why(""), "home folder")
        self.assertEqual(self.g.lexical(os.path.abspath(os.path.join(os.sep, "etc", "passwd"))), "outside home")
        self.assertEqual(self.g.lexical(self.home + "/a/../b"), "unnormalized path")

    def test_protect_lists(self):
        self.assertEqual(self.why(".ssh/id_rsa"), "protected")
        self.assertEqual(self.why(".cache"), "protected folder")
        self.assertIsNone(self.why(".cache", allow_exact=True))
        self.assertIsNone(self.why(".cache/pip"))
        self.assertTrue(self.why("p/.git/objects").startswith("protected"))
        self.assertTrue(self.why("x/1Password/y").startswith("protected"))

    def test_rules_only_segments_skip_project_artifacts(self):
        self.assertTrue(self.why("b/Default/Cookies").startswith("protected"))
        self.assertIsNone(self.why("proj/node_modules/cookies", rules_scope=False))

    def test_whitelist_protects_below_and_above(self):
        self.assertEqual(self.why("mine/a/precious/x"), "whitelisted")
        self.assertEqual(self.why("mine"), "whitelisted")
        self.assertIsNone(self.why("mine/a/other"))

    def test_links(self):
        real = os.path.join(self.home, "real")
        touch(os.path.join(real, "f"))
        symlink_or_skip(self, real, os.path.join(self.home, "link"))
        self.assertEqual(self.g.link_reason(os.path.join(self.home, "link")), "is a link")
        self.assertEqual(self.g.link_reason(os.path.join(self.home, "link", "f")), "a folder above is a link")
        self.assertIsNone(self.g.link_reason(os.path.join(real, "f")))


class ScannerTest(unittest.TestCase):
    def setUp(self):
        self.home = make_home(self)
        self.rules = os.path.join(self.home, "rules")

    def h(self, rel):
        return under(self.home, rel)

    def test_children_exclude_owner_and_link(self):
        touch(self.h("C/app.one/blob"), 8192)
        touch(self.h("C/app.two/blob"), 8192)
        touch(self.h("C/Keep/blob"))
        touch(self.h("C/runner/blob"))
        symlink_or_skip(self, self.h("C/app.one"), self.h("C/alias"))
        write_rules(self.rules, "r.toml", """
            [[rule]]
            id = "c"
            tier = "safe"
            category = "Caches"
            root = "~/C"
            exclude = ["Keep"]
            owner_from_name = true
        """)
        plat = FakePlatform(self.home, running=["runner"])
        res, _, _ = run_scan(plat, self.rules)
        got = sorted(os.path.basename(i.path) for i in res.items)
        self.assertEqual(got, ["app.one", "app.two"])
        reasons = {os.path.basename(s.path): s.reason for s in res.skips}
        self.assertEqual(reasons["Keep"], "excluded by rule (not a cache)")
        self.assertEqual(reasons["runner"], "runner is running")
        self.assertEqual(reasons["alias"], "is a link")
        self.assertTrue(all(i.size and i.size > 0 for i in res.items))

    def test_rule_owner_running_keeps_everything(self):
        touch(self.h("T/x/blob"))
        write_rules(self.rules, "r.toml", '[[rule]]\nid="t"\ntier="safe"\ncategory="X"\nroot="~/T"\nowners=["tool"]\n')
        res, _, _ = run_scan(FakePlatform(self.home, running=["tool"]), self.rules)
        self.assertEqual(res.items, [])
        self.assertEqual(res.skips[0].reason, "tool is running")

    def test_files_min_age_and_include(self):
        touch(self.h("L/old.log"), age_days=30)
        touch(self.h("L/new.log"))
        touch(self.h("L/sub/older.log"), age_days=40)
        touch(self.h("L/keep.txt"), age_days=40)
        write_rules(self.rules, "r.toml", """
            [[rule]]
            id = "l"
            tier = "safe"
            category = "Logs"
            root = "~/L"
            select = "files"
            include = ["*.log"]
            min_age_days = 7
        """)
        res, _, _ = run_scan(FakePlatform(self.home), self.rules)
        self.assertEqual(sorted(os.path.basename(i.path) for i in res.items), ["old.log", "older.log"])

    def test_glob_and_nested_items_counted_once(self):
        touch(self.h("B/Default/Code Cache/js/a"))
        touch(self.h("B/Profile 1/GPUCache/b"))
        touch(self.h("B/Default/Cookies"))
        write_rules(self.rules, "r.toml", """
            [[rule]]
            id = "g"
            tier = "safe"
            category = "Browser"
            root = "~/B"
            select = "glob"
            patterns = ["*/Code Cache", "*/GPUCache", "*/Code Cache/js"]
        """)
        res, _, _ = run_scan(FakePlatform(self.home), self.rules)
        self.assertEqual(sorted(os.path.relpath(i.path, self.h("B")) for i in res.items),
                         ["Default/Code Cache", "Profile 1/GPUCache"])
        self.assertIn("inside another listed item", {s.reason for s in res.skips})

    def test_view_only_review_lists_protected_store(self):
        touch(self.h(".models/big"), 300 * 1024)
        write_rules(self.rules, "r.toml", """
            [protect]
            trees = ["~/.models"]

            [[rule]]
            id = "m"
            tier = "review"
            category = "Models"
            root = "~/.models"
            select = "self"
            deletable = false
        """)
        res, _, _ = run_scan(FakePlatform(self.home), self.rules)
        self.assertEqual(len(res.items), 1)
        self.assertFalse(res.items[0].deletable)

    def test_project_artifacts(self):
        old = 30
        touch(self.h("dev/app/package.json"))
        touch(self.h("dev/app/node_modules/x/index.js"), age_days=old)
        touch(self.h("dev/app/node_modules/.package-lock.json"), age_days=old)
        os.utime(self.h("dev/app/node_modules"), (0, 0))
        touch(self.h("dev/fresh/package.json"))
        touch(self.h("dev/fresh/node_modules/.package-lock.json"))
        touch(self.h("dev/nopkg/node_modules/y.js"), age_days=old)
        touch(self.h("dev/busy/Cargo.toml"))
        touch(self.h("dev/busy/target/debug/bin"), age_days=old)
        touch(self.h("dev/py/__pycache__/m.pyc"), age_days=old)
        write_rules(self.rules, "r.toml", """
            [[rule]]
            id = "p"
            tier = "project"
            category = "Project artifacts"
            provider = "projects"

            [projects]
            roots = ["~/dev"]
            indicators = ["package.json", "Cargo.toml"]

            [[projects.target]]
            name = "node_modules"
            sibling_any = ["package.json"]
            age_from = [".package-lock.json"]

            [[projects.target]]
            name = "target"

            [[projects.target]]
            name = "__pycache__"
            self_evident = true
        """)
        plat = FakePlatform(self.home, cwds=[self.h("dev/busy")])
        res, _, _ = run_scan(plat, self.rules)
        got = sorted(os.path.relpath(i.path, self.h("dev")) for i in res.items)
        self.assertEqual(got, [os.path.join("app", "node_modules"), os.path.join("py", "__pycache__")])
        reasons = {os.path.relpath(s.path, self.h("dev")): s.reason for s in res.skips}
        self.assertEqual(reasons[os.path.join("fresh", "node_modules")], "used in the last 7 days")
        self.assertEqual(reasons[os.path.join("nopkg", "node_modules")], "no package.json beside it")
        self.assertEqual(reasons[os.path.join("busy", "target")], "a running process works in this project")

    @unittest.skipUnless(subprocess.run(["git", "--version"], capture_output=True).returncode == 0, "git missing")
    def test_project_artifact_with_tracked_files_is_kept(self):
        touch(self.h("dev/repo/package.json"))
        touch(self.h("dev/repo/dist/app.js"), age_days=30)
        subprocess.run(["git", "init", "-q", self.h("dev/repo")], check=True)
        subprocess.run(["git", "-C", self.h("dev/repo"), "add", "dist/app.js"], check=True)
        write_rules(self.rules, "r.toml", """
            [[rule]]
            id = "p"
            tier = "project"
            category = "Project artifacts"
            provider = "projects"

            [projects]
            roots = ["~/dev"]
            indicators = ["package.json"]

            [[projects.target]]
            name = "dist"
        """)
        res, _, _ = run_scan(FakePlatform(self.home), self.rules)
        self.assertEqual(res.items, [])
        self.assertIn("holds git-tracked files", {s.reason for s in res.skips})


if __name__ == "__main__":
    unittest.main()
