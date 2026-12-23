# Dotfiles — chezmoi sync for the Omarchy bar

[Русский](README.ru.md)

Shows in the bar whether your [chezmoi](https://www.chezmoi.io) dotfiles are in step with their repo:

- **↑3**: this machine has 3 changes that are not in the repo yet
- **↓2**: the repo has 2 saves from another machine that are not applied here
- nothing: all is saved

![Dotfiles](preview.png)

| English | Русский |
|---|---|
| ![the popup](docs/preview-en.png) | ![окно](docs/preview-ru.png) |

The popup lists the files, the incoming saves, the last saves and when the repo was checked. Three
buttons run in a floating terminal, so chezmoi can still ask you things:

| Button | Key | What it runs |
|---|---|---|
| Send | `s` | re-adds the files edited here (`chezmoi re-add -- <those files>`), adds new files in watched folders, asks whether to take files deleted here out of the repo (`chezmoi forget`), commits `sync from <host>`, rebases on the other machine's saves if needed, pushes |
| Apply | `a` | Fetches the repo, lists the files that will change and applies them on a yes. Template code, AI agent files, downloads and scripts from the repo each have their own question, see [What Apply asks](#what-apply-asks) |
| Changes | `d` | your edits (`chezmoi diff --reverse`), then what came from the repo |

`Enter` runs the stressed button, `r` checks again (the keys work on a Russian layout too). A click on
a file opens it in its app (`xdg-open`); **Compare**, on hover, puts the repo's version beside it in
Meld, VSCodium or VS Code. **Right click on a file** takes the repo's version of that file only: a
terminal shows the difference and asks before replacing it. A file you edited that the other computer
changed too is marked "in the repo too" before you press Send (its newer version comes with Apply). Right click on the bar icon checks again.

## Install

```bash
omarchy plugin add https://github.com/ismoil77/omarchy-dotfiles.git --enable
```

(or copy the folder to `~/.config/omarchy/plugins/ismoil.dotfiles/`, run
`omarchy-shell shell rescanPlugins`, then `omarchy plugin enable ismoil.dotfiles`).

Plugins run unsandboxed inside the shell — read the code first; it is small. On its own the widget
only looks: `chezmoi status`, `chezmoi unmanaged`, `git log`, and `git fetch` (which updates the repo's
remote refs). Your files and the repo's contents change only when you press Send or Apply, and those
run in a terminal you can see. Update with `omarchy plugin update ismoil.dotfiles`.

## Remove

```bash
omarchy plugin remove ismoil.dotfiles
```

Nothing else is left behind: the last state is kept only in `$XDG_RUNTIME_DIR/ismoil-dotfiles/` (gone
at logout; shared by the bars of all monitors, owner-only). Your chezmoi setup and repo are untouched.

## First run

The command above is the whole installation. If chezmoi is not on this computer yet, or no repo is
connected, the popup shows the step and a button for it:

1. **Install chezmoi** — runs Omarchy's package command in a terminal (asks for your password).
2. **Connect a repo** — paste your dotfiles repo's address, or start an empty one. Nothing on this
   computer changes until you press Apply.

## Needs

- `chezmoi` (the widget offers to install it) and, for syncing between machines, a repo with a remote
- `git`, `python3`; **install `gitleaks`**: Send then scans the whole repo before every commit and
  stops on a found secret. Without it only new files are checked (see below), and Send lists the
  edited files and asks before sending them unscanned.

## New files in folders

`chezmoi status` sees edits to files it manages, not new files. List the folders where a new file
should count as "not sent" (skills, commands, notes) in your chezmoi data, for example
`~/.local/share/chezmoi/.chezmoidata/dotfiles.toml`:

```toml
[dotfiles]
watch = ["~/.claude/skills", "~/.claude/commands"]
```

Send adds those new files with `chezmoi add --secrets=error`, so a new file that looks like a secret
is refused and nothing is sent (chezmoi itself only warns by default). Edits to files already in the
repo are checked by gitleaks only. A name with a newline or another control character is never
added: chezmoi 2.74 would split it into other paths. A watched folder must be inside the home folder (never the home folder itself). Every new path must
lie inside a watched folder. For new and edited files alike, every folder on the
way (and inside a new folder) must be yours alone — not writable by group or others, not a link — or
the file is skipped with a message, and the popup marks it "shared folder: not sent" beforehand.

## What Apply asks

Up to five questions, each only when there is something to ask about. The default is always no.

1. **Code that runs on reading.** chezmoi runs templates, `modify_` scripts and `.chezmoi*` files as
   soon as it reads the repo, even for `chezmoi status`. New code of this kind is shown before it is
   pulled. On a no nothing is pulled, so the popup's background checks cannot run it either. Send asks
   the same when it has to bring in the other computer's saves, and so does "Connect a repo".
   If a template here can use other files of the repo (`include`, `output`, `modify_` scripts), changes
   to those files are shown too. Submodules are never downloaded: run `git submodule update --init` in
   the repo yourself if you trust them.
2. **Files.** The list of what will change.
3. **AI agent files.** The difference in files that tell an AI agent what to do or what it may run:
   `~/.claude`, `~/.agents`, `~/.codex`, `~/.gemini`, `~/.cursor` and similar folders, `CLAUDE.md`,
   `AGENTS.md`, `SKILL.md`, `mcp.json`. The list goes by name, so an agent it does not know is
   treated as an ordinary file.
4. **Downloads.** What `.chezmoiexternal` brings from other places: git repos, archives, files. You see
   the files with the addresses, not what is behind them, so AI agent files inside are possible. A git
   repo already downloaded is not refreshed: use `chezmoi apply --refresh-externals` for that.
5. **Scripts.** Shown in full before they run.

If a preview cannot be shown, Apply stops there without asking.

Code already in your local repo is not asked about again.

## Deleted files

When you delete a file here, Send lists it and asks whether to remove it from the repo too. Answer no
and it stays in the list; Apply would bring it back. A yes deletes nothing on your other computers:
the file stays there, and if it lies in a watched folder, a Send from that computer adds it again.
Old versions stay in the git history.

## Hook

`DOTFILES_SAVE=1` is set while Send runs. A chezmoi `status` pre-hook can test it to refresh generated
files (a package list, an export) just before a Send and at no other time.

## Settings

| Setting | Default | |
|---|---|---|
| `fetchMinutes` | 10 | how often `git fetch` asks the repo; opening the popup asks too |
| `interval` | 120 | how often (seconds, at least 30) `chezmoi status` checks this machine; no network |
| `language` | auto | `en`, `ru`, or the system locale |
| `textSize` | Normal | Normal, Large, Extra large |
| `animations` | true | |
| `chezmoi` | empty | path to the binary when it is not on PATH |

IPC: `omarchy-shell ismoil.dotfiles toggle | refresh | send | apply`.

## Tests

```bash
tests/run.sh   # Python: parsers, and Send/Apply between two sandbox machines with real chezmoi and git
               # Node: texts and logic; Qt: the libraries in Qt's engine; omarchy plugin validate
```

## License

MIT
