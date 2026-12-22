import os
import unittest

from helpers import FakePlatform, make_home, write_rules

from cleandump import pathmatch
from cleandump.platforms import detect
from cleandump.providers import PROVIDERS
from cleandump.rules import builtin_rules_dir, load
from cleandump.selectors import SELECTORS


class PathMatchTest(unittest.TestCase):
    def test_star_never_crosses_a_separator(self):
        self.assertTrue(pathmatch.match("/a/*/c", "/a/b/c"))
        self.assertFalse(pathmatch.match("/a/*", "/a/b/c"))
        self.assertTrue(pathmatch.match("/a/**/c", "/a/c"))
        self.assertTrue(pathmatch.match("/a/**/c", "/a/x/y/c"))

    def test_covers_matches_below_and_above(self):
        pat = "/Users/*/Library/Caches/com.example.app"
        self.assertTrue(pathmatch.covers(pat, "/Users/me/Library/Caches/com.example.app/x"))
        self.assertTrue(pathmatch.covers(pat, "/Users/me/Library"))  # deleting it would delete the match
        self.assertFalse(pathmatch.covers(pat, "/Users/me/Library/Caches/com.example.app-other"))
        self.assertFalse(pathmatch.covers("*", "/Users/me"))

    def test_case_insensitive_only_when_asked(self):
        self.assertTrue(pathmatch.match("/a/Code", "/a/code", ci=True))
        self.assertFalse(pathmatch.match("/a/Code", "/a/code", ci=False))


class BuiltinRulesTest(unittest.TestCase):
    def test_every_builtin_file_is_valid_for_every_platform(self):
        rs = load([builtin_rules_dir()], set(SELECTORS), set(PROVIDERS))
        for name in ("macos", "linux", "windows", "freebsd"):
            eff = rs.effective(detect(name=name))
            self.assertTrue(eff.rules, name)
        self.assertEqual(rs.issues, [])

    def test_rules_only_apply_to_their_platform(self):
        rs = load([builtin_rules_dir()], set(SELECTORS), set(PROVIDERS))
        mac = {r.id for r in rs.effective(detect(name="macos")).rules}
        win = {r.id for r in rs.effective(detect(name="windows")).rules}
        self.assertIn("mac.user-caches", mac)
        self.assertNotIn("mac.user-caches", win)
        self.assertIn("win.temp-files", win)
        self.assertIn("posix.npm-cache", mac)
        self.assertNotIn("posix.npm-cache", win)
        self.assertIn("common.project-artifacts", win)


class RuleLoadingTest(unittest.TestCase):
    def setUp(self):
        self.home = make_home(self)
        self.dir = os.path.join(self.home, "rules")

    def load(self):
        return load([self.dir], set(SELECTORS), set(PROVIDERS))

    def test_a_broken_rule_disables_only_itself(self):
        write_rules(self.dir, "a.toml", """
            [[rule]]
            id = "good"
            tier = "safe"
            category = "X"
            root = "~/x"

            [[rule]]
            id = "bad"
            tier = "safe"
            category = "X"
            root = "~/y"
            rooot = "typo"
        """)
        rs = self.load()
        ids = [r.id for f in rs.files for r in f.rules]
        self.assertEqual(ids, ["good"])
        self.assertTrue(any("rooot" in i for i in rs.issues))

    def test_unknown_selector_and_provider_are_reported(self):
        write_rules(self.dir, "a.toml", """
            [[rule]]
            id = "s"
            tier = "safe"
            category = "X"
            root = "~/x"
            select = "nope"

            [[rule]]
            id = "p"
            tier = "safe"
            category = "X"
            provider = "nope"
        """)
        rs = self.load()
        self.assertEqual([r.id for f in rs.files for r in f.rules], [])
        self.assertEqual(len(rs.issues), 2)

    def test_newer_schema_skips_the_file_only(self):
        write_rules(self.dir, "a.toml", 'schema = 99\n[[rule]]\nid="a"\ntier="safe"\ncategory="X"\nroot="~/a"\n')
        write_rules(self.dir, "b.toml", '[[rule]]\nid="b"\ntier="safe"\ncategory="X"\nroot="~/b"\n')
        rs = self.load()
        self.assertEqual([r.id for f in rs.files for r in f.rules], ["b"])

    def test_matrix_expands_one_rule_per_entry(self):
        write_rules(self.dir, "a.toml", """
            [[rule]]
            id = "m-{k}"
            tier = "safe"
            category = "X"
            root = "~/{k}"
            matrix = [{ k = "one" }, { k = "two" }]
        """)
        rs = self.load()
        rules = rs.files[0].rules
        self.assertEqual([r.id for r in rules], ["m-one", "m-two"])
        self.assertEqual(rules[1].root, ["~/two"])

    def test_later_file_overrides_and_disable_removes(self):
        write_rules(self.dir, "common.toml", '[[rule]]\nid="a"\ntier="safe"\ncategory="Old"\nroot="~/a"\n'
                                             '[[rule]]\nid="b"\ntier="safe"\ncategory="X"\nroot="~/b"\n')
        write_rules(self.dir, "zz-user.toml", 'disable = ["b"]\n'
                                              '[[rule]]\nid="a"\ntier="safe"\ncategory="New"\nroot="~/a"\n')
        eff = self.load().effective(FakePlatform(self.home))
        self.assertEqual([(r.id, r.category) for r in eff.rules], [("a", "New")])

    def test_platform_filter(self):
        write_rules(self.dir, "a.toml", 'platforms = ["linux"]\n[[rule]]\nid="l"\ntier="safe"\ncategory="X"\nroot="~/a"\n'
                                        '[[rule]]\nid="w"\ntier="safe"\ncategory="X"\nroot="~/a"\nplatforms=["windows"]\n')
        rs = self.load()
        self.assertEqual([r.id for r in rs.effective(detect(name="linux")).rules], ["l"])
        self.assertEqual([r.id for r in rs.effective(detect(name="windows")).rules], ["w"])
        self.assertEqual(rs.effective(detect(name="macos")).rules, [])


if __name__ == "__main__":
    unittest.main()
