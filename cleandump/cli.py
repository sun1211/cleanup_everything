"""Command line entry point."""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__, report
from .deleter import Deleter
from .guards import Guards
from .model import TIERS
from .platforms import REGISTRY, detect
from .providers import PROVIDERS
from .rules import builtin_rules_dir, load
from .scanner import Context, scan
from .selectors import SELECTORS


def _rule_dirs(plat, extra: list[str], user: bool) -> list[str]:
    dirs = [builtin_rules_dir()]
    if user:
        dirs.append(os.path.join(plat.config_dir(), "rules"))
    dirs.extend(extra)
    return dirs


def _whitelist(plat, user: bool) -> list[str]:
    if not user:
        return []
    f = os.path.join(plat.config_dir(), "whitelist.txt")
    try:
        with open(f, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        return []
    except OSError as e:
        raise SystemExit(f"cannot read whitelist {f}: {e.strerror} (refusing to scan without it)")
    out = []
    for line in lines:
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(line.rstrip("/\\"))
    return out


class Progress:
    def __init__(self, enabled: bool):
        self.enabled = enabled

    def __call__(self, msg: str) -> None:
        if self.enabled:
            sys.stderr.write("\r\x1b[K  scanning: " + msg[:100])
            sys.stderr.flush()

    def done(self) -> None:
        if self.enabled:
            sys.stderr.write("\r\x1b[K")
            sys.stderr.flush()


def cmd_scan(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="clean_dump", description="Find rebuildable junk and pick what to delete.")
    ap.add_argument("--report", action="store_true", help="print the full list and exit (default when not a terminal)")
    ap.add_argument("--json", action="store_true", help="print JSON and exit")
    ap.add_argument("--dry-run", action="store_true", help="the delete step only shows what would be removed")
    ap.add_argument("--projects", action="append", default=[], metavar="DIR", help="extra project root (repeatable)")
    ap.add_argument("--no-projects", action="store_true", help="skip the project artifact scan")
    ap.add_argument("--tier", default=",".join(TIERS), help="tiers to scan, e.g. safe,project")
    ap.add_argument("--only", action="append", default=[], metavar="RULE_ID", help="run only these rules")
    ap.add_argument("--rules-dir", action="append", default=[], metavar="DIR", help="extra rules folder")
    ap.add_argument("--no-user-rules", action="store_true", help="ignore your rules folder and whitelist")
    ap.add_argument("--size-timeout", type=float, default=30.0, help="seconds to size one item (default 30)")
    ap.add_argument("-v", "--verbose", action="store_true", help="report: also list every kept path")
    ap.add_argument("--version", action="version", version=f"clean_dump {__version__}")
    a = ap.parse_args(argv)

    if os.name != "nt" and os.geteuid() == 0:
        print("Run clean_dump as your own user, not root.", file=sys.stderr)
        return 1
    plat = detect()
    user = not a.no_user_rules
    rs = load(_rule_dirs(plat, a.rules_dir, user), set(SELECTORS), set(PROVIDERS))
    eff = rs.effective(plat)
    guards = Guards(plat, eff.protect, eff.protect_rules, _whitelist(plat, user),
                    self_paths=[plat.config_dir(), plat.state_dir()])
    tiers = [t.strip() for t in a.tier.split(",") if t.strip() in TIERS]
    if a.no_projects:
        eff.rules = [r for r in eff.rules if r.provider != "projects"]

    interactive = not (a.report or a.json) and sys.stdin.isatty() and sys.stdout.isatty()
    progress = Progress(sys.stderr.isatty() and not a.json)

    def do_scan(cb=None):
        ctx = Context(plat, eff, guards, extra_roots=[os.path.abspath(p) for p in a.projects], only=a.only,
                      tiers=tiers, progress=cb or progress, size_timeout=a.size_timeout)
        ctx.issues.extend(rs.issues)
        return scan(ctx)

    result = do_scan()
    progress.done()

    if a.json:
        print(report.as_json(result))
        return 0
    if not interactive:
        print(report.text(result, verbose=a.verbose, color=sys.stdout.isatty() and not os.environ.get("NO_COLOR")))
        return 0

    from .term import Terminal
    from .tui import App
    deleter = Deleter(plat, guards, os.path.join(plat.state_dir(), "deletions.log"), dry_run=a.dry_run)
    with Terminal() as term:
        App(result, term, deleter=deleter, rescan=do_scan, dry_run=a.dry_run).run()
    return 0


def cmd_rules(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="clean_dump rules", description="List or check rules.")
    ap.add_argument("--platform", help=f"list for another platform ({', '.join(REGISTRY)}, or any name)")
    ap.add_argument("--check", action="store_true", help="validate every rule file; exit 1 on problems")
    ap.add_argument("--markdown", action="store_true", help="print a Markdown table")
    ap.add_argument("--rules-dir", action="append", default=[], metavar="DIR")
    ap.add_argument("--no-user-rules", action="store_true")
    a = ap.parse_args(argv)
    here = detect()
    plat = detect(name=a.platform) if a.platform else here
    rs = load(_rule_dirs(here, a.rules_dir, not a.no_user_rules), set(SELECTORS), set(PROVIDERS))
    if a.check:
        for p in list(REGISTRY) + ["freebsd"]:
            rs.effective(detect(name=p))  # merges [projects] too, so its issues surface
        issues = list(dict.fromkeys(rs.issues))
        for i in issues:
            print(i)
        n = sum(len(f.rules) for f in rs.files)
        print(f"{len(rs.files)} files, {n} rules, {len(issues)} problems")
        return 1 if issues else 0
    eff = rs.effective(plat)
    print(report.rules_table(eff.rules, markdown=a.markdown))
    if not a.markdown:
        print(f"\n{len(eff.rules)} rules for {plat.name}")
    return 0


def cmd_paths(argv: list[str]) -> int:
    plat = detect()
    print(f"platform      {plat.name}")
    print(f"built-in      {builtin_rules_dir()}")
    print(f"your rules    {os.path.join(plat.config_dir(), 'rules')}")
    print(f"whitelist     {os.path.join(plat.config_dir(), 'whitelist.txt')}")
    print(f"deletion log  {os.path.join(plat.state_dir(), 'deletions.log')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = "scan"
    if argv and argv[0] in ("scan", "rules", "paths"):
        cmd = argv.pop(0)
    try:
        if cmd == "rules":
            return cmd_rules(argv)
        if cmd == "paths":
            return cmd_paths(argv)
        return cmd_scan(argv)
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
