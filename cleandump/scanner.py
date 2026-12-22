"""Run every applicable rule and turn its matches into measured candidates."""

from __future__ import annotations

import glob
import os
import stat
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import owners as owners_mod
from . import pathmatch
from .guards import Guards, has_socket
from .model import TIERS, Item, ScanResult, Skip
from .platforms import run
from .providers import PROVIDERS
from .rules import Effective, Rule
from .selectors import SELECTORS
from .sizing import measure
from .templates import try_expand

MB = 1024 * 1024


class Context:
    def __init__(self, plat, eff: Effective, guards: Guards, *, extra_roots=(), only=(), tiers=TIERS,
                 progress=None, size_timeout: float = 30.0, workers: int = 8):
        self.plat = plat
        self.eff = eff
        self.rules = eff.rules
        self.projects = eff.projects
        self.guards = guards
        self.extra_roots = list(extra_roots)
        self.only = set(only)
        self.tiers = set(tiers)
        self.progress = progress or (lambda msg: None)
        self.size_timeout = size_timeout
        self.workers = workers
        self.issues: list[str] = []
        self.running = None

    def issue(self, msg: str) -> None:
        self.issues.append(msg)

    def expand(self, template: str) -> str | None:
        return try_expand(template, self.plat.env, self.plat.home)


def scan(ctx: Context) -> ScanResult:
    t0 = time.monotonic()
    ctx.running = ctx.plat.snapshot()
    if not ctx.running.ok:
        ctx.issue("process list unreadable: every owner-guarded item is kept")
    items: list[Item] = []
    skips: list[Skip] = []
    for rule in ctx.rules:
        if ctx.only and rule.id not in ctx.only:
            continue
        if rule.tier not in ctx.tiers or not rule.enabled:
            continue
        if rule.requires and not all(ctx.plat.tool_usable(t) for t in rule.requires):
            continue
        if rule.requires_ok and run(rule.requires_ok, timeout=10)[0] != 0:
            continue
        ctx.progress(f"rule {rule.id}")
        try:
            _scan_rule(rule, ctx, items, skips)
        except Exception as e:  # one broken rule never stops the scan
            ctx.issue(f"{rule.id}: {type(e).__name__}: {e}")
    _measure(items, ctx)
    final = _filter(items, skips, ctx)
    final = _drop_nested(final, skips, ctx)
    for n, it in enumerate(final, 1):
        it.id = n
    return ScanResult(ctx.plat.name, ctx.plat.home, final, skips, ctx.issues, time.monotonic() - t0)


def _roots(rule: Rule, ctx: Context) -> list[str]:
    out: list[str] = []
    for t in rule.root:
        p = ctx.expand(t)
        if not p:
            continue
        if any(c in p for c in "*?["):
            out.extend(os.path.normpath(x) for x in sorted(glob.glob(p)))
        elif os.path.lexists(p):
            out.append(p)
    return list(dict.fromkeys(out))


def _rule_owners(rule: Rule, ctx: Context) -> list[str]:
    specs = []
    for o in rule.owners:
        if o.startswith("lock:"):
            p = ctx.expand(o[5:])
            if p:
                specs.append("lock:" + p)
        else:
            specs.append(o)
    return specs


