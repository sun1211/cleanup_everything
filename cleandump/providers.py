"""Providers: rules whose candidates need logic a data file cannot express.

Register with @provider("name"); a rule uses it with `provider = "name"`.
Signature: fn(rule, ctx) -> iterator of Item or Skip. The scanner still runs
every KEEP guard on what a provider yields.
"""

from __future__ import annotations

import os
import re

from . import pathmatch
from .model import Item, Skip
from .platforms import run
from .templates import try_expand

PROVIDERS: dict = {}


def provider(name: str):
    def deco(fn):
        PROVIDERS[name] = fn
        return fn
    return deco


# --------------------------------------------------------------------------
# Project build artifacts (the "purge" rules)
# --------------------------------------------------------------------------

def _git_env(env: dict) -> dict:
    return {k: v for k, v in env.items() if not k.startswith("GIT_")}


def _exists_any(base: str, names: list[str]) -> bool:
    import glob
    for n in names:
        if any(c in n for c in "*?["):
            if glob.glob(os.path.join(glob.escape(base), n)):
                return True
        elif os.path.lexists(os.path.join(base, n)):
            return True
    return False


def _nested_git(path: str, depth: int = 3) -> bool:
    stack = [(path, 0)]
    while stack:
        d, lvl = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.name == ".git":
                        return True
                    if lvl + 1 < depth and e.is_dir(follow_symlinks=False):
                        stack.append((e.path, lvl + 1))
        except OSError:
            continue
    return False


def _repo_of(start: str, home: str) -> str | None:
    d = start
    while d.startswith(home + os.sep):
        if os.path.lexists(os.path.join(d, ".git")):
            return d
        d = os.path.dirname(d)
    return None


def _in_cloud(path: str, markers: list[str], ci: bool) -> bool:
    comps = pathmatch.split(path)
    for m in markers:
        seg = pathmatch.split(m)
        n = len(seg)
        for i in range(len(comps) - n + 1):
            if all(pathmatch.match(seg[j], comps[i + j], ci) for j in range(n)):
                return True
    return False


@provider("projects")
def projects(rule, ctx):
    cfg = ctx.projects
    plat = ctx.plat
    targets = {n: t for n, t in cfg.targets.items() if t.enabled}
    if not targets:
        return
    roots, seen = [], set()
    for t in list(cfg.roots) + list(ctx.extra_roots):
        p = try_expand(t, plat.env, plat.home)
        if not p:
            continue
        p = os.path.abspath(p)
        try:
            st = os.lstat(p)
        except OSError:
            continue
        if plat.is_link(st) or not os.path.isdir(p):
            continue
        if (st.st_dev, st.st_ino) in seen:  # ~/Code and ~/code on a case-insensitive disk
            continue
        seen.add((st.st_dev, st.st_ino))
        reason = ctx.guards.lexical(p, rules_scope=False, allow_exact=True)
        if reason:
            yield Skip(p, f"project root refused: {reason}", rule.id)
            continue
        if _in_cloud(p, cfg.cloud_markers, plat.case_insensitive):
            yield Skip(p, "project root is cloud-synced", rule.id)
            continue
        roots.append(p)
    if not roots:
        return

    cwds: list[str] | None = plat.project_cwds() if plat.cwd_probe else []
    git_ok = plat.tool_usable("git")
    prune = set(cfg.prune)
    for root in roots:
        ctx.progress(f"projects in {root}")
        base_depth = len(pathmatch.split(root))
        for dirpath, dirnames, _files in os.walk(root, topdown=True, followlinks=False):
            depth = len(pathmatch.split(dirpath)) - base_depth
            keep = []
            for d in sorted(dirnames):
                full = os.path.join(dirpath, d)
                if d in prune or os.path.islink(full):
                    continue
                if d in targets:
                    yield _artifact(full, targets[d], root, rule, ctx, cwds, git_ok)
                    continue
                if _in_cloud(full, cfg.cloud_markers, plat.case_insensitive):
                    continue
                if depth + 1 < cfg.max_depth:
                    keep.append(d)
            dirnames[:] = keep


def _artifact(a, t, root, rule, ctx, cwds, git_ok):
    cfg, plat = ctx.projects, ctx.plat
    parent = os.path.dirname(a)
    if t.inside_any and not _exists_any(a, t.inside_any):
        return Skip(a, f"no {' / '.join(t.inside_any)} inside", rule.id)
    if t.sibling_any:
        if not _exists_any(parent, t.sibling_any):
            return Skip(a, f"no {' / '.join(t.sibling_any)} beside it", rule.id)
    elif not t.self_evident and not t.inside_any and not _exists_any(parent, cfg.indicators):
        return Skip(a, "no project file beside it", rule.id)
    if _nested_git(a):
        return Skip(a, "holds a nested git repository", rule.id)
    repo = _repo_of(parent, plat.home)
    if repo:
        if not git_ok:
            return Skip(a, "inside a git repository and git is unavailable", rule.id)
        rc, out = run(["git", "-c", "core.fsmonitor=false", "-C", repo, "ls-files", "-z", "--",
                       os.path.relpath(a, repo)], timeout=15, env=_git_env(plat.env))
        if rc != 0:
            return Skip(a, "git could not answer", rule.id)
        if out.strip("\0"):
            return Skip(a, "holds git-tracked files", rule.id)
    project = repo or parent
    if cwds is None:
        return Skip(a, "could not list working folders of running processes", rule.id)
    kp = plat.key(project)
    for c in cwds:
        kc = plat.key(c)
        if kc == kp or kc.startswith(kp + os.sep):
            return Skip(a, "a running process works in this project", rule.id)
    return Item(
        path=a, rule_id=rule.id, tier=rule.tier, category=f"{rule.category}: {t.name}", label=t.name,
        kind="dir", rules_scope=False, root=root, min_age_days=cfg.min_age_days,
        age_paths=[os.path.normpath(os.path.join(a, x)) for x in t.age_from], note=t.note or rule.note,
    )


# --------------------------------------------------------------------------
# macOS: simulators Xcode marks unavailable
# --------------------------------------------------------------------------

@provider("mac-unavailable-simulators")
def mac_unavailable_simulators(rule, ctx):
    rc, out = run(["xcrun", "simctl", "list", "devices", "unavailable"], timeout=30)
    if rc != 0:
        return
    devroot = os.path.join(ctx.plat.home, "Library", "Developer", "CoreSimulator", "Devices")
    for udid in sorted(set(re.findall(r"\(([0-9A-F]{8}-[0-9A-F-]{27})\)", out))):
        p = os.path.join(devroot, udid)
        if os.path.isdir(p):
            yield Item(path=p, rule_id=rule.id, tier=rule.tier, category=rule.category, label=rule.display,
                       kind="dir", action="command", command=["xcrun", "simctl", "delete", udid],
                       root=devroot, note=rule.note)
