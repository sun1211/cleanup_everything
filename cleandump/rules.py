"""Load and validate rule files.

A broken rule never breaks the others: every problem disables only the rule
(or file) it is in and is reported as an issue. `clean_dump rules --check`
prints those issues for every platform.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    try:
        import tomli as tomllib  # type: ignore
    except ImportError:
        tomllib = None  # type: ignore

from .model import TIERS

SCHEMA_VERSION = 1
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
FILE_ORDER = {"common.toml": 0, "posix.toml": 1}
OWNER_PREFIXES = ("proc:", "bundle:", "cmd:", "lock:")

# name -> expected type tag
RULE_SPEC: dict[str, str] = {
    "id": "str", "tier": "str", "category": "str", "platforms": "strlist", "label": "str",
    "root": "strlist", "select": "str", "patterns": "strlist", "include": "strlist",
    "exclude": "strlist", "type": "str", "max_depth": "int", "min_age_days": "num",
    "min_size_mb": "num", "keep_newest": "int", "keep_link": "str", "owners": "strlist",
    "owner_from_name": "bool", "owner_name_strip": "str", "lock_mirror": "str",
    "skip_if_socket": "bool", "action": "str", "command": "strlist", "requires": "strlist",
    "requires_ok": "strlist", "provider": "str", "deletable": "bool", "enabled": "bool", "note": "str",
}
TARGET_SPEC: dict[str, str] = {
    "name": "str", "sibling_any": "strlist", "inside_any": "strlist", "self_evident": "bool",
    "age_from": "strlist", "enabled": "bool", "note": "str",
}
PROTECT_KEYS = ("trees", "exact", "segments", "keywords")
PROJECT_SCALARS = {"max_depth": "int", "min_age_days": "num"}
PROJECT_LISTS = ("roots", "prune", "indicators", "cloud_markers", "disable_targets")


@dataclass
class Rule:
    id: str
    tier: str
    category: str
    source: str = ""
    platforms: list[str] = field(default_factory=lambda: ["*"])
    label: str = ""
    root: list[str] = field(default_factory=list)
    select: str = "children"
    patterns: list[str] = field(default_factory=list)
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    type: str = "any"
    max_depth: int | None = None
    min_age_days: float | None = None
    min_size_mb: float | None = None
    keep_newest: int | None = None
    keep_link: str | None = None
    owners: list[str] = field(default_factory=list)
    owner_from_name: bool = False
    owner_name_strip: str = ""
    lock_mirror: str | None = None
    skip_if_socket: bool = True
    action: str = "delete"
    command: list[str] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)
    requires_ok: list[str] = field(default_factory=list)
    provider: str | None = None
    deletable: bool = True
    enabled: bool = True
    note: str = ""

    @property
    def display(self) -> str:
        return self.label or self.category


@dataclass
class ProjectTarget:
    name: str
    sibling_any: list[str] = field(default_factory=list)
    inside_any: list[str] = field(default_factory=list)
    self_evident: bool = False
    age_from: list[str] = field(default_factory=list)
    enabled: bool = True
    note: str = ""


@dataclass
class ProjectsConfig:
    roots: list[str] = field(default_factory=list)
    max_depth: int = 6
    min_age_days: float = 7
    prune: list[str] = field(default_factory=list)
    indicators: list[str] = field(default_factory=list)
    cloud_markers: list[str] = field(default_factory=list)
    targets: dict[str, ProjectTarget] = field(default_factory=dict)


@dataclass
class Protect:
    trees: list[str] = field(default_factory=list)
    exact: list[str] = field(default_factory=list)
    segments: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)

    def extend(self, other: "Protect") -> None:
        for k in PROTECT_KEYS:
            dst = getattr(self, k)
            for v in getattr(other, k):
                if v not in dst:
                    dst.append(v)


@dataclass
class FileData:
    path: str
    platforms: list[str]
    rules: list[Rule]
    protect: Protect
    protect_rules: Protect
    projects: dict
    disable: list[str]


@dataclass
class Effective:
    """Everything that applies to one platform, merged in load order."""

    rules: list[Rule]
    protect: Protect
    protect_rules: Protect
    projects: ProjectsConfig
    rule_by_id: dict[str, Rule]


@dataclass
class RuleSet:
    files: list[FileData] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)

    def effective(self, plat) -> Effective:
        rules: dict[str, Rule] = {}
        disabled: set[str] = set()
        protect, protect_rules = Protect(), Protect()
        proj = ProjectsConfig()
        for f in self.files:
            if plat.applies(f.platforms):
                protect.extend(f.protect)
                protect_rules.extend(f.protect_rules)
                _merge_projects(proj, f.projects, self.issues, f.path)
                disabled.update(f.disable)
            for r in f.rules:
                if plat.applies(r.platforms):
                    rules.pop(r.id, None)  # a later file replaces an earlier rule with the same id
                    rules[r.id] = r
        final = [r for r in rules.values() if r.id not in disabled]
        return Effective(final, protect, protect_rules, proj, {r.id: r for r in final})


def builtin_rules_dir() -> str:
    return str(Path(__file__).resolve().parent.parent / "rules")


def _file_sort_key(p: Path):
    return (FILE_ORDER.get(p.name, 2), p.name)


def load(dirs: list[str], selectors: set[str], providers: set[str]) -> RuleSet:
    rs = RuleSet()
    if tomllib is None:
        rs.issues.append("TOML support missing: use Python 3.11+ or `pip install tomli`")
        return rs
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).glob("*.toml"), key=_file_sort_key):
            fd = load_file(str(p), selectors, providers, rs.issues)
            if fd:
                rs.files.append(fd)
    return rs


def load_file(path: str, selectors: set[str], providers: set[str], issues: list[str]) -> FileData | None:
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        issues.append(f"{path}: cannot read: {e}")
        return None
    schema = data.get("schema", 1)
    if not isinstance(schema, int) or schema > SCHEMA_VERSION:
        issues.append(f"{path}: schema {schema!r} is newer than this program ({SCHEMA_VERSION}); file skipped")
        return None
    known_top = {"schema", "platforms", "protect", "rule", "projects", "disable"}
    for k in data:
        if k not in known_top:
            issues.append(f"{path}: unknown top-level key {k!r} ignored")
    platforms = data.get("platforms", ["*"])
    if not _is_strlist(platforms):
        issues.append(f"{path}: platforms must be a list of strings; file skipped")
        return None

    prot_raw = data.get("protect", {})
    protect = _protect(prot_raw, path, issues)
    protect_rules = _protect(prot_raw.get("rules_only", {}) if isinstance(prot_raw, dict) else {}, path, issues)

    rules: list[Rule] = []
    seen: set[str] = set()
    raw_rules = data.get("rule", [])
    if not isinstance(raw_rules, list):
        issues.append(f"{path}: [[rule]] must be an array of tables")
        raw_rules = []
    for idx, raw in enumerate(raw_rules):
        for expanded, err in _expand_matrix(raw):
            where = f"{path}: rule #{idx + 1}" + (f" ({expanded.get('id')})" if isinstance(expanded, dict) else "")
            if err:
                issues.append(f"{where}: {err}")
                continue
            rule, errs = validate_rule(expanded, platforms, selectors, providers)
            if errs:
                issues.extend(f"{where}: {e}" for e in errs)
                continue
            if rule.id in seen:
                issues.append(f"{where}: duplicate id in the same file; skipped")
                continue
            seen.add(rule.id)
            rule.source = path
            rules.append(rule)

    projects = data.get("projects", {})
    if not isinstance(projects, dict):
        issues.append(f"{path}: [projects] must be a table")
        projects = {}
    disable = data.get("disable", [])
    if not _is_strlist(disable):
        issues.append(f"{path}: disable must be a list of rule ids")
        disable = []
    return FileData(path, platforms, rules, protect, protect_rules, projects, disable)


def _protect(raw, path: str, issues: list[str]) -> Protect:
    p = Protect()
    if not isinstance(raw, dict):
        issues.append(f"{path}: [protect] must be a table")
        return p
    for k, v in raw.items():
        if k == "rules_only":
            continue
        if k not in PROTECT_KEYS:
            issues.append(f"{path}: unknown protect key {k!r}")
        elif not _is_strlist(v):
            issues.append(f"{path}: protect.{k} must be a list of strings")
        else:
            setattr(p, k, list(v))
    return p


def _expand_matrix(raw):
    if not isinstance(raw, dict):
        yield raw, "rule must be a table"
        return
    m = raw.get("matrix")
    if m is None:
        yield raw, None
        return
    if not isinstance(m, list) or not all(isinstance(e, dict) for e in m):
        yield raw, "matrix must be a list of tables"
        return
    base = {k: v for k, v in raw.items() if k != "matrix"}
    for entry in m:
        if "name" in entry:
            yield raw, "matrix key 'name' is reserved for {name} in lock_mirror"
            return
        if not all(isinstance(v, (str, int, float)) for v in entry.values()):
            yield raw, "matrix values must be strings or numbers"
            return

        def sub(v, entry=entry):
            if isinstance(v, str):
                for k, val in entry.items():
                    v = v.replace("{" + k + "}", str(val))
                return v
            if isinstance(v, list):
                return [sub(x) for x in v]
            return v

        yield {k: sub(v) for k, v in base.items()}, None


def _is_strlist(v) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _type_ok(tag: str, v) -> bool:
    if tag == "str":
        return isinstance(v, str)
    if tag == "strlist":
        return _is_strlist(v)
    if tag == "int":
        return isinstance(v, int) and not isinstance(v, bool) and v >= 0
    if tag == "num":
        return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
    if tag == "bool":
        return isinstance(v, bool)
    return False


def validate_rule(raw: dict, file_platforms: list[str], selectors: set[str], providers: set[str]):
    errs: list[str] = []
    vals: dict = {}
    for k, v in raw.items():
        tag = RULE_SPEC.get(k)
        if tag is None:
            errs.append(f"unknown key {k!r}")
            continue
        if k == "root" and isinstance(v, str):
            v = [v]
        if not _type_ok(tag, v):
            errs.append(f"{k} must be {tag}")
            continue
        vals[k] = v
    for req in ("id", "tier", "category"):
        if req not in vals:
            errs.append(f"missing {req}")
    if errs:
        return None, errs
    if not ID_RE.match(vals["id"]):
        errs.append("id must be lowercase letters, digits, '.', '_' or '-'")
    if vals["tier"] not in TIERS:
        errs.append(f"tier must be one of {', '.join(TIERS)}")
    vals.setdefault("platforms", list(file_platforms))
    rule = Rule(**vals)
    if rule.provider:
        if rule.provider not in providers:
            errs.append(f"unknown provider {rule.provider!r}")
    elif not rule.root and rule.action != "command":
        errs.append("needs root (or provider, or action = 'command')")
    if rule.select not in selectors:
        errs.append(f"unknown select {rule.select!r}")
    if rule.select == "glob" and not rule.patterns and not rule.provider:
        errs.append("select = 'glob' needs patterns")
    if rule.type not in ("any", "file", "dir"):
        errs.append("type must be any, file or dir")
    if rule.action not in ("delete", "command"):
        errs.append("action must be delete or command")
    if rule.action == "command" and not rule.command:
        errs.append("action = 'command' needs command")
    for o in rule.owners:
        if ":" in o and not o.startswith(OWNER_PREFIXES):
            errs.append(f"owner {o!r}: use proc:, bundle:, cmd: or lock:")
    if rule.lock_mirror and "{name}" not in rule.lock_mirror and rule.select == "children":
        errs.append("lock_mirror for children should contain {name}")
    return (None, errs) if errs else (rule, [])


def _merge_projects(cfg: ProjectsConfig, raw: dict, issues: list[str], path: str) -> None:
    if not raw:
        return
    for k, v in raw.items():
        if k in PROJECT_SCALARS:
            if _type_ok(PROJECT_SCALARS[k], v):
                setattr(cfg, k, v)
            else:
                issues.append(f"{path}: projects.{k} has a wrong type")
        elif k in PROJECT_LISTS:
            if not _is_strlist(v):
                issues.append(f"{path}: projects.{k} must be a list of strings")
            elif k == "disable_targets":
                for name in v:
                    cfg.targets.pop(name, None)
            else:
                dst = getattr(cfg, k)
                dst.extend(x for x in v if x not in dst)
        elif k == "target":
            if not isinstance(v, list):
                issues.append(f"{path}: [[projects.target]] must be an array of tables")
                continue
            for t in v:
                tgt, errs = _target(t)
                if errs:
                    issues.extend(f"{path}: projects target: {e}" for e in errs)
                else:
                    cfg.targets[tgt.name] = tgt
        else:
            issues.append(f"{path}: unknown projects key {k!r}")


def _target(raw) -> tuple[ProjectTarget | None, list[str]]:
    if not isinstance(raw, dict):
        return None, ["must be a table"]
    errs, vals = [], {}
    for k, v in raw.items():
        tag = TARGET_SPEC.get(k)
        if tag is None:
            errs.append(f"unknown key {k!r}")
        elif not _type_ok(tag, v):
            errs.append(f"{k} must be {tag}")
        else:
            vals[k] = v
    if "name" not in vals:
        errs.append("missing name")
    if errs:
        return None, errs
    if "/" in vals["name"] or "\\" in vals["name"]:
        return None, ["name must be a single folder name"]
    return ProjectTarget(**vals), []
