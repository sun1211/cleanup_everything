<h1 align="center">clean_dump</h1>

<p align="center">
  <b>See every cache, log and build folder that is filling your disk, then delete only what you pick.</b><br>
  macOS · Linux · Windows · Python standard library, nothing to install
</p>

<p align="center">
  <a href="https://github.com/sun1211/cleanup_everything/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/sun1211/cleanup_everything/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-blue"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab">
  <img alt="Platforms" src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey">
  <img alt="Dependencies: none" src="https://img.shields.io/badge/dependencies-none-brightgreen">
</p>

<p align="center">
  <img src="docs/screenshots/02-expand-select.svg" alt="clean_dump: an expanded group with three caches selected" width="860">
</p>

clean_dump scans your home folder for junk that rebuilds itself: app and browser caches, package
manager caches, old logs, Xcode DerivedData, and `node_modules` / `target` / `.venv` in projects you
have not touched for a week. It lists **every** item it found in a terminal tree, with size and age,
and you choose one, many or all of them. Nothing is deleted until you have seen the full list and
typed `yes`.

## Features

- **Shows everything.** Tier → group → item; big groups start collapsed, `e` expands all. Nothing is
  hidden behind a "top 10".
- **You pick.** Select an item, a whole group, a whole tier, or all safe items; filter with `/`.
- **Allowlist rules.** It only offers folders a rule names exactly. An unknown folder is never touched.
- **Guards that win over every rule.** Keys, sign-ins, browser profiles, cloud folders, git-tracked
  files, folders of running apps, links and other disks are kept. Every guard runs again right
  before each delete.
- **Three tiers.** SAFE caches, PROJECT build output in idle projects, and REVIEW (large stores such as
  Gradle caches or AI models that only you can judge, never selected by `a`).
- **Rules are TOML.** 145 rules in five files; add, replace or disable rules in your own file without
  editing the project. A broken rule disables only itself.
- **No install.** Python 3.11+ standard library; launchers for sh, cmd and PowerShell.

## Quick start

```sh
git clone https://github.com/sun1211/cleanup_everything.git
cd cleanup_everything
./clean_dump --dry-run          # look around safely: the delete step only shows what would go
./clean_dump                    # the real thing
```

On Windows, run `clean_dump.cmd` (or `py -m cleandump` from the folder). Add `--projects DIR` to also
look for build folders under `DIR`, and `--report` to print the whole list instead of opening the tree.

> [!IMPORTANT]
> Deleted items are removed permanently, not moved to the Trash. Caches rebuild themselves, but the
> first launch of an app or the next build will be slower. Start with `--dry-run`.

## Status

