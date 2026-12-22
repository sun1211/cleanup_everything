"""Non-interactive output: full text list, JSON, and rule listings."""

from __future__ import annotations

import json
import os
from collections import Counter, defaultdict

from . import fmt
from .model import TIERS, ScanResult

TITLES = {
    "safe": "SAFE - rebuildable caches and old logs",
    "project": "PROJECT - build output in idle projects",
    "review": "REVIEW - large data, your call (never selected by 'a')",
}


def text(result: ScanResult, verbose: bool = False, color: bool = False) -> str:
    b, d, r = ("\x1b[1m", "\x1b[2m", "\x1b[0m") if color else ("", "", "")
    home = result.home
    out = [f"{b}clean_dump{r} · {result.platform} · {len(result.items)} items · "
           f"{fmt.human(result.total())} · scanned in {result.elapsed:.1f}s"]
    for tier in TIERS:
        its = [i for i in result.items if i.tier == tier]
        if not its:
            continue
        out.append("")
        out.append(f"{b}{TITLES[tier]}{r}")
        groups: dict[str, list] = defaultdict(list)
        for i in its:
            groups[i.category].append(i)
        for cat, gi in sorted(groups.items(), key=lambda kv: -sum(x.size or 0 for x in kv[1])):
            out.append(f"  {fmt.human(sum(x.size or 0 for x in gi)):>10}  {len(gi):>5}  {cat}")
            for i in sorted(gi, key=lambda x: -(x.size or 0)):
                tag = "" if i.deletable else "  [view only]"
                if i.action == "command":
                    tag += f"  [runs: {' '.join(i.command)}]"
                out.append(f"  {d}{fmt.human(i.size, i.partial):>10}  {fmt.age(i.newest):>5}  "
                           f"{fmt.tilde(i.path, home)}{tag}{r}")
        out.append(f"  {b}{fmt.human(sum(i.size or 0 for i in its)):>10}  total{r}")
    out.append("")
    reasons = Counter(s.reason for s in result.skips)
    out.append(f"Kept on purpose: {len(result.skips)} paths")
    for reason, n in reasons.most_common():
        out.append(f"  {n:>5}  {reason}")
    if verbose and result.skips:
        out.append("")
        for s in sorted(result.skips, key=lambda s: (s.reason, s.path)):
            out.append(f"  {d}{s.reason:42}  {fmt.tilde(s.path, home)}{r}")
    if result.issues:
        out.append("")
        out.append("Notes:")
        out.extend(f"  {x}" for x in result.issues)
    return "\n".join(out)


def as_json(result: ScanResult) -> str:
    return json.dumps({
        "platform": result.platform,
        "home": result.home,
        "elapsed": round(result.elapsed, 2),
        "items": [{
            "id": i.id, "tier": i.tier, "category": i.category, "rule": i.rule_id, "path": i.path,
            "kind": i.kind, "size": i.size, "partial": i.partial, "newest": i.newest,
            "action": i.action, "command": i.command or None, "deletable": i.deletable, "note": i.note or None,
        } for i in result.items],
        "kept": [{"path": s.path, "reason": s.reason, "rule": s.rule_id} for s in result.skips],
        "issues": result.issues,
    }, indent=2, ensure_ascii=False)


def rules_table(rules, markdown: bool = False) -> str:
    rows = []
    for r in rules:
        what = ", ".join(r.root) if r.root else (f"provider:{r.provider}" if r.provider else " ".join(r.command))
        if r.select == "glob":
            what += "  ⟶ " + ", ".join(r.patterns)
        elif r.select not in ("children", "self"):
            what += f"  ({r.select})"
        cond = []
        if r.min_age_days:
            cond.append(f"> {r.min_age_days:g} days")
        if r.min_size_mb:
            cond.append(f">= {r.min_size_mb:g} MB")
        if r.owners or r.owner_from_name:
            cond.append("owner not running")
        if r.exclude:
            cond.append(f"except {len(r.exclude)} names")
        if r.action == "command":
            cond.append("runs " + " ".join(r.command))
        if not r.deletable:
            cond.append("view only")
        rows.append((r.tier.upper(), r.display, what, "; ".join(cond), r.id, os.path.basename(r.source)))
    if markdown:
        out = ["| Tier | Rule | Path | Condition | id |", "|---|---|---|---|---|"]
        out += [f"| {t} | {lab} | `{w}` | {c} | `{i}` |" for t, lab, w, c, i, _ in rows]
        return "\n".join(out)
    return "\n".join(f"{t:8} {lab[:34]:34} {w}\n{'':8} {'':34} {c}  [{i} · {src}]" for t, lab, w, c, i, src in rows)
