# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/),
and versions follow [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-22

First public release.

### Added
- Scanner for rebuildable caches, old logs and idle project build output on macOS, Linux and Windows.
- 145 rules in `rules/*.toml` (shared, macOS+Linux, macOS, Linux, Windows); allowlist only.
- KEEP guards checked at scan time and again before each delete: protected paths, browser profile
  data, links, other disks, running owners and lock files, git-tracked files, recent use.
- Interactive tree that lists every item: expand/collapse, select one, a group, a tier or all,
  filter, sort, details, and a confirmation screen that needs a typed `yes`.
- `--report`, `--json`, `--dry-run`, `rules [--check|--markdown]` and `paths` commands.
- User rule files that add, replace or disable rules; a whitelist file.
- Launchers for sh, cmd and PowerShell; unit tests; README screenshots from a demo home.

### Known limitations
- Tested in daily use on macOS only. Linux and Windows rules pass validation and CI, but have had
  little real-world use.

[0.1.0]: https://github.com/sun1211/cleanup_everything/releases/tag/v0.1.0