def _scan_rule(rule: Rule, ctx: Context, items: list[Item], skips: list[Skip]) -> None:
    owner_specs = _rule_owners(rule, ctx)
    running, who = owners_mod.state(owner_specs, ctx.running, ctx.plat)
    owner_reason = f"{who} is running" if running else f"could not tell whether {who} runs"

    if rule.provider:
        if running is not False:
            skips.append(Skip(rule.display, owner_reason, rule.id))
            return
        for obj in PROVIDERS[rule.provider](rule, ctx):
            if isinstance(obj, Skip):
                skips.append(obj)
            else:
                obj.owners = owner_specs + obj.owners
                _accept(obj, ctx, items, skips)
        return

    if rule.action == "command" and not rule.root:
        if running is not False:
            skips.append(Skip(rule.display, owner_reason, rule.id))
            return
        items.append(Item(path=f"(runs: {' '.join(rule.command)})", rule_id=rule.id, tier=rule.tier,
                          category=rule.category, label=rule.display, kind="command", action="command",
                          command=list(rule.command), owners=owner_specs, note=rule.note,
                          deletable=rule.deletable))
        return

    for root in _roots(rule, ctx):
        if running is not False:
            skips.append(Skip(root, owner_reason, rule.id))
            continue
        try:
            root_st = os.lstat(root)
        except OSError:
            continue
        if rule.deletable:
            reason = ctx.guards.check(root, allow_exact=rule.select != "self", st=root_st)
            if reason:
                skips.append(Skip(root, reason, rule.id))
                continue
        elif ctx.plat.is_link(root_st):
            continue
        if rule.select != "self" and not stat.S_ISDIR(root_st.st_mode):
            continue
        for p in SELECTORS[rule.select](rule, root, ctx):
            if rule.exclude and p != root:
                rel = os.path.relpath(p, root)
                if pathmatch.match_any(rule.exclude, rel, ctx.plat.case_insensitive):
                    skips.append(Skip(p, "excluded by rule (not a cache)", rule.id))
                    continue
            _consider(p, rule, root, root_st, owner_specs, ctx, items, skips)


def _consider(p, rule, root, root_st, owner_specs, ctx, items, skips) -> None:
    try:
        st = os.lstat(p)
    except OSError:
        return
    if rule.deletable:
        reason = ctx.guards.check(p, st=st)
        if reason:
            skips.append(Skip(p, reason, rule.id))
            return
        if not ctx.plat.owned_by_me(st):
            skips.append(Skip(p, "owned by another user", rule.id))
            return
        if st.st_dev != root_st.st_dev:
            skips.append(Skip(p, "on another disk", rule.id))
            return
    specs = list(owner_specs)
    name = os.path.basename(p)
    if rule.owner_from_name:
        n = name[: -len(rule.owner_name_strip)] if rule.owner_name_strip and name.endswith(rule.owner_name_strip) else name
        own = [f"proc:{n}"] + ([f"bundle:{n}"] if ctx.plat.name == "macos" else [])
        s, who = owners_mod.state(own, ctx.running, ctx.plat)
        if s is not False:
            skips.append(Skip(p, f"{who} is running" if s else f"could not tell whether {who} runs", rule.id))
            return
        specs += own
    if rule.lock_mirror:
        lp = ctx.expand(rule.lock_mirror.replace("{name}", name))
        if lp and os.path.isdir(lp):
            s = ctx.plat.lock_dir_state(lp)
            if s is not False:
                skips.append(Skip(p, "its app is running (lock held)" if s else "app lock unreadable", rule.id))
                return
            specs.append("lock:" + lp)
    is_dir = stat.S_ISDIR(st.st_mode)
    if rule.deletable and rule.skip_if_socket and is_dir and ctx.plat.family == "posix" and has_socket(p):
        skips.append(Skip(p, "holds a socket (a daemon uses it)", rule.id))
        return
    command = [c.replace("{path}", p) for c in rule.command]
    items.append(Item(
        path=p, rule_id=rule.id, tier=rule.tier, category=rule.category, label=rule.display,
        kind="dir" if is_dir else "file", action=rule.action, command=command, deletable=rule.deletable,
        root=root, owners=specs, note=rule.note, identity=(st.st_dev, st.st_ino), dev=root_st.st_dev,
        min_age_days=rule.min_age_days,
    ))


def _accept(it: Item, ctx: Context, items: list[Item], skips: list[Skip]) -> None:
    """Guards for provider items."""
    try:
        st = os.lstat(it.path)
    except OSError:
        return
    if it.deletable:
        reason = ctx.guards.check(it.path, rules_scope=it.rules_scope, st=st)
        if reason:
            skips.append(Skip(it.path, reason, it.rule_id))
            return
        if not ctx.plat.owned_by_me(st):
            skips.append(Skip(it.path, "owned by another user", it.rule_id))
            return
        try:
            root_dev = os.lstat(it.root).st_dev if it.root else st.st_dev
        except OSError:
            root_dev = st.st_dev
        if st.st_dev != root_dev:
            skips.append(Skip(it.path, "on another disk", it.rule_id))
            return
        it.dev = root_dev
    it.identity = (st.st_dev, st.st_ino)
    items.append(it)


