<div align="center">

# overleaf-sync

**Two-way sync between Overleaf and a folder on your computer.**

Write LaTeX in your own editor, keep the folder in Git, work on a plane,
and your co-authors on Overleaf still see every change.
No paid Overleaf plan, no Dropbox, no Git bridge.

[![PyPI](https://img.shields.io/pypi/v/overleaf-sync?color=4f8a3c&label=PyPI)](https://pypi.org/project/overleaf-sync/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-4f8a3c)](https://pypi.org/project/overleaf-sync/)
[![CI](https://github.com/moritzgloeckl/overleaf-sync/actions/workflows/ci.yml/badge.svg?branch=master&event=push)](https://github.com/moritzgloeckl/overleaf-sync/actions/workflows/ci.yml)
[![Downloads](https://img.shields.io/pypi/dm/overleaf-sync?color=4f8a3c)](https://pypistats.org/packages/overleaf-sync)
[![License: MIT](https://img.shields.io/pypi/l/overleaf-sync?color=4f8a3c)](LICENSE)
[![Made in Austria](https://img.shields.io/badge/Made%20in-Austria-%23ED2939.svg)](#)

[Installation](#installation) · [Quick start](#quick-start) · [Logging in](#logging-in) · [Syncing](#syncing) · [Troubleshooting](#troubleshooting)

<img src="https://raw.githubusercontent.com/moritzgloeckl/overleaf-sync/master/docs/demo/demo.gif" alt="Running ols in a project folder: a file changed on Overleaf is downloaded, two local changes are uploaded, and for main.tex, which changed on both sides, ols asks which version to keep" width="780">

</div>

## Why overleaf-sync?

- 🔁 **Really two-way**: local edits go up, your co-authors' edits come down, all in a single `ols` run.
- 🛡️ **Never overwrites blindly**: every file's last synced state is remembered. If a file changed on both sides, you decide.
- 🆓 **Works with free accounts**: no premium plan needed, on overleaf.com and on [self-hosted Overleaf](#self-hosted-overleaf-servers).
- 🔐 **Never sees your password**: you log in on Overleaf's own page, or [reuse your browser's session](#login-with-your-browsers-session). Only the session cookie is kept.
- 🧰 **Your tools, your workflow**: anything that works on files (VS Code, Vim, Emacs, Git, grammar checkers, your own scripts) works on your project.
- 🙈 **Keep junk out**: `.aux`, `.log` and other build files stay local with an [`.olignore`](#excluding-files-olignore).

## Installation

overleaf-sync needs Python 3.11 or newer and is available on [PyPI](https://pypi.org/project/overleaf-sync/):

```sh
pip install "overleaf-sync[gui]"
# or, as an isolated tool:
pipx install "overleaf-sync[gui]"
```

The `gui` extra installs the login window (Qt via PySide6). Without it, everything works except the login window; log in with [`ols login --cookie`](#login-without-the-login-window) instead.

The command is called `ols`. If another program named `ols` is already on your `PATH`, use `overleaf-sync` instead; it is the same command.

## Quick start

1. Create the project on [Overleaf](https://www.overleaf.com/project), e.g. `thesis` (overleaf-sync can't create projects).
2. Create a folder with the same name and go there:
   ```sh
   mkdir thesis && cd thesis
   ```
3. Log in once (opens Overleaf's login page in a small window):
   ```sh
   ols login
   ```
4. Sync:
   ```sh
   ols
   ```

That's it. Run `ols` again whenever you want to sync. If the folder name differs from the project name, pass the project name with `-n "My Project"`.

> [!TIP]
> Logging in with Google or another single sign-on? Skip the login window and reuse your browser's session: [`ols login --browser`](#login-with-your-browsers-session).

## Logging in

```
ols login [--auth-file PATH] [--server URL] [--browser [NAME] | --cookie]
```

`ols login` opens Overleaf's real login page in a small window. You log in there, as in a browser (including captchas), and your password goes directly to Overleaf. overleaf-sync then stores only the session cookie and the CSRF token in `.olauth` in the current folder. The file is readable only by you and is never synced to Overleaf. Use `--auth-file` to keep it somewhere else; all commands accept the same option.

> [!IMPORTANT]
> Keep `.olauth` private: anyone with this file can access your Overleaf account until the session ends. To end it, use *Clear sessions* in your Overleaf account settings (if you logged in with `--browser` or `--cookie`, logging out in that browser works too).

### Login with your browser's session

The login window is a separate browser that doesn't know your normal browser's session, so you have to log in there again, e.g. with your Google account. If you're already logged in to Overleaf in your browser, reuse that session instead:

```sh
pip install "overleaf-sync[browser]"
ols login --browser chrome
```

Supported browsers: `chrome`, `firefox`, `edge`, `brave`, `chromium`, `vivaldi`, `opera`, `opera_gx`, `arc`, `librewolf` and `safari`. All profiles of the browser are searched (e.g. a work and a personal Chrome profile). `ols login --browser` without a name tries the browsers in the order above and uses the first one that is logged in; to use another browser, name it. If more than one Overleaf account is logged in in that browser's profiles, you choose which one to use:

```
Found 2 Overleaf sessions:
  1) me@gmail.com (chrome, profile "Personal")
  2) me@university.edu (chrome, profile "University")
Which one should be used? [1]:
```

The same account logged in in several places is listed once. Without a terminal (e.g. in a script), the first one is used and the others are listed. overleaf-sync reads only Overleaf's session cookies from the browser (via [browser-cookie3](https://github.com/borisbabic/browser_cookie3)), checks that they work, and stores them in `.olauth` like the login window does. This also works for single sign-on accounts and self-hosted servers (`--server`), and doesn't need the `gui` extra.

<details>
<summary><b>macOS Keychain, Safari and Windows notes</b></summary>

Some browsers protect their cookies: on macOS, Chromium-based browsers ask for your Keychain password (once for each browser `ols login --browser` opens), and Safari needs *Full Disk Access* for the terminal. In the Keychain dialog, click **Allow**, not *Always Allow*: *Always Allow* adds `/usr/bin/security` to the access list of the browser's Keychain entry, and from then on any program can read the browser's cookie key through it without asking. Chrome and Edge on Windows encrypt their cookies so that only the browser itself can read them; use Firefox there, or copy the cookie yourself as described below.

</details>

### Login without the login window

On a server without a display, if PySide6 can't be installed (e.g. on older Linux distributions), or if the login window doesn't work for your account (e.g. single sign-on via ORCID or your institution), log in with the session cookie of your normal browser:

1. Log in to Overleaf in your browser.
2. Open the developer tools → *Application* (Firefox: *Storage*) → *Cookies* → `https://www.overleaf.com`, and copy the value of `overleaf_session2` (on a self-hosted server: `overleaf.sid`).
3. Run `ols login --cookie` and paste the value at the hidden prompt, or provide it in the `OLSYNC_COOKIE` environment variable.

This doesn't need the `gui` extra.

## Syncing

```
ols [-l | -r] [-n NAME] [-p PATH] [-i OLIGNORE] [--auth-file PATH] [--server URL] [-v]
```

| Option | Meaning |
|---|---|
| *(none)* | Two-way sync (see below) |
| `-l`, `--local-only` | Only sync local files to Overleaf |
| `-r`, `--remote-only` | Only sync files from Overleaf to the local folder |
| `-n`, `--name` | Project name, if it differs from the folder name |
| `-p`, `--path` | Sync folder, if it isn't the current folder |
| `-i`, `--olignore` | Path of the [`.olignore`](#excluding-files-olignore) file (default: `.olignore` in the sync folder) |
| `--auth-file` | Login file (default: `.olauth` in the current folder) |
| `--server` | [Self-hosted Overleaf server](#self-hosted-overleaf-servers) |
| `-v`, `--verbose` | Show details when something goes wrong |

### Two-way sync

overleaf-sync remembers what every file looked like after the last sync, in `.olsync-state.json` in the sync folder (it stays local). That way it knows on which side a file changed:

| The file … | What `ols` does |
|---|---|
| changed locally | ⬆️ uploads it to Overleaf |
| changed on Overleaf | ⬇️ downloads it |
| changed on both sides | ❓ asks: keep the local version, keep the Overleaf version, or skip it (skipped files come up again next time) |
| is new on one side | ➡️ copies it to the other side |

On the very first sync there's no history yet, so you're asked about every file that differs between your folder and Overleaf.

### One-way sync (`-l`, `-r`)

These use the same history: a file is only overwritten without asking if the other side didn't change it since the last sync. They also handle files deleted on one side: you can delete them on the other side as well, restore them, or ignore them. (Two-way sync never deletes files.)

<details>
<summary>Example output of a two-way sync</summary>

```
Syncing files between [local] and [remote]
========================================

[DOWNLOAD] Following file(s) downloaded from [remote]
	chapters/intro.tex

[UPLOAD] Following file(s) uploaded to [remote]
	chapters/results.tex
	main.tex

[SYNC] Following file(s) are up to date
	figures/plot.png

✅  Synced files between [local] and [remote]
```

</details>

### Excluding files (`.olignore`)

Put [`fnmatch`](https://docs.python.org/3/library/fnmatch.html) patterns, one per line, into a file called `.olignore` in the sync folder to keep local files off Overleaf, e.g. build output:

```gitignore
*.aux
*.log
out/*
```

To exclude a folder, use `folder/*` (not `folder/`). Patterns starting with `./` work too. Files and folders starting with a dot (like `.olauth`, `.olsync-state.json` or `.git`) are never uploaded.

## Other commands

**`ols list`** lists your projects, most recently changed first:

```
$ ols list
10/24/2026, 13:45:12 - thesis
09/21/2026, 01:23:45 - Paper draft
```

**`ols download`** compiles the project on Overleaf and saves the PDF (`--download-path` to choose the folder, `-n` for the project name).

## Self-hosted Overleaf servers

overleaf-sync works with self-hosted Overleaf servers too. It is tested against Overleaf Community Edition; Server Pro shares its code and should work as well, but is untested. Log in with the server's URL:

```sh
ols login --server https://overleaf.example.com
```

The server is stored with the login, so `ols`, `ols list` and `ols download` use it automatically. `--server` works on every command, and the `OLSYNC_SERVER` environment variable sets it too. For `ols login --cookie --server …`, copy the cookie `overleaf.sid` (`sharelatex.sid` on versions before 5).

## Troubleshooting

- **"Your Overleaf session has expired"**: sessions end after a while, or when they're cleared in your Overleaf account settings. Run `ols login` again.
- **"… was created by an older version of overleaf-sync"**: the login format changed in 2.0. Run `ols login` again.
- **"Overleaf's rate limit was reached"**: Overleaf limits how many requests you can make per minute (e.g. project downloads). overleaf-sync already waits and retries; if it still fails, wait a minute.
- **"Project could not be queried"**: check the project name (`ols list`), or pass it with `-n`.
- **"Multiple active projects are named …"**: overleaf-sync finds projects by name and won't guess between projects with the same name. Rename one of them in Overleaf (or archive it).
- **The login window doesn't open or crashes**: Qt can conflict with other Qt installations (e.g. Anaconda's). Install overleaf-sync in a fresh virtual environment based on a non-conda Python, or use [`ols login --cookie`](#login-without-the-login-window).
- **`ols: no description file specified`** or other unexpected output: another program called `ols` is on your `PATH`. Use `overleaf-sync` instead.
- **A change you just made in Overleaf's web editor isn't picked up**: give Overleaf a moment to save it, then sync again.
- **Something else**: run the command with `-v` and [open an issue](https://github.com/moritzgloeckl/overleaf-sync/issues) with the output. overleaf-sync uses Overleaf's website like a browser does, not an official API, so changes on Overleaf's side can break it.

<details>
<summary><b>Migrating from 1.x</b></summary>

- Python 3.11 or newer is required.
- Install with `pip install "overleaf-sync[gui]"`; the login window is now an optional extra.
- Run `ols login` once more: the login file is now stored in a safer format.
- `--store-path` is now called `--auth-file` (the old name still works for now, and `ols login --path` too).
- The first two-way sync asks about every file that differs between your folder and Overleaf, because there's no sync history yet. After that, only real conflicts are asked about.

</details>

## Contributing

Pull requests and issues are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup and the tests, and [CHANGELOG.md](CHANGELOG.md) for what changed. If overleaf-sync saves you time, a ⭐ helps others find it.

<a href="https://github.com/moritzgloeckl/overleaf-sync/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=moritzgloeckl/overleaf-sync" alt="Contributors">
</a>

## Disclaimer

**overleaf-sync is an unofficial, independent project.** It is not affiliated with, endorsed, sponsored, authorized or maintained by Overleaf or its owners. "Overleaf" and all other product and company names are trademarks or registered trademarks of their respective owners; they are used here only to identify the service this tool works with.

- **Unofficial interface.** overleaf-sync uses Overleaf's website the way a browser does, not an official API. Overleaf can change its website at any time, and overleaf-sync may then stop working or behave unexpectedly.
- **Your account, your responsibility.** You use overleaf-sync with your own account and are responsible for complying with the terms of service of the Overleaf server you use (overleaf.com or a self-hosted server).
- **Keep backups.** overleaf-sync writes and overwrites files on both sides, and in one-way mode deletes them after asking. Keep backups of important work, e.g. a Git repository of the local folder, and Overleaf's project history.
- **Your data.** overleaf-sync sends your files and your session only to the Overleaf server you use. It stores the session in `.olauth` on your computer and collects no telemetry.

THIS SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. TO THE MAXIMUM EXTENT PERMITTED BY APPLICABLE LAW, IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, INCLUDING LOSS OF DATA, LOSS OF ACCESS TO AN ACCOUNT OR ANY CONSEQUENCES UNDER A THIRD PARTY'S TERMS OF SERVICE, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OF OR OTHER DEALINGS IN THE SOFTWARE. NOTHING IN THIS DISCLAIMER EXCLUDES OR LIMITS ANY LIABILITY THAT CANNOT BE EXCLUDED OR LIMITED UNDER APPLICABLE LAW. THE FULL TERMS ARE IN THE [MIT LICENSE](LICENSE).
