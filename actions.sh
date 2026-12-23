#!/usr/bin/env bash
# What the Dotfiles widget's buttons run, in a terminal so chezmoi can ask.
#   actions.sh install          install chezmoi (first run)
#   actions.sh setup            connect a dotfiles repo, or start an empty one (first run)
#   actions.sh save             re-add edits, add new files in dotfiles.watch, take files
#                               deleted here out of the repo on a yes, commit, push
#   actions.sh apply            fetch the repo; new template code is shown and pulled only on
#                               a yes; then files, AI agent files and scripts, each on its own yes
#   actions.sh diff             what is not saved here, then what came from the repo
#   actions.sh diff local PATH  one file: the edit made on this machine
#   actions.sh diff pending PATH  one file: what apply would write
#   actions.sh compare local|pending PATH   the repo's version beside the file on disk, in
#                               Meld, VSCodium or VS Code (no terminal); a
#                               coloured diff in a terminal when none is installed
#   actions.sh take PATH        one file: put the repo's version here, after showing
#                               the difference and a yes; no other file is touched
# DOTFILES_LANG=ru switches the messages to Russian. CHEZMOI=path picks the binary.
set -uo pipefail

ru() { [[ ${DOTFILES_LANG:-} == ru ]]; }
say() { if ru; then printf '%s\n' "$2"; else printf '%s\n' "$1"; fi; }
fail() { say "$1" "$2" >&2; exit 1; }
yes_to() { local answer; read -rp "$(say "$1 [y/N] " "$2 [y/N] ")" answer || answer=; [[ $answer == [yYдД]* ]]; }
# Text from the repo, without the control characters that could hide a line of
# it in the terminal (tab and newline stay, UTF-8 letters too).
plain() { LC_ALL=C sed -E 's/\xc2[\x80-\x9f]/?/g; s/[\x01-\x08\x0b-\x1f\x7f]/?/g'; }

# show N COMMAND...: prints a diff before a question about it. False when the
# command fails or shows fewer than N files (a diff setting can hide some):
# then there must be no question. Lines of a file never start with "diff --git".
show() {
  local want=$1 out ok=1
  shift
  out=$(mktemp) || return 1
  if "$@" > "$out" && (($(grep -ac '^diff --git ' "$out") >= want)); then plain < "$out" && ok=0; fi
  rm -f "$out"
  return "$ok"
}

# Files of the repo that can run a command as soon as chezmoi reads it, so even
# `chezmoi status` does: templates, modify_ scripts, everything named .chezmoi*
# (template parts, data, ignore, externals, config) and submodules.
runs_when_read() {
  [[ $1 == *.tmpl || $1 == *.tmpl.* || $1 =~ (^|/)\.chezmoi || $1 =~ (^|/)([a-z]+_)*modify_ || $1 == *.gitmodules ]]
}

# Whether code in tree $2 can use files that are not code by name: a template
# that includes or runs another file, or a modify_ script. 0 yes, 1 no, 2 unknown.
code_uses_files() {
  git -C "$1" grep -qaE 'include|executeTemplate|output|[sS]ource(Dir|File)|workingTree' "$2" -- '*.tmpl*' '*.chezmoi*'
  case $? in 0) return 0 ;; 1) ;; *) return 2 ;; esac
  git -C "$1" grep -qa '' "$2" -- '*modify_*'
  case $? in 0) return 0 ;; 1) return 1 ;; *) return 2 ;; esac
}