def _measure(items: list[Item], ctx: Context) -> None:
    todo = [it for it in items if it.kind != "command"]
    if not todo:
        return
    n = len(todo)
    with ThreadPoolExecutor(max_workers=ctx.workers) as ex:
        futs = {ex.submit(measure, it.path, ctx.size_timeout, ctx.plat): it for it in todo}
        for i, f in enumerate(as_completed(futs), 1):
            it = futs[f]
            try:
                it.size, it.partial, it.newest = f.result()
            except Exception:
                it.size, it.partial = None, True
            if i % 20 == 0 or i == n:
                ctx.progress(f"sizing {i}/{n}")


def _filter(items: list[Item], skips: list[Skip], ctx: Context) -> list[Item]:
    now = time.time()
    out: list[Item] = []
    for it in items:
        rule = ctx.eff.rule_by_id.get(it.rule_id)
        if it.kind != "command":
            if it.size is None and not it.partial:
                continue  # vanished
            if it.size == 0 and not it.partial:
                continue  # frees nothing
        if rule and rule.min_size_mb and (it.size or 0) < rule.min_size_mb * MB:
            continue
        if it.min_age_days:
            newest = it.newest
            known = not it.partial
            if it.age_paths:
                stamps = []
                for p in it.age_paths:
                    try:
                        stamps.append(os.stat(p).st_mtime)
                    except OSError:
                        pass
                if stamps:
                    newest, known = max(stamps), True
            if not known:
                skips.append(Skip(it.path, "could not check its age (timed out)", it.rule_id))
                continue
            if newest is not None and now - newest < it.min_age_days * 86400:
                skips.append(Skip(it.path, f"used in the last {it.min_age_days:g} days", it.rule_id))
                continue
        out.append(it)

    # keep_newest: per rule and parent folder, keep the N most recently used
    by_rule: dict[tuple[str, str], list[Item]] = {}
    for it in out:
        rule = ctx.eff.rule_by_id.get(it.rule_id)
        if rule and rule.keep_newest:
            by_rule.setdefault((it.rule_id, os.path.dirname(it.path)), []).append(it)
    drop: set[int] = set()
    for (rid, _), group in by_rule.items():
        n = ctx.eff.rule_by_id[rid].keep_newest
        for it in sorted(group, key=lambda x: x.newest or 0, reverse=True)[:n]:
            drop.add(id(it))
            skips.append(Skip(it.path, f"kept: newest {n}", rid))

    # keep_link: the version a launcher link points at stays
    for it in out:
        rule = ctx.eff.rule_by_id.get(it.rule_id)
        if rule and rule.keep_link and id(it) not in drop:
            link = ctx.expand(rule.keep_link)
            if not link or not os.path.lexists(link):
                drop.add(id(it))
                skips.append(Skip(it.path, "current version unknown", it.rule_id))
                continue
            target = ctx.plat.key(os.path.realpath(link))
            k = ctx.plat.key(it.path)
            if target == k or target.startswith(k + os.sep):
                drop.add(id(it))
                skips.append(Skip(it.path, "current version", it.rule_id))
    return [it for it in out if id(it) not in drop]


def _drop_nested(items: list[Item], skips: list[Skip], ctx: Context) -> list[Item]:
    """An item inside another listed item would be counted twice."""
    key = ctx.plat.key
    dirs = {key(it.path) for it in items if it.kind == "dir"}
    seen: set[str] = set()
    out = []
    for it in items:
        k = key(it.path)
        if it.kind != "command" and k in seen:
            continue
        seen.add(k)
        parent = os.path.dirname(k)
        nested = False
        while parent and parent != os.path.dirname(parent):
            if parent in dirs:
                nested = True
                break
            parent = os.path.dirname(parent)
        if nested and it.kind != "command":
            skips.append(Skip(it.path, "inside another listed item", it.rule_id))
            continue
        out.append(it)
    return out
