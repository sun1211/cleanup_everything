# v0.1.0: first public release

## clean_dump 0.1.0

See every cache, log and build folder filling your disk, then delete only what you pick.
macOS · Linux · Windows · Python 3.11+ standard library, nothing to install.

![clean_dump](https://raw.githubusercontent.com/sun1211/cleanup_everything/main/docs/screenshots/02-expand-select.svg)

### Highlights

- **Shows everything:** every item it finds is listed in a terminal tree (tier → group → item) with size and age. Big groups start collapsed and `e` expands them all; nothing is hidden behind a "top 10".
- **You pick:** select one item, a group, a tier, or all safe items (`a`). Filter with `/`, sort with `s`, and press Enter for an item's details.
- **Asks before deleting:** `d` shows the full list of what will go. Nothing is removed until you type `yes`.
- **Three tiers:** SAFE caches and old logs, PROJECT build output (`node_modules`, `target`, `.venv`, …) in projects idle for 7+ days, and REVIEW for large stores only you can judge. REVIEW items are never selected by `a`.
- **Allowlist rules:** 145 rules in `rules/*.toml` (shared, macOS+Linux, macOS, Linux, Windows). It only offers folders a rule names exactly; unknown folders are never touched.
- **Guards that win over every rule:** keys, sign-ins, browser profile data, cloud folders, git-tracked files, folders of running apps, links and other disks are kept. Every guard runs again right before each delete.
- **Your own rules:** add, replace or disable rules in your own TOML file without editing the project. A broken rule disables only itself.
- **Other modes:** `--dry-run`, `--report`, `--json`, `rules --check`, `rules --markdown`, `paths`.

### Install

```sh
git clone https://github.com/sun1211/cleanup_everything.git
cd cleanup_everything
./clean_dump --dry-run    # safe first look
./clean_dump
```

On Windows, run `clean_dump.cmd` (or `py -m cleandump`).

> [!IMPORTANT]
> Deleted items are removed permanently, not moved to the Trash. Caches rebuild themselves, but apps and builds will be slower the first time. Start with `--dry-run`.

### Known limitations

- Used on macOS. The Linux and Windows rules pass validation and CI but have had little real-world use, so please run `--dry-run` or `--report` first.
- Windows CI results are informational until Windows support is verified.

### Feedback

If it lists anything that is not junk, please [report it](https://github.com/sun1211/cleanup_everything/issues/new?template=wrong-item.yml): those reports are fixed first. Private safety reports go through [Security advisories](https://github.com/sun1211/cleanup_everything/security/advisories/new).

Licensed under GPL-3.0. The rules are distilled from [Mole](https://github.com/tw93/Mole) by tw93.
