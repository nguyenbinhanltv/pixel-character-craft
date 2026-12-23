#!/usr/bin/env bash
# Install, update or remove the pixel-character-sprites skill for Claude Code and Codex.
set -euo pipefail
unset CDPATH  # an exported CDPATH makes `cd` print, which would end up in the paths below

NAME=pixel-character-sprites
SELF=${BASH_SOURCE[0]}
while [ -L "$SELF" ]; do  # started through a symlink to this script
  NEXT=$(readlink "$SELF")
  case $NEXT in /*) SELF=$NEXT ;; *) SELF=$(dirname "$SELF")/$NEXT ;; esac
done
ROOT=$(cd "$(dirname "$SELF")/.." && pwd -P)
SOURCE="$ROOT/skills/$NAME"
MANIFEST=.install-manifest
VENV="${XDG_DATA_HOME:-$HOME/.local/share}/$NAME/venv"

usage() {
  cat <<'TEXT'
Usage: scripts/install.sh [options]

  --agent claude|codex|all   which agent to install for (default: all)
  --project DIR              install into one project instead of your user account
  --link | --copy            symlink to this repo, or copy the files
                             (default: link for your account, copy for a project)
  --codex-home               use ${CODEX_HOME:-~/.codex}/skills for Codex instead of ~/.agents/skills
  --deps                     also create a private Python environment with NumPy and Pillow
  --uninstall                remove what this script installed
  --dry-run                  show what would happen and change nothing
  -h, --help                 show this help

Run it again to update a copy. It never replaces files that it did not install.
TEXT
}

die() { printf 'error: %s\n' "$*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }
run() { if [ "$DRY" = 1 ]; then printf 'would run:'; printf ' %q' "$@"; printf '\n'; else "$@"; fi; }

AGENT=all PROJECT='' MODE='' CODEX_HOME_DIR=0 DEPS=0 REMOVE=0 DRY=0
while [ $# -gt 0 ]; do
  case $1 in
    --agent) [ $# -ge 2 ] || die "--agent needs a value"; AGENT=$2; shift ;;
    --project) [ $# -ge 2 ] || die "--project needs a folder"; PROJECT=$2; shift ;;
    --link) MODE=link ;;
    --copy) MODE=copy ;;
    --codex-home) CODEX_HOME_DIR=1 ;;
    --deps) DEPS=1 ;;
    --uninstall) REMOVE=1 ;;
    --dry-run) DRY=1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
  shift
done
case $AGENT in claude|codex|all) ;; *) die "--agent must be claude, codex or all" ;; esac
[ -f "$SOURCE/SKILL.md" ] || die "cannot find $SOURCE/SKILL.md; run this script from its repository"

CODEX_LEGACY="${CODEX_HOME:-$HOME/.codex}/skills"
if [ -n "$PROJECT" ]; then
  [ "$CODEX_HOME_DIR" = 0 ] || die "--codex-home and --project cannot be combined"
  PROJECT=$(cd "$PROJECT" 2>/dev/null && pwd -P) || die "project folder not found"
  CLAUDE_DIR="$PROJECT/.claude/skills" CODEX_DIR="$PROJECT/.agents/skills" CODEX_OTHER=''
  MODE=${MODE:-copy}
else
  CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills" CODEX_DIR="$HOME/.agents/skills" CODEX_OTHER=$CODEX_LEGACY
  if [ "$CODEX_HOME_DIR" = 1 ]; then CODEX_OTHER=$CODEX_DIR CODEX_DIR=$CODEX_LEGACY; fi
  MODE=${MODE:-link}
fi

# Checksums of every file, so that a copy the user has edited is recognised and left alone.
checksums() {
  (cd "$1" && find . -type f ! -name "$MANIFEST" ! -name '*.pyc' ! -name .DS_Store | LC_ALL=C sort |
    while IFS= read -r file; do printf '%s %s\n' "$(cksum < "$file")" "$file"; done)
}

# Prints: absent, ours, edited or foreign.
state() {
  if [ -L "$1" ]; then
    # Ours: a link to this repository, or one left dangling after the repository moved.
    local to; to=$(readlink "$1")
    case $to in
      "$SOURCE") echo ours ;;
      /*/skills/"$NAME") if [ -e "$1" ]; then echo foreign; else echo ours; fi ;;
      *) echo foreign ;;
    esac
  elif [ ! -e "$1" ]; then echo absent
  elif [ -f "$1/$MANIFEST" ]; then
    if [ "$(checksums "$1")" = "$(cat "$1/$MANIFEST")" ]; then echo ours; else echo edited; fi
  else echo foreign; fi
}

guard() {
  case $(state "$1") in
    edited) die "$1 was changed after it was installed. Move it away, then run this again" ;;
    foreign)
      if [ -L "$1" ]; then die "$1 links to $(readlink "$1"), not to this repository. Remove the link, then run this again"; fi
      die "$1 exists and was not installed by this script. Move it away, then run this again" ;;
  esac
}

# Stop before anything is touched when a folder that has to change is read-only.
writable() {
  local dir=$1
  while [ ! -e "$dir" ]; do dir=$(dirname "$dir"); done
  [ -d "$dir" ] && [ -w "$dir" ] || die "cannot write to $dir"
}

removable() {
  guard "$1/$NAME"
  if [ "$(state "$1/$NAME")" != absent ]; then writable "$1"; fi
}