# review_code DIR FROM TO: shows that code as changed between two git trees and
# asks. True when there is none, or on a yes. If it cannot be shown, the script
# ends here: no question about something unseen.
review_code() {
  local dir=$1 from=$2 to=$3 f rec meta all='' sub='' code=()
  unseen() { fail "The repo's new code could not be shown, so nothing was brought in" "Не удалось показать новый код из репо, поэтому ничего не скачано"; }
  code_uses_files "$dir" "$to"
  case $? in 0) all=1 ;; 1) ;; *) unseen ;; esac
  rec=$(mktemp) || unseen
  git -C "$dir" diff --raw --no-renames --no-ext-diff --ignore-submodules=none -z "$from" "$to" > "$rec" || { rm -f "$rec"; unseen; }
  while IFS= read -r -d '' meta && IFS= read -r -d '' f; do
    # 160000 is a submodule: files from yet another repo.
    [[ $meta == *160000* ]] && sub=1
    if [[ -n $all || $meta == *160000* ]] || runs_when_read "$f"; then code+=("$f"); fi
  done < "$rec"
  rm -f "$rec"
  ((${#code[@]})) || return 0
  say "The repo brings code that chezmoi runs as you as soon as it reads the repo, or files that code can use:" \
      "Из репо приходит код, который chezmoi выполнит от твоего имени, как только прочитает репо, или файлы для такого кода:"
  printf '  %q\n' "${code[@]}"
  show "${#code[@]}" git -C "$dir" --literal-pathspecs diff --no-color --no-renames --no-ext-diff --no-textconv --text \
    --submodule=short --ignore-submodules=none "$from" "$to" -- "${code[@]}" || unseen
  [[ -n $sub ]] && say "It names a submodule, another repo. Its files are not shown, so the widget does not download them." \
                       "Там указан подмодуль, другой репо. Его файлы не показаны, поэтому виджет их не скачивает."
  yes_to "Let it in?" "Впустить этот код?"
}

# First run, from the widget's own buttons: get chezmoi, then connect a repo.
# Nothing is applied here: the repo's files reach this machine only on Apply.
if [[ ${1:-} == install ]]; then
  if command -v chezmoi >/dev/null; then say "chezmoi is already installed" "chezmoi уже установлен"; exit 0; fi
  if command -v omarchy-pkg-add >/dev/null; then omarchy-pkg-add chezmoi
  else sudo pacman -S --needed chezmoi; fi
  command -v chezmoi >/dev/null || fail "chezmoi was not installed" "chezmoi не установился"
  say "chezmoi is installed. Next in the widget: Connect a repo." "chezmoi установлен. Дальше в виджете: «Подключить репо»."
  exit 0
fi

cz=${CHEZMOI:-$(command -v chezmoi)} || true
[[ -n $cz && -x $cz ]] || fail "chezmoi is not installed" "chezmoi не установлен"

# connect URL: the repo is cloned beside its place and put there only once the
# code in it has its yes; `chezmoi init URL` would run a config template at once.
connect() {
  local url=$1 dst tmp
  if [[ $url =~ ^[A-Za-z0-9_-]+$ ]]; then url="https://github.com/$url/dotfiles.git"
  elif [[ $url =~ ^[A-Za-z0-9_-]+/[A-Za-z0-9._-]+$ ]]; then url="https://github.com/${url%.git}.git"
  elif [[ $url =~ ^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+/[^:]+$ ]]; then url="https://$url"; fi
  dst=$("$cz" source-path) || fail "chezmoi source-path failed" "chezmoi source-path упал"
  if [[ -e $dst ]] && ! rmdir -- "$dst" 2>/dev/null; then
    fail "$dst is not empty, nothing was connected" "$dst не пустая, ничего не подключено"
  fi
  mkdir -p -- "$(dirname -- "$dst")" && tmp=$(mktemp -d "$dst.new-XXXXXX") || fail "no temporary folder" "нет временной папки"
  # A plain variable for the trap, which runs after this function is gone.
  clone_tmp=$tmp
  trap 'rm -rf -- "$clone_tmp"' EXIT
  git -c submodule.recurse=false clone -q --no-recurse-submodules -- "$url" "$tmp/repo" || fail "could not connect the repo" "не удалось подключить репо"
  if git -C "$tmp/repo" rev-parse -q --verify HEAD >/dev/null; then
    review_code "$tmp/repo" "$(git -C "$tmp/repo" hash-object -t tree /dev/null)" HEAD \
      || fail "Not connected. Nothing changed here." "Не подключено. Здесь ничего не изменилось."
  fi
  mv -T -- "$tmp/repo" "$dst" || fail "could not connect the repo" "не удалось подключить репо"
  "$cz" init || fail "chezmoi init failed" "chezmoi init не удался"
}

if [[ ${1:-} == setup ]]; then
  say "Your dotfiles repo (a URL, or user/repo on GitHub). Leave empty to start a new one here:" \
      "Твой репо с конфигами (ссылка или user/repo на GitHub). Оставь пустым, чтобы начать новый тут:"
  read -r url || url=
  if [[ -n $url ]]; then
    connect "$url"
    say "Connected. Press Apply in the widget to put its files on this machine." \
        "Подключено. Нажми «Применить» в виджете, чтобы файлы легли на этот комп."
  else
    "$cz" init || fail "chezmoi init failed" "chezmoi init не удался"
    say "Started an empty repo. Add a file with: chezmoi add ~/.config/…  Then Send keeps it in sync." \
        "Создан пустой репо. Добавь файл: chezmoi add ~/.config/…  Дальше «Отправить» держит его в синке."
  fi
  exit 0
fi

src=$("$cz" source-path) || fail "chezmoi has no source repo (run chezmoi init)" "у chezmoi нет репо (сделай chezmoi init)"
# git runs in the repo instead of taking it as `-C <path>`: one path less on
# command lines, which any local account can read. (chezmoi itself still gets
# the files it works on as arguments; it has no other way to take them.)
g() { (cd "$src" && git "$@"); }

# Folders under dotfiles.watch in chezmoi data that exist on this machine.
watched() {
  "$cz" data --format=json | python3 -I -c '
import json, os, sys
home = os.path.realpath(os.path.expanduser("~"))
for p in (json.load(sys.stdin).get("dotfiles") or {}).get("watch") or []:
    p = os.path.realpath(os.path.expanduser(str(p)))
    # A folder inside the home folder, never the home folder itself or
    # anything outside it: the list comes from the repo, and "~" would mean
    # "add every file I have".
    if os.path.isdir(p) and p.startswith(home + os.sep): print(p, end="\0")'
}

# A folder only its owner can change: ours, not group/other-writable, not a link.
private_dir() {
  [[ -d $1 && ! -L $1 ]] || return 1
  [[ $(stat -c %u -- "$1") == "$UID" ]] || return 1
  (( (8#$(stat -c %a -- "$1") & 8#022) == 0 ))
}

# Every folder from the home folder down to `dir` is private_dir. Then nobody
# else can swap one of them for a link between this check and chezmoi's read.
private_chain() {
  local d=$1
  [[ $d == "$HOME" || $d == "$HOME"/* ]] || return 1
  while :; do
    private_dir "$d" || return 1
    [[ $d == "$HOME" ]] && return 0
    d=$(dirname -- "$d")
  done
}

# A new folder is added with everything in it: no folder inside may be
# someone else's or writable by others either (links are added as links).
private_tree() {
  [[ -d $1 && ! -L $1 ]] || return 0
  [[ -z $(find "$1" -xdev -type d \( -perm /022 -o ! -uid "$UID" \) -print -quit 2>/dev/null) ]]
}

# New files under the watched folders, NUL-separated end to end: a newline in a
# file name must not split it into other paths. Each one must still lie inside
# a watched folder (its parent resolved, so a symlinked skill stays a symlink).
new_files() {
  local folders=("$@") f parent inside w raw
  # Through a file: a failed chezmoi must fail this function, not look like "no new files".
  raw=$(mktemp) || return 1
  "$cz" unmanaged -0 --path-style=absolute -- "${folders[@]}" > "$raw" || { rm -f "$raw"; return 1; }
  while IFS= read -r -d '' f; do
    # chezmoi itself splits a path at a newline (2.74): such names never reach it.
    if [[ $f =~ [[:cntrl:]] ]]; then printf '  ! %q\n' "$f" >&2; continue; fi
    parent=$(realpath -e -- "$(dirname -- "$f")" 2>/dev/null) || continue
    inside=
    for w in "${folders[@]}"; do
      # A watched folder the repo has nothing of yet comes as one path: itself.
      [[ $parent == "$w" || $parent == "$w"/* || "$parent/$(basename -- "$f")" == "$w" ]] && { inside=1; break; }
    done
    if [[ -z $inside ]]; then
      say "  ! $(printf %q "$f"): outside the watched folders, skipped" "  ! $(printf %q "$f"): вне папок слежения, пропущено" >&2
    elif ! private_chain "$parent" || ! private_tree "$parent/$(basename -- "$f")"; then
      say "  ! $(printf %q "$f"): a folder on its way is not yours alone, skipped" \
          "  ! $(printf %q "$f"): в папку на пути к нему может писать кто-то ещё, пропущено" >&2
    else printf '%s\0' "$parent/$(basename -- "$f")"; fi
  done < "$raw"
  rm -f "$raw"
}

save() {
  say "Collecting changes…" "Собираю изменения…"
  # A chezmoi `status` pre-hook can refresh generated files before a Send only.
  export DOTFILES_SAVE=1
  # Only the files edited here, and only through folders that are the user's
  # alone: a bare `chezmoi re-add` would read every managed file, also one whose
  # folder somebody else can swap for a link to a private file.
  local line f status edited=() dirs=() gone=() top=
  # A failed status (chezmoi busy, a broken template) must not read as "nothing to send".
  status=$("$cz" status --exclude=externals,scripts --path-style=absolute) \
    || fail "chezmoi status failed, nothing was sent" "chezmoi status упал, ничего не отправлено"
  while IFS= read -r line; do
    f=${line:3}
    [[ $f == /* ]] || continue
    # Deleted here: the topmost path stands for everything in it (status lists
    # a folder before its files). It must really be gone.
    if [[ ${line:0:1} == D ]]; then
      [[ -e $f || -L $f || $f =~ [[:cntrl:]] ]] && continue
      [[ -n $top && $f == "$top"/* ]] && continue
      top=$f; gone+=("$f"); continue
    fi
    [[ ${line:0:1} == [MA] && ( -e $f || -L $f ) ]] || continue
    if [[ $f =~ [[:cntrl:]] ]] || ! private_chain "$(dirname -- "$f")" || ! private_tree "$f"; then
      say "  ! $(printf %q "$f"): a folder on its way is not yours alone, skipped" \
          "  ! $(printf %q "$f"): в папку на пути к нему может писать кто-то ещё, пропущено" >&2
      continue
    fi
    # A changed folder means its permissions: re-add skips folders, add takes them.
    if [[ -d $f && ! -L $f ]]; then dirs+=("$f"); else edited+=("$f"); fi
  done <<< "$status"
  # Without gitleaks nothing scans an edit to a file already in the repo
  # (chezmoi checks new files only): sending those is the user's explicit choice.
  if ((${#edited[@]})) && ! command -v gitleaks >/dev/null && [[ -z ${DOTFILES_UNSCANNED_OK:-} ]]; then
    printf '  ~ %q\n' "${edited[@]}"
    say "gitleaks is not installed: these edits cannot be scanned for secrets." "gitleaks не установлен: эти правки нельзя проверить на секреты."
    read -rp "$(say "Send them anyway? [y/N] " "Всё равно отправить? [y/N] ")" line || line=
    [[ $line == [yYдД]* ]] || fail "Nothing was sent. Install gitleaks to have edits scanned." "Ничего не отправлено. Поставь gitleaks, чтобы правки проверялись."
  fi
  if ((${#edited[@]})); then
    "$cz" re-add -- "${edited[@]}" || fail "chezmoi re-add failed, nothing was sent" "chezmoi re-add упал, ничего не отправлено"
  fi
  if ((${#dirs[@]})); then send_folders "${dirs[@]}"; fi
  # Global, so the EXIT trap (which runs outside this function) can remove it.
  list=$(mktemp) || fail "no temporary file" "нет временного файла"
  trap 'rm -f "$list"' EXIT
  watched > "$list" || fail "chezmoi data failed, nothing was sent" "chezmoi data упал, ничего не отправлено"
  mapfile -d '' -t folders < "$list"
  if ((${#folders[@]})); then
    new_files "${folders[@]}" > "$list" || fail "chezmoi unmanaged failed, nothing was sent" "chezmoi unmanaged упал, ничего не отправлено"
    mapfile -d '' -t new < "$list"
    if ((${#new[@]})); then
      printf '  + %q\n' "${new[@]}"
      # --secrets=error: chezmoi only warns by default.
      "$cz" add --secrets=error -- "${new[@]}" || fail "chezmoi add refused a file (a secret?), nothing was sent" "chezmoi add отказался добавить файл (секрет?), ничего не отправлено"
    fi
  fi
  # After the new files: a folder that only moved is in the repo again before its old place leaves it.
  if ((${#gone[@]})); then
    say "Deleted on this computer, still in the repo:" "Удалены на этом компе, но ещё есть в репо:"
    printf '  - %q\n' "${gone[@]}"
    if yes_to "Remove them from the repo too? Git history keeps them; other computers keep their copies." \
              "Убрать их и из репо? В истории git они останутся, на других компах тоже."; then
      "$cz" forget --force -- "${gone[@]}" || fail "chezmoi forget failed, nothing was sent" "chezmoi forget упал, ничего не отправлено"
    fi
  fi
  if command -v gitleaks >/dev/null && ! gitleaks dir "$src" --no-banner >/dev/null 2>&1; then
    gitleaks dir "$src" --no-banner -v 2>&1 | grep -E 'File:|RuleID:'
    fail "gitleaks found a secret, nothing was sent" "gitleaks нашёл секрет, ничего не отправлено"
  fi
  g add -A
  g diff --cached --quiet || g commit -qm "sync from $(hostname)" || fail "commit failed" "коммит не удался"
  if ! g rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1; then
    g push -q -u origin HEAD || fail "push failed" "push не удался"
  else
    g fetch -q --no-recurse-submodules origin || fail "GitHub is not reachable; saved here, will send next time" "GitHub недоступен; сохранено тут, отправлю в следующий раз"
    if (($(g rev-list --count 'HEAD..@{u}'))); then
      say "The other machine sent changes too: putting mine on top…" "С другого компа тоже пришли изменения: ставлю свои поверх…"
      bring_in
      case $? in
      1) fail "Saved here, not sent: the repo's new changes have to come in first. Press Send again to look at them once more." \
              "Сохранено тут, не отправлено: сначала нужны новые изменения из репо. Нажми «Отправить» ещё раз, чтобы снова на них посмотреть." ;;
      2) fail "Both machines changed the same lines. Saved here, not sent. Press Apply, pick the version, then Send again." \
             "Оба компа изменили одни и те же строки. Сохранено тут, не отправлено. Нажми «Применить», выбери версию, потом снова «Отправить»." ;;
      esac
    fi
    (($(g rev-list --count '@{u}..HEAD'))) && { g push -q || fail "push failed" "push не удался"; }
  fi
  say "Sent ✓" "Отправлено ✓"
  leftovers
}

# The permissions of folders already in the repo, without the files in them.
# exact_ (chezmoi removes files it does not know) is kept: add would drop it.
send_folders() {
  local d name opts
  for d in "$@"; do
    name=$("$cz" source-path -- "$d") || fail "chezmoi source-path failed, nothing was sent" "chezmoi source-path упал, ничего не отправлено"
    opts=(--recursive=false --secrets=error)
    [[ $(basename -- "$name") =~ ^(external_)?exact_ ]] && opts+=(--exact)
    "$cz" add "${opts[@]}" -- "$d" || fail "chezmoi add failed, nothing was sent" "chezmoi add упал, ничего не отправлено"
  done
}

# What is still different after a Send (a template, a skipped folder, a deletion
# answered with no, a new file not taken) is named, so "Sent" never hides it.
leftovers() {
  local line left=()
  while IFS= read -r line; do
    [[ -n $line && ${line:0:1} != " " ]] && left+=("${line:3}")
  done < <("$cz" status --exclude=externals,scripts)
  if ((${#folders[@]})); then
    while IFS= read -r -d '' line; do left+=("$line"); done < <("$cz" unmanaged -0 -- "${folders[@]}")
  fi
  ((${#left[@]})) || return 0
  say "Still not in the repo: ${#left[@]}" "Осталось не отправлено: ${#left[@]}"
  printf '  %q\n' "${left[@]:0:10}"
  ((${#left[@]} > 10)) && printf '  …\n'
  return 0
}

# What came from the repo is shown before anything changes here: the files
# first, then, as a separate question, the scripts chezmoi would run as you.

# Brings in the saves already fetched. Nothing of them is read by chezmoi
# before the code in them has its yes: the popup's own checks read the repo too,
# so a "no" must leave them out of it. 1 = a no, 2 = both sides changed the same lines.
bring_in() {
  local theirs base
  theirs=$(g rev-parse '@{u}') && base=$(g merge-base HEAD "$theirs") || return 2
  [[ $base == "$theirs" ]] && return 0
  review_code "$src" "$base" "$theirs" || return 1
  # Exactly the commit that was shown, not whatever is newest by now.
  # Submodules are left alone: nobody has seen what is in them.
  if ! g -c submodule.recurse=false rebase -q --autostash "$theirs"; then g rebase --abort 2>/dev/null; return 2; fi
}

# Files that tell an AI agent on this computer what to do or what it may run.
agent_file() {
  local p=$1 real
  local re='(^|/)(\.(claude|agents|codex|gemini|cursor|copilot|windsurf|codeium|continue|aider|opencode|cline|clinerules|roo|kiro|goose|amp|junie|qwen|trae|factory|augment|crush|cursorrules|windsurfrules|mcp)([./_-]|$)|(claude|opencode|goose|crush|amp|github-copilot|codex|gemini|agents|io\.github\.[^/]*copilot[^/]*)(/|$)|(claude|claude\.local|agents|agents\.override|gemini|qwen|skill|copilot-instructions)\.md$|mcp[^/]*\.json$)'
  [[ ${p,,} =~ $re ]] && return 0
  # The same file reached through a folder that is a link.
  real=$(realpath -m -- "$(dirname -- "$p")" 2>/dev/null) && [[ "${real,,}/$(basename -- "${p,,}")" =~ $re ]]
}

# put FILE...: these files and nothing else (no folder's contents, no scripts).
put() { "$cz" apply --parent-dirs --recursive=false --exclude=scripts,externals -- "$@"; }

# Where the externals come from: the files that name them, as they are in the repo.
external_sources() {
  local f names=()
  mapfile -d '' -t names < <(g ls-files -z -- '*.chezmoiexternal*')
  ((${#names[@]})) || return 1
  for f in "${names[@]}"; do
    [[ -f $src/$f ]] || continue
    printf '  %q:\n' "$f"
    plain < "$src/$f" || return 1
  done
}

apply() {
  local list scripts line f outside files=() agents=() rows=() agent_rows=() externals=() external_rows=()
  if g rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1; then
    say "Fetching…" "Скачиваю…"
    g fetch -q --no-recurse-submodules origin || fail "GitHub is not reachable, nothing applied" "GitHub недоступен, ничего не применено"
    bring_in
    case $? in
      1) say "Not pulled. Nothing changed here." "Не скачано. Здесь ничего не изменилось."; return 0 ;;
      2) fail "Could not put the repo's changes together with yours, nothing applied" "Не удалось соединить изменения из репо с твоими, ничего не применено" ;;
    esac
  fi
  outside=$("$cz" status --include=externals --path-style=absolute) || fail "chezmoi status failed, nothing applied" "chezmoi status упал, ничего не применено"
  list=$("$cz" status --exclude=scripts,externals --path-style=absolute) || fail "chezmoi status failed, nothing applied" "chezmoi status упал, ничего не применено"
  scripts=$("$cz" status --include=scripts) || fail "chezmoi status failed, nothing applied" "chezmoi status упал, ничего не применено"
  while IFS= read -r line; do
    f=${line:3}
    # Column 2 is what apply would do; blank means nothing.
    [[ $f == /* && ${line:1:1} != " " ]] || continue
    if [[ $f =~ [[:cntrl:]] ]]; then printf '  ! %q\n' "$f" >&2; continue; fi
    if agent_file "${f#"$HOME"/}"; then agents+=("$f"); agent_rows+=("$line"); else files+=("$f"); rows+=("$line"); fi
  done <<< "$list"
  while IFS= read -r line; do
    f=${line:3}
    [[ $f == /* && ${line:1:1} != " " ]] || continue
    if [[ $f =~ [[:cntrl:]] ]]; then printf '  ! %q\n' "$f" >&2; continue; fi
    externals+=("$f"); external_rows+=("$line")
  done <<< "$outside"
  if ((! ${#files[@]} && ! ${#agents[@]} && ! ${#externals[@]})) && [[ -z $scripts ]]; then say "Nothing to apply ✓" "Применять нечего ✓"; return 0; fi
  if ((${#files[@]})); then
    say "These files will change here:" "Эти файлы изменятся на этом компе:"
    printf '%s\n' "${rows[@]}"
    if yes_to "Apply them?" "Применить?"; then
      put "${files[@]}" || fail "chezmoi apply failed" "chezmoi apply не удался"
      say "Files applied ✓" "Файлы применены ✓"
    else
      say "Files not changed" "Файлы не изменены"
    fi
  fi
  if ((${#agents[@]})); then
    say "These files change what AI agents on this computer are told or allowed to do:" \
        "Эти файлы меняют указания и настройки ИИ-агентов на этом компе:"
    show "${#agents[@]}" "$cz" --color=false diff --no-pager --use-builtin-diff --recursive=false --exclude=scripts,externals -- "${agents[@]}" \
      || fail "Their changes could not be shown, so they were not applied" "Не удалось показать изменения, поэтому эти файлы не применены"
    printf '%s\n' "${agent_rows[@]}"
    if yes_to "Apply these too?" "Применить и их?"; then
      put "${agents[@]}" || fail "chezmoi apply failed" "chezmoi apply не удался"
      say "Agent files applied ✓" "Файлы агентов применены ✓"
    else
      say "Agent files not changed" "Файлы агентов не изменены"
    fi
  fi
  if ((${#externals[@]})); then
    say "The repo also names downloads from other places. What is inside is not shown here, and it may hold instructions for AI agents:" \
        "В репо указаны ещё и загрузки из других мест. Их содержимое здесь не показано, в нём могут быть указания для ИИ-агентов:"
    printf '%s\n' "${external_rows[@]}"
    external_sources || fail "Their addresses could not be shown, so they were not applied" "Не удалось показать их адреса, поэтому они не применены"
    if yes_to "Put them on this computer?" "Положить их на этот компьютер?"; then
      "$cz" apply --parent-dirs --recursive=false --include=externals -- "${externals[@]}" || fail "chezmoi apply failed" "chezmoi apply не удался"
      say "Downloads applied ✓" "Загрузки применены ✓"
    else
      say "Downloads not applied" "Загрузки не применены"
    fi
  fi
  if [[ -n $scripts ]]; then
    say "The repo also has scripts that would run as you:" "В репо есть скрипты, которые запустятся от твоего имени:"
    show "$(grep -c . <<< "$scripts")" "$cz" --color=false diff --no-pager --use-builtin-diff --include=scripts || fail "chezmoi diff failed, no script was run" "chezmoi diff упал, скрипты не запущены"
    if yes_to "Run these scripts?" "Запустить эти скрипты?"; then
      "$cz" apply --include=scripts || fail "a script failed" "скрипт упал"
      say "Scripts run ✓" "Скрипты выполнены ✓"
    else
      say "Scripts not run" "Скрипты не запущены"
    fi
  fi
}

# One file goes back to the repo's version (an edit made here is undone, or one
# pending file is applied alone). The difference first, then a question.
take() {
  local file="${1/#\~/$HOME}" answer
  [[ $file == "$HOME"/* && ! $file =~ [[:cntrl:]] ]] || fail "not a file in the home folder" "это не файл из домашней папки"
  say "The repo's version of $1 will replace the one here:" "Версия из репо заменит $1 на этом компе:"
  # --recursive=false: a changed folder means its permissions, not the files in it.
  show 1 "$cz" --color=false diff --no-pager --use-builtin-diff --exclude=scripts,externals --recursive=false -- "$file" || fail "chezmoi diff failed, nothing changed" "chezmoi diff упал, ничего не изменено"
  read -rp "$(say "Replace? The edit made here will be lost. [y/N] " "Заменить? Правка с этого компа пропадёт. [y/N] ")" answer || answer=
  [[ $answer == [yYдД]* ]] || { say "Nothing changed" "Ничего не изменено"; return 0; }
  "$cz" apply --force --parent-dirs --exclude=scripts,externals --recursive=false -- "$file" || fail "chezmoi apply failed" "chezmoi apply не удался"
  say "Done ✓" "Готово ✓"
}

# chezmoi diff shows what apply would do, so an edit made here reads reversed.
diff_view() {
  case "${1:-}" in
    local)   "$cz" --color=true diff --no-pager --reverse -- "${2/#\~/$HOME}" ;;
    pending) "$cz" --color=true diff --no-pager -- "${2/#\~/$HOME}" ;;
    *)
      # status column 1 = edited here, column 1 blank = only the repo changed it
      local here=() theirs=()
      while IFS= read -r line; do
        if [[ ${line:0:1} != " " ]]; then here+=("$HOME/${line:3}"); else theirs+=("$HOME/${line:3}"); fi
      done < <("$cz" status --exclude=externals,scripts)
      say "=== Not saved on this machine ===" "=== Не сохранено на этом компе ==="
      ((${#here[@]})) && "$cz" --color=true diff --no-pager --reverse -- "${here[@]}"
      if ((${#theirs[@]})); then
        say "=== In the repo, not applied ===" "=== Есть в репо, не применено ==="
        "$cz" --color=true diff --no-pager -- "${theirs[@]}"
      fi
      if g rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1 && (($(g rev-list --count 'HEAD..@{u}'))); then
        say "=== Came from the repo, not applied ===" "=== Пришло из репо, не применено ==="
        g -c color.ui=always log --stat -p 'HEAD..@{u}'
      fi ;;
  esac
}

# The repo's version of one file beside the file itself, in a real diff window.
#   compare local|pending PATH
# The repo's version may be a rendered template or a decrypted file: it lives
# in a folder only the user can read, and is removed when the window closes.
compare() {
  local kind=$1 file="${2/#\~/$HOME}" tmp repo tool
  if tool=$(command -v meld) || tool=$(command -v codium) || tool=$(command -v code); then
    tmp=$(mktemp -d "${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}/dotfiles-XXXXXX") || exit 1
    trap 'rm -rf "$tmp"' EXIT
    repo="$tmp/$(basename -- "$file") (repo)"
    "$cz" cat -- "$file" > "$repo" 2>/dev/null || : > "$repo"
    case "${tool##*/}" in
      meld) "$tool" "$repo" "$file" ;;
      *) "$tool" --new-window --wait --diff "$repo" "$file" ;;
    esac
    return
  fi
  # No diff tool: the coloured diff in a terminal, in the direction this row reads.
  exec omarchy-launch-floating-terminal-with-presentation \
    "DOTFILES_LANG=$(printf %q "${DOTFILES_LANG:-}") CHEZMOI=$(printf %q "$cz") $(printf '%q ' "$0" diff "$kind" "$2")"
}

case "${1:-}" in
  save) save ;;
  compare) case "${2:-}" in local|pending) compare "$2" "${3:-}" ;; *) compare local "${2:-}" ;; esac ;;
  apply) apply ;;
  take) take "${2:-}" ;;
  diff) shift; diff_view "$@" | less -R ;;
  *) echo "usage: actions.sh save | apply | take PATH | diff [local|pending PATH] | compare local|pending PATH" >&2; exit 2 ;;
esac
