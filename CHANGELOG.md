# Changelog

## 1.5.7

- Everything that comes from the repo is shown and needs a yes before it reaches the local repo, not only templates and the files they use. A template, a chezmoi hook or a link that exists only on this computer could run an updated file of the repo before it was shown. This means one more question in Apply, and in Send when the other computer has sent something.

## 1.5.6

- The widget no longer downloads submodules. Nobody has seen their files, and chezmoi would run templates in them.
- Externals (`.chezmoiexternal`: other git repos, archives, files) have their own question in Apply, with the files that name their addresses. Before, an external repo could bring AI agent files in under the general question.
- If a preview fails or comes out incomplete, Apply stops there and does not ask.
- When a template or a `modify_` script can use other files of the repo, changes to those files are shown as code too.

## 1.5.5

- Code that chezmoi runs while reading the repo (templates, `modify_` scripts, `.chezmoi*` files, submodules) is shown before it is pulled. On a no it stays out of the local repo, so the popup's own checks cannot run it either. Apply, Send and the first "Connect a repo" all ask.
- Files for AI agents (`~/.claude`, `~/.codex`, `AGENTS.md`, MCP settings and the like) have their own question in Apply, with the difference shown.
- Send takes a watched folder that the repo has nothing of yet. Before, it skipped the whole folder.
- Send adds new files before it asks about deleted ones, and names new files it left out.
- Control characters in text from the repo are replaced before it is printed, so they cannot hide a line in the terminal.

## 1.5.4

- Files deleted on this computer no longer stay in "Not sent" forever: Send lists them and, on a yes, takes them out of the repo too. The default is no.
- Send now sends a folder's changed permissions. Before, it skipped them without a word.
- If something is still different after a Send, the terminal names it under "Sent ✓".
- A deleted folder is one row in the list, and its files are no longer marked "shared folder: not sent".

## 1.5.3

- Apply no longer runs `chezmoi update` in one go. It pulls, lists the files that will change and applies them only after a yes. Scripts that came from the repo are shown in full and run only after a second, separate yes; the default is no.

## 1.5.2

- Kit 2.9.1: hovering a button no longer makes it look pressed for a moment.

## 1.5.1

- Kit 2.9.0: the square and the icon in the header are the same size in all my widgets, and the name stands level with the status.

## 1.5.0

- A file edited here that the other computer changed too is marked "in the repo too" before you press Send, so a clash is not a surprise.
- The header stays two lines when there is something both to send and to apply.
- Right click on a file takes the repo's version of that one file: the difference is shown in a terminal and it asks first. No other file is touched.

## 1.4.9

- Kit 2.8.2: the big figure no longer touches the switch beside the name.

## 1.4.8

- Kit 2.8.1: the switch beside the name keeps its top edge.

## 1.4.7

- Kit 2.8.0.

## 1.4.6

- Kit 2.7.3: no binding loop in the header.

## 1.4.5

- Kit 2.7.1: two lines beside the big figure no longer run under the chip.

## 1.4.4

- Kit 2.7.0: no third line in the header. The state stands beside the big figure, not on a third line.

## 1.4.3

- The open popup keeps its place when a label on the bar (this widget's or a neighbour's) changes
  width; kit 2.5.0.

## 1.4.2

- The header icon is as tall as the name and the big figure together, one block with them; kit 2.4.0 (checked with check-style.sh).

## 1.4.1

- Omarchy 4.6: the bar button adds the label's width itself, so the widget no longer adds it too.

## 1.4.0 — nothing jumps

- Hovering a file swaps its kind for the Compare button in the same place: the path beside it no
  longer re-elides and jumps.
- The popup is the family's width (420) and its scrolled edges fade softly; kit 2.3.0.

## 1.3.0

- **First run in the widget.** Without chezmoi, or without a repo, the popup shows the step to take
  and a button for it: *Install chezmoi* (through Omarchy's package command, in a terminal), then
  *Connect a repo* (paste its address, or start an empty one). Nothing is applied until you press
  Apply. `omarchy plugin add … --enable` is the whole installation; no setup before enabling.

## 1.2.1

- A landscape banner as the marketplace preview (the card crops a strip from the centre, a tall popup
  screenshot showed only its blurred top); a shorter description that says what the widget is first;
  the README shows the popup in both languages.

## 1.2.0 — family look and audit

- The family look (kit 2). The popup is built the first time it opens. Shortcuts work on a Russian layout.
- **After the first Send the widget polled every 3 s forever** (a binding on the clock never
  re-evaluated). It is a flag with a timer now, and only Send and Apply start it.
- Both bars share one reading under a lock, and one `git fetch` serves both.
- Send: a failed `chezmoi status`/`unmanaged` stops it instead of reading as "nothing to send"; without
  gitleaks it lists the edited files and asks before sending them unscanned; a watched folder must be
  inside the home folder; paths are read absolute, so a custom destination works.
- A file Send will leave out (a folder on its way is not yours alone) is marked in the popup and not
  counted in ↑.
- Compare keeps the repo's version in `$XDG_RUNTIME_DIR`, removes it when the window closes, and falls
  back to the right diff direction. Opening and comparing run without a shell parsing the path.
- The repo name never shows credentials (`@` in a password, a `?query`); odd line breaks in a file name
  no longer forge rows; the shared state folder is used only when it is the user's alone.
- A file deleted here is not offered to open or compare. Removed unused texts.

## 1.1.3

- Security (marketplace review): Send no longer runs a bare `chezmoi re-add`. It re-adds only the
  files `chezmoi status` reports as edited here, and only when every folder from the home folder down
  to the file is the user's own, not writable by group or others, and not a link — the same rule new
  files already had. Others are skipped with a message.
- `DOTFILES_SAVE=1` is set during a Send, so a chezmoi `status` pre-hook can refresh generated files then only.

## 1.1.2

- Security (marketplace review): a new file is added only when every folder from the home folder down
  to it, and every folder inside a new folder, is the user's own, not writable by group or others, and
  not a link — nobody else can swap one for a link between the check and chezmoi's read. Others are
  skipped with a message.

## 1.1.1

- Security (marketplace review): Send reads new file names NUL-separated, never adds a name with a
  control character (chezmoi 2.74 splits a path at a newline itself), and keeps only paths inside a
  watched folder. New files are added with `--secrets=error`; without gitleaks Send says edits are not
  scanned. git runs in the repo folder instead of `git -C` (no path on a command line).

## 1.1.0 — 2026-11-14

- New look from kit 1.2: lists in cards, the state in a tinted square (green saved, yellow to do,
  red error), theme colours followed live.
- Lighter: this machine is checked every 2 minutes (was 30 s); opening the popup and a button's
  terminal still check at once and every 3 s for a while.

## 1.0.0 — 2026-11-14

First release: bar state ↑/↓, popup with files, incoming saves, last saves, repo check; Send, Apply, Changes in a terminal; en/ru.
