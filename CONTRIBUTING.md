# Contributing

Thanks for helping. The most useful contributions, in order:

1. **Reports of a wrong item:** something clean_dump listed that is not junk (use the *Listed something
   that is not junk* issue form). These are fixed first.
2. **New rules** for caches it misses, especially on Linux and Windows.
3. **Testing on Linux and Windows terminals**, which have had far less use than macOS.

## Setup

Python 3.11 or newer; nothing to install.

```
git clone https://github.com/sun1211/cleanup_everything.git
cd cleanup_everything
./clean_dump --report               # read-only scan, prints everything it would offer
python -m cleandump rules --check   # validates every rule file for every platform
cd tests && python -m unittest -v
```

`--report` and `--dry-run` never delete anything, so use them while you work. Do not run the real
delete path to "try" a rule on your own machine; check its output with `--report --only <rule-id>`.

## Adding a rule

Rules are data. Add one to the file for the platforms it applies to (`rules/common.toml`,
`posix.toml`, `macos.toml`, `linux.toml`, `windows.toml`), or try it first in your own rules folder
(`./clean_dump paths` shows where):

```toml
[[rule]]
id = "linux.sometool-cache"          # <platform>.<name>, unique; a later file with the same id replaces it
tier = "safe"                         # safe | project | review
category = "Developer caches"         # group shown in the tree
label = "sometool cache"
root = "${XDG_CACHE_HOME:-~/.cache}/sometool"
owners = ["sometool"]                 # kept while this process runs
```

Section 6 of the README lists every field, selector and owner kind. Before opening a pull request:

- **It must rebuild itself.** The app recreates the folder with no user action and no data loss. Cite
  the tool's docs in the PR when you can. Anything you would need to download again in bulk, or
  that only you can judge, is `tier = "review"`; a store that must be cleaned with the tool's own
  command is `deletable = false` with that command in `note`.
- **Name it exactly.** Rules are an allowlist: point at the cache folder itself, never at a parent
  that also holds settings, sign-ins or user files. Use `exclude` for siblings that are not caches.
- **Give it an owner** (process name, `bundle:`, `cmd:` or `lock:`) whenever a running app uses it.
- **Add it to the README table** for its platform.
- Run `python -m cleandump rules --check` (0 problems) and `python -m cleandump --report --only <id>`.

## Adding a platform

One `rules/<name>.toml` with `platforms = ["<name>"]`, plus a `Platform` subclass in
`cleandump/platforms.py` if the process list, locks or links work differently there. The existing
platforms are untouched. README section 6, *Adding a platform*, has the details.

## Code

- Standard library only, Python 3.11+. No dependencies, so the tool runs from a fresh clone.
- Everything OS-specific belongs in `platforms.py`; `deleter.py` is the only module that removes files.
- When in doubt, keep: every guard returns "keep" when it cannot tell.
- Tests build fake home folders in the temp folder. A test must never touch real user folders, and
  deleter tests only run its dry-run and refusal paths.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`).

To regenerate the README screenshots after changing the screen: `python3 docs/make_screenshots.py`.
It uses a demo home folder, so the pictures show no real files.

By contributing you agree that your contribution is licensed under GPL-3.0, like the rest of the project.