Version 0.1.0. Used on macOS. The Linux and Windows rules pass validation and CI, but have had little
real-world use: please run `--dry-run` or `--report` first and
[report anything it should not list](https://github.com/sun1211/cleanup_everything/issues/new?template=wrong-item.yml).

## Contents

1. [Running](#1-running) · [Terminal keys](#terminal-keys) · [Screenshots](#screenshots)
2. [How a path is judged](#2-how-a-path-is-judged)
3. [KEEP guards](#3-keep-guards-always-win-over-any-rule)
4. [Junk rules](#4-junk-rules)
5. [Project artifact rules](#5-project-artifact-rules-projects-in-rulescommontoml)
6. [Writing rules](#6-writing-rules) · [Adding a platform](#adding-a-platform)
7. [Safety summary](#7-safety-summary)
8. [Project layout](#project-layout) · [Testing](#testing) · [Contributing](#contributing) · [License](#license)

---

## 1. Running

| OS | Command | Needs |
|---|---|---|
| macOS / Linux | `./clean_dump` | Python 3.11+ (3.9/3.10 with `pip install tomli`) |
| Windows | `clean_dump.cmd` (or `py -m cleandump`) | Python 3.11+, Windows 10+ terminal |

```
clean_dump                 interactive tree (default in a terminal)
clean_dump --report        print the full list, every item, and exit
clean_dump --json          machine-readable result
clean_dump --dry-run       the delete step only shows what would go
clean_dump --projects DIR  also scan DIR for build artifacts (repeatable)
clean_dump rules [--platform linux] [--check] [--markdown]
clean_dump paths           where config, user rules, whitelist and the log live
```

### Terminal keys

| Key | Action |
|---|---|
| `↑ ↓` `j k`, `PgUp PgDn`, `g G` | move |
| `→ l` / `← h` / `Enter` | expand / collapse a group (Enter on an item: details) |
| `Space` | select item, or every item of a group / tier |
| `a` / `A` / `n` | select all SAFE+PROJECT / everything deletable / nothing |
| `e` / `c` | expand all / collapse all groups |
| `/` | filter by text, `Esc` clears |
| `s` | sort: size, path, age |
| `d` | delete selected: full list of what goes, then type `yes` |
| `r`, `?`, `q` | rescan, help, quit |

### Screenshots

Taken on a demo home folder with sample sizes, so they show nobody's real files. Regenerate them with
`python3 docs/make_screenshots.py` (`--real` scans your own machine instead). The script drives the
screen with scripted keys and gives it a deleter that refuses to run, so taking screenshots never
removes anything.

**After the scan:** each tier opens to its groups; small groups show their items, big ones start
collapsed. Nothing is selected.

![Results tree after a scan](docs/screenshots/01-tree.svg)

**Open a group, select with Space:** `→` opens *User app caches*; `[x]` items are selected and the
footer keeps the running total. A group shows `[-]` while only some of its items are selected.

![Expanded group with three items selected](docs/screenshots/02-expand-select.svg)

**Filter:** `/node_modules` keeps only matching rows; every project's `node_modules` stays listed
with its size and age.

![Filtered to node_modules](docs/screenshots/03-filter.svg)

**Delete asks first:** `a` then `d` lists every selected item (scroll through all of them) plus
warnings, and deletes nothing until you type `yes` and press Enter. `Esc` goes back.

![Confirmation screen listing everything selected](docs/screenshots/04-confirm.svg)

**Details and help:** `Enter` on an item shows the rule that found it and why it is safe; `?` lists
the keys.

![Item details](docs/screenshots/05-details.svg)

![Help screen](docs/screenshots/06-help.svg)

**Report mode:** `--report` prints the same list without the interactive screen (shortened here;
the real output lists every item).

![clean_dump --report](docs/screenshots/07-report.svg)

---

## 2. How a path is judged

```
rule (data)  →  candidates  →  KEEP guards (scan time)  →  size + age filters
            →  you select   →  KEEP guards again + "same folder?" check  →  delete  →  log
```

### Tiers

| Tier | Meaning | Selected by `a` |
|---|---|---|
| **SAFE** | rebuildable caches and old logs | yes |
| **PROJECT** | build output in projects idle for 7+ days | yes |
| **REVIEW** | large data only you can judge (backups, SDKs, package stores, models) | no, select one by one; some are view-only |

### Principle: allowlist, not deny-list

Only folders a rule names are ever candidates. The single exception is macOS `~/Library/Caches/*`,
where Apple's contract says apps must survive a wiped cache, and even there a keep list applies (K3).
On Linux `~/.cache` and on Windows `%LOCALAPPDATA%` hold real data (models, offline music,
virtualenvs, test browsers), so they are never swept.

---

## 3. KEEP guards (always win over any rule)

| # | Guard | Keeps |
|---|---|---|
| K1 | **Location** | anything outside your home, home itself, and home's main folders (Documents, Desktop, Downloads, Library, `.config`, `.cache`, `.local`, `AppData`…) |
| K2 | **Protected data** | `.ssh`, `.gnupg`, `.aws`, `.kube/config`, `.docker/config.json`, `.git` folders, keychains / DPAPI keys (`Microsoft\Protect`, `Credentials`, `Vault`, `Crypto`, `SystemCertificates`), Start Menu, cloud-synced trees (iCloud, `CloudStorage`, OneDrive, Dropbox), System Settings and Control Center data, password managers, VPNs, input methods |
| K2b | **Browser profile data** (rules only) | `Cookies`, `Login Data`, `Web Data`, `Local Storage`, `Session Storage`, `IndexedDB`, `Sessions`, extension stores, `Service Worker/ScriptCache` and `Database` |
| K2c | **AI tool data** | `~/.claude/{projects,plans,tasks,todos,skills,plugins,agents,file-history}`, `~/.claude.json`, `~/.codex/{sessions,archived_sessions,memories,auth.json}`, `~/.gemini` |
| K2d | **Model stores** | `~/.ollama`, `~/.cache/huggingface`, `~/.cache/lm-studio`, `~/.lmstudio`, `~/.cache/torch`, `~/.cache/whisper` (listed in REVIEW as view-only) |
| K3 | **Not a cache, even in a cache folder** | Playwright / Cypress / Puppeteer browsers, JetBrains, pnpm, Poetry virtualenvs, PDM, renv, llama.cpp, Buzz, Homebrew completion data, FontRegistry, Spotlight, CloudKit, kitty |
| K4 | **Your whitelist** | one glob per line in `<config>/whitelist.txt`; protects the match, everything below it and every folder above it. `*` never crosses `/`, `**` spans folders |
| K5 | **No links** | a symlink, junction or reparse point at the path or at any folder above it (also catches Windows 8.3 short names and trailing-dot spellings) |
| K6 | **Owner running** | the owning app or process runs (process name, macOS bundle id, command line, or a held lock: Chromium `SingletonLock`, Windows `lockfile`). If running state cannot be read, the item is kept |
| K7 | **Live socket** | a folder holding a UNIX socket (a daemon uses it) |
| K8 | **Same disk** | never crosses into another mounted disk, at scan and while deleting |
| K9 | **Owned by you** | files of another user are never touched |
| K10 | **Same folder** | device + inode recorded at scan; a different folder at that path at delete time is skipped |
| K11 | **Unknown = keep** | timed-out sizing, unreadable lock, failed git query, failed process list |

---

## 4. Junk rules

### All platforms (`rules/common.toml`)

| Tier | Rule | Path | Kept while running |
|---|---|---|---|
| SAFE | Android build cache | `~/.android/build-cache`, `~/.android/cache` | Android Studio, Gradle |
| SAFE | Bun install cache | `~/.bun/install/cache` | bun |
| SAFE | Expo caches | `~/.expo/{android-apk,ios-simulator-app,native-modules,schema,template,versions}-cache` | |
| SAFE | Docker Buildx cache | `~/.docker/buildx/cache` | docker, buildkitd |
| SAFE | kubectl cache | `~/.kube/cache/{discovery,http}` | kubectl, k9s |
| SAFE | Azure CLI logs | `~/.azure/logs` | az |
| SAFE | Hex, opam, SonarQube, act, CircleCI caches | `~/.hex/cache`, `~/.opam/download-cache`, `~/.sonar/cache`, `~/.github/cache`, `~/.circleci/cache` | |
| SAFE | Obsolete editor extensions | folders marked `true` in `~/.vscode/extensions/.obsolete` (also Insiders, VSCodium, Cursor) | the editor |
| PROJECT | Build artifacts | see §5 | a process working in the project |
| REVIEW | Gradle caches, Maven repo, Cargo registry, rustup toolchains, Go modules (`go clean -modcache`), Dart pub cache, NuGet packages, Android emulators, conda packages | ≥ 200 MB only | |
| REVIEW (view only) | Ollama, Hugging Face, LM Studio models | remove them with the tool's own command | |

### macOS + Linux (`rules/posix.toml`)

| Tier | Rule | Path |
|---|---|---|
| SAFE | npm cache / logs | `~/.npm/_cacache`, `~/.npm/_logs`, `~/.tnpm/_cacache` |
| SAFE | node-gyp, Turbo, Parcel | `~/.node-gyp`, `~/.turbo/cache`, `~/.parcel-cache` |
| SAFE | pyenv, rbenv downloads | `~/.pyenv/cache`, `~/.rbenv/cache` |
| SAFE | RubyGems, Bundler, CPAN, Composer | `~/.gem/specs`, `~/.gem/ruby/*/cache/*.gem`, `~/.bundle/cache`, `~/.cpan/build`, `~/.composer/cache` |
| SAFE | Oh My Zsh cache | `~/.oh-my-zsh/cache` except `completions` |

### macOS (`rules/macos.toml`)

| Tier | Rule | Path | Condition |
|---|---|---|---|
| SAFE | User app caches | each folder in `~/Library/Caches` | not K3; its app (name or bundle id) not running; no live Chromium lock in the matching `Application Support` folder; no socket |
| SAFE | Logs & crash reports | files in `~/Library/Logs` | older than 7 days |
| SAFE | Saved app state | `~/Library/Saved Application State/*.savedState` | older than 30 days, app not running |
| SAFE | Xcode DerivedData | `~/Library/Developer/Xcode/DerivedData/*` | Xcode not running |
| SAFE | Simulator caches | `~/Library/Developer/CoreSimulator/Caches/*` | Simulator not running |
| SAFE | Unavailable simulators | `xcrun simctl delete <udid>` | developer tools installed |
| SAFE | Chromium browser caches (Chrome, Edge, Brave, Arc, Vivaldi, Chromium) | per profile `Code Cache`, `GPUCache`, `Dawn*`, `GrShaderCache`, `Service Worker/CacheStorage`; root `ShaderCache`, `component_crx_cache`, `Crashpad/completed`; Chrome HTTP cache in `~/Library/Caches/Google/Chrome/*/Cache` | browser not running |
| SAFE | Electron app caches (VS Code, Cursor, Slack, Discord, Teams) | `Cache`, `Code Cache`, `GPUCache`, `CachedData`, `CachedExtensionVSIXs`, `logs` | app not running |
| SAFE | `~/.cache` tool caches | prisma, ruff, mypy, electron, node-gyp, vite, webpack, eslint, prettier, bazel, zig, terraform, pre-commit, curl, wget, SwiftPM, opencode | tool not running |
| SAFE | Homebrew downloads | runs `brew cleanup --prune=all` | brew not running |
| SAFE | Trash | `~/.Trash/*` | needs Full Disk Access to read |
| REVIEW | iOS backups, Xcode Archives, iOS/watchOS DeviceSupport, Android system images, JetBrains caches, Playwright browsers, pnpm store (`pnpm store prune`) | ≥ 200 MB | |
| REVIEW (view only) | Simulator devices | use `xcrun simctl delete` | |
| REVIEW | Old installers in Downloads | `.dmg .pkg .iso .xip .zip .ipsw`, > 30 days, ≥ 50 MB | |

### Linux (`rules/linux.toml`)

Paths use `${XDG_CACHE_HOME:-~/.cache}` and `${XDG_CONFIG_HOME:-~/.config}`.

| Tier | Rule | Path |
|---|---|---|
| SAFE | Browser caches | `~/.cache/{chromium,google-chrome,BraveSoftware,microsoft-edge,vivaldi,mozilla/firefox,zen}/*` |
| SAFE | Browser profile caches | `~/.config/<browser>/<profile>/{GPUCache,Code Cache,Dawn*,GrShaderCache}` and root `ShaderCache`, `component_crx_cache`, `Crashpad/completed` |
| SAFE | Electron apps | `~/.config/{Code,Cursor,Slack,discord,obsidian,Signal}/{Cache,Code Cache,GPUCache,CachedData,…}` |
| SAFE | Dev caches | yarn, pnpm metadata (not `dlx`), pip, Poetry `cache`+`artifacts` (never `virtualenvs`), go-build, pre-commit, ruff, mypy, sccache, zig, composer, prisma, electron, node-gyp, eslint, prettier, vite, webpack, terraform, gitlab-runner, mise, TypeScript (editors not running), gcloud logs |
| SAFE | uv cache | runs `uv cache prune` |
| SAFE | Thumbnails, WebKitGTK HTTP/media cache, Thunderbird `cache2` | |
| SAFE | AUR build caches | `~/.cache/{yay,paru}` (pacman/makepkg not running) |
| SAFE | Trash | `~/.local/share/Trash/{files,info}/*` |
| REVIEW | Mesa / NVIDIA / Steam shader caches | games stutter while they rebuild |

Never touched on Linux: XDG base folders themselves, `keyrings`, `~/.config/systemd`, `autostart`, Flatpak app data in `~/.var/app` (only each app's `cache` subfolder), `/nix/store`, `/snap`.

### Windows (`rules/windows.toml`)

| Tier | Rule | Path |
|---|---|---|
| SAFE | Temp files | files in `%TEMP%` older than 7 days |
| SAFE | Crash dumps, error reports | `%LOCALAPPDATA%\CrashDumps`, `...\Microsoft\Windows\WER\{ReportArchive,ReportQueue}` (7 days) |
| SAFE | Browser caches (Chrome, Edge, Brave, Vivaldi) | `%LOCALAPPDATA%\<vendor>\User Data\<profile>\{Cache,Code Cache,GPUCache,Dawn*}` and root shader caches; Firefox `Profiles\*\cache2` |
| SAFE | Electron apps | `%APPDATA%\{Code,Code - Insiders,Cursor,Slack,discord,Microsoft\Teams}\{Cache,Code Cache,GPUCache,CachedData,CachedExtensionVSIXs}` |
| SAFE | Dev caches | `%LOCALAPPDATA%\{npm-cache\_cacache,Yarn\Cache,pip\Cache,pypoetry\Cache,NuGet\v3-cache,NuGet\plugins-cache,electron\Cache,node-gyp\Cache,go-build,Microsoft\TypeScript}`, `%APPDATA%\{gcloud\logs,terraform.d\plugin-cache}`, Visual Studio `ComponentModelCache` (devenv not running) |
| SAFE | Recycle Bin | runs `Clear-RecycleBin -Force` |
| REVIEW | DirectX / NVIDIA / AMD / Intel shader caches, Android SDK system images, old installers in Downloads (`.exe .msi .zip .iso`) | |

Never touched on Windows: `C:\Windows`, `Program Files`, Defender, your profile root, `AppData` roots, `%LOCALAPPDATA%\Packages` root, JetBrains Toolbox.

---

## 5. Project artifact rules (`[projects]` in `rules/common.toml`)

**Roots scanned** (missing ones are skipped): `~/www ~/dev ~/Projects ~/GitHub ~/Code ~/Workspace ~/Repos ~/Development ~/Developer ~/source/repos ~/src ~/.codex/worktrees ~/.claude/worktrees`, plus `--projects DIR`. Max depth 6. Never inside `.git`, `Library`, `AppData`, Trash, cloud-synced folders.

**Targets:** `node_modules target build dist venv .venv __pycache__ .pytest_cache .mypy_cache .ruff_cache .tox .nox .gradle .terragrunt-cache .next .nuxt .output obj .turbo .parcel-cache .dart_tool .zig-cache zig-out .angular .svelte-kit .astro coverage DerivedData Pods .cxx .expo .build`. `bin/` and `vendor/` are never targets (too often real source).

A target is offered only when **all** hold:

1. **Evidence beside it:** `node_modules` ↔ `package.json`; `Pods` ↔ `Podfile`; `venv` has `pyvenv.cfg`; generic names (`build`, `dist`, `target`, `obj`, `coverage`) need a project file (`package.json Cargo.toml go.mod pyproject.toml pom.xml build.gradle *.csproj *.sln Package.swift Makefile` …). Self-evident: `__pycache__ .pytest_cache .next .turbo .dart_tool` …
2. **Not source:** no git-tracked file inside, no nested `.git`.
3. **Not in use:** no running process has its working folder in the project (macOS `lsof`, Linux `/proc`; Windows cannot tell, so only the age rule applies there).
4. **Idle 7+ days:** nothing modified for 7 days. `node_modules` is judged by its install records (`.package-lock.json`, `.modules.yaml`, lockfiles), because npm stamps package files with a 1985 date.

---

## 6. Writing rules

Rule files are TOML. Built-ins live in `rules/`; yours go in `<config>/rules/*.toml` (`clean_dump paths` shows where) and load after the built-ins.

```toml
schema = 1                 # newer schema than the program knows → file skipped, others still load
platforms = ["linux"]      # default for this file: "*", "posix", "macos", "linux", "windows", or any new name

[protect]                  # merged across all files that apply
trees    = ["~/important"] # never delete these or anything below
exact    = ["~/.cache"]    # never delete these exact folders (their children may go)
segments = ["Login Data"]  # any path containing these components
keywords = ["1password"]   # any path containing this text

[[rule]]
id       = "user.my-tool-cache"     # unique; same id as a built-in replaces it
tier     = "safe"                   # safe | project | review
category = "Developer caches"       # tree group
label    = "My tool cache"
root     = "${XDG_CACHE_HOME:-~/.cache}/my-tool"   # or a list; globs allowed
select   = "children"               # self | children | glob | files | vscode-obsolete
owners   = ["my-tool", "cmd:my-tool-daemon"]       # proc: / bundle: / cmd: / lock:
exclude  = ["models"]               # never offer these names
```

| Field | Meaning |
|---|---|
| `select` | `self` = the root itself; `children` = each entry in root (root kept); `glob` = `patterns` relative to root; `files` = every file below root; `vscode-obsolete` = what `.obsolete` marks |
| `patterns`, `include`, `exclude`, `type`, `max_depth` | narrow the candidates (`type` = any / file / dir) |
| `min_age_days`, `min_size_mb`, `keep_newest`, `keep_link` | age, size and version filters |
| `owners`, `owner_from_name`, `owner_name_strip`, `lock_mirror` | running-app checks (`lock_mirror` may use `{name}`) |
| `action = "command"`, `command`, `requires`, `requires_ok` | let the tool clean itself (`brew cleanup`, `uv cache prune`) |
| `provider` | code-backed rule (`projects`, `mac-unavailable-simulators`) |
| `deletable = false` | list only, never selectable |
| `matrix = [{app="Chrome"}, …]` | expand one rule per entry, substituting `{app}` |
| `enabled = false`, top-level `disable = ["id"]` | switch rules off |

**Never breaks the rest:** unknown keys, bad values, unknown selectors or providers disable that one rule with a warning; `clean_dump rules --check` validates every file for every platform.

### Adding a platform

1. Add `rules/<name>.toml` with `platforms = ["<name>"]`.
2. Optional: subclass `Platform` in `cleandump/platforms.py` (process list, locks, links) and add it to `REGISTRY`. Without one, generic POSIX behaviour is used.
3. Run `clean_dump rules --check`.

Existing platforms are untouched: each file and rule only applies where its `platforms` say.

---

## 7. Safety summary

- Deletion only through your explicit selection and typing `yes`; `--dry-run` never deletes.
- Every guard runs again right before each delete, plus the "same folder" identity check.
- Deletion never follows links and never crosses into another disk.
- Every action is logged (TSV) in the state folder: `clean_dump paths`.
- Caches are deleted directly (moving a cache to the Trash frees nothing).

## Project layout

```
clean_dump            launcher for macOS / Linux
clean_dump.cmd/.ps1   launchers for Windows
rules/                rule data: common.toml (all), posix.toml (macOS+Linux), macos/linux/windows.toml
cleandump/
  platforms.py        everything OS-specific: process list, locks, links, config folders
  rules.py            loads + validates rule files (a bad rule disables only itself)
  guards.py           the KEEP guards (section 3)
  selectors.py        how a rule picks entries: self, children, glob, files, vscode-obsolete
  providers.py        code-backed rules: projects, mac-unavailable-simulators
  scanner.py          runs rules, applies guards, sizes in parallel, filters by age/size
  deleter.py          the only code that removes anything; re-checks every guard first
  tui.py, term.py     interactive tree; raw keys on POSIX (termios) and Windows (msvcrt)
  report.py, cli.py   --report / --json / rules / paths
tests/                python3 -m unittest (run inside tests/)
docs/screenshots/     README screenshots; docs/make_screenshots.py regenerates them
```

## Testing

```
cd tests && python3 -m unittest -v
```

The tests build fake home folders in the temp folder (set `CLEAN_DUMP_KEEP_FIXTURES=1` to keep them).
UI tests drive the tree with scripted keys and a recording fake deleter; deleter tests only run
dry-run and refusal paths. No test removes a real file.

## Contributing

Reports of anything clean_dump lists that is not junk are the most valuable contribution; new rules
for Linux and Windows come next. See [CONTRIBUTING.md](CONTRIBUTING.md), and
[SECURITY.md](SECURITY.md) for private reports. Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Credits

The rule lists and several guards are distilled from [Mole](https://github.com/tw93/Mole) by tw93
(GPL-3.0), from its macOS, `linux` and `windows` branches. clean_dump is an independent Python
implementation; it is not affiliated with or endorsed by Mole.

## License

[GPL-3.0](LICENSE). Because the rules derive from Mole, which is GPL-3.0, clean_dump is GPL-3.0 too.