remove() {
  if [ -L "$1" ]; then run rm "$1"; elif [ -d "$1" ]; then run rm -r "$1"; fi
}

FRESH='' OLD='' TARGET=''
# Runs on every exit: put the old copy back if the new one did not arrive, and leave no temporary folder.
cleanup() {
  if [ -n "$OLD" ] && [ -d "$OLD" ]; then
    if [ -e "$TARGET" ]; then rm -rf "$OLD"; else mv "$OLD" "$TARGET"; fi
  fi
  if [ -n "$FRESH" ] && [ -d "$FRESH" ]; then rm -rf "$FRESH"; fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

install_to() {
  local dir=$1
  TARGET="$1/$NAME" FRESH='' OLD=''
  run mkdir -p "$dir"
  if [ "$MODE" = link ]; then
    remove "$TARGET"
    run ln -s "$SOURCE" "$TARGET"
  elif [ "$DRY" = 1 ]; then
    say "would copy: $SOURCE -> $TARGET"
  else
    # Build the copy next to the skills folder, so that agents never see a half-written skill.
    FRESH=$(mktemp -d "$(dirname "$dir")/.$NAME.XXXXXX")
    cp -R "$SOURCE/." "$FRESH/"
    find "$FRESH" -type d -name __pycache__ -prune -exec rm -r {} +
    chmod 755 "$FRESH"
    checksums "$FRESH" > "$FRESH/$MANIFEST"
    if [ -L "$TARGET" ]; then
      rm "$TARGET"
    elif [ -d "$TARGET" ]; then
      mv "$TARGET" "$FRESH.old"
      OLD="$FRESH.old"
    fi
    mv "$FRESH" "$TARGET"
    if [ -n "$OLD" ]; then rm -rf "$OLD"; fi
    FRESH='' OLD=''
  fi
  [ "$DRY" = 1 ] || say "installed ($MODE): $TARGET"
}

uninstall_from() {
  local target="$1/$NAME"
  if [ "$(state "$target")" = absent ]; then say "not installed: $target"; return 0; fi
  remove "$target"
  [ "$DRY" = 1 ] || say "removed: $target"
}

# Two names for one folder (a linked skills folder) are one copy, not two.
if [ -n "$CODEX_OTHER" ] && [ "$CODEX_OTHER" -ef "$CODEX_DIR" ]; then CODEX_OTHER=''; fi

if [ "$REMOVE" = 1 ]; then
  if [ "$AGENT" != codex ]; then removable "$CLAUDE_DIR"; fi
  if [ "$AGENT" != claude ]; then
    removable "$CODEX_DIR"
    if [ -n "$CODEX_OTHER" ]; then removable "$CODEX_OTHER"; fi
  fi
  if [ "$AGENT" != codex ]; then uninstall_from "$CLAUDE_DIR"; fi
  if [ "$AGENT" != claude ]; then
    uninstall_from "$CODEX_DIR"
    if [ -n "$CODEX_OTHER" ] && [ "$(state "$CODEX_OTHER/$NAME")" != absent ]; then uninstall_from "$CODEX_OTHER"; fi
  fi
  if [ -d "$VENV" ]; then say "The Python environment stays at $VENV; delete it yourself if nothing else needs it."; fi
  exit 0
fi

# Check every target before touching any of them.
if [ "$AGENT" != codex ]; then guard "$CLAUDE_DIR/$NAME"; writable "$CLAUDE_DIR"; fi
if [ "$AGENT" != claude ]; then
  guard "$CODEX_DIR/$NAME"
  writable "$CODEX_DIR"
  if [ -n "$CODEX_OTHER" ] && [ "$(state "$CODEX_OTHER/$NAME")" != absent ]; then
    die "Codex would find this skill twice: it is already in $CODEX_OTHER. Remove it first (--agent codex --uninstall)"
  fi
fi

if [ -n "$PROJECT" ]; then
  if [ "$AGENT" != codex ] && [ -e "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/$NAME" ]; then
    say "note: Claude Code prefers the copy in your account over this project's copy. Keep one of the two."
  fi
  if [ "$AGENT" != claude ] && { [ -e "$HOME/.agents/skills/$NAME" ] || [ -e "$CODEX_LEGACY/$NAME" ]; }; then
    say "note: Codex will list this skill twice, from your account and from this project. Keep one of the two."
  fi
fi

if [ "$AGENT" != codex ]; then install_to "$CLAUDE_DIR"; fi
if [ "$AGENT" != claude ]; then install_to "$CODEX_DIR"; fi

if [ "$DEPS" = 1 ]; then
  [ -x "$VENV/bin/python" ] || run python3 -m venv "$VENV"
  run "$VENV/bin/python" -m pip install --quiet -r "$SOURCE/scripts/requirements.txt"
fi
if [ "$DRY" = 1 ]; then exit 0; fi

if python3 "$SOURCE/scripts/pixelchar.py" doctor > /dev/null 2>&1; then
  say "Python packages: ready"
else
  say "Python packages: missing. Run this script again with --deps, or see: python3 '$SOURCE/scripts/pixelchar.py' doctor"
fi
if [ "$AGENT" != codex ]; then say "Claude Code: start a new session, then type /$NAME"; fi
if [ "$AGENT" != claude ]; then say "Codex: start a new session, then type \$$NAME"; fi
