"""Data passed between scanner, terminal UI, report and deleter."""

from __future__ import annotations

from dataclasses import dataclass, field

TIERS = ("safe", "project", "review")


@dataclass
class Item:
    """One deletion candidate."""

    path: str
    rule_id: str
    tier: str
    category: str
    label: str = ""
    kind: str = "dir"  # dir | file | command
    action: str = "delete"  # delete | command
    command: list[str] = field(default_factory=list)
    deletable: bool = True
    rules_scope: bool = True  # False for project artifacts (browser-profile segments do not apply)
    root: str = ""
    owners: list[str] = field(default_factory=list)  # owner specs rechecked right before deletion
    note: str = ""
    identity: tuple[int, int] | None = None  # (device, inode) at scan time
    dev: int | None = None  # device of the rule root
    size: int | None = None
    partial: bool = False
    newest: float | None = None
    min_age_days: float | None = None
    age_paths: list[str] = field(default_factory=list)
    id: int = 0
    selected: bool = False

    @property
    def selectable(self) -> bool:
        return self.deletable


@dataclass
class Skip:
    """A path kept on purpose, with the reason."""

    path: str
    reason: str
    rule_id: str = ""


@dataclass
class ScanResult:
    platform: str
    home: str
    items: list[Item]
    skips: list[Skip]
    issues: list[str]
    elapsed: float = 0.0

    def total(self, tier: str | None = None) -> int:
        return sum(i.size or 0 for i in self.items if tier is None or i.tier == tier)
