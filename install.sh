#!/usr/bin/env bash
#
# Work Memory Kit — installer
#
# Creates a self-contained markdown memory vault (Obsidian-compatible) on any
# machine. The vault is plain files: it works with Obsidian, any editor, or
# nothing at all. The Hermes skill layer is optional.
#
# Idempotent: safe to re-run. It NEVER overwrites a note that already exists.
#
set -euo pipefail

VERSION="1.0.0"
KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

VAULT="${HOME}/work-vault"
OWNER=""
WITH_SKILL=0
DRY=0

c_bold=""; c_dim=""; c_ok=""; c_warn=""; c_off=""
if [ -t 1 ]; then
  c_bold=$'\033[1m'; c_dim=$'\033[2m'; c_ok=$'\033[32m'; c_warn=$'\033[33m'; c_off=$'\033[0m'
fi

usage() {
  cat <<EOF
${c_bold}Work Memory Kit ${VERSION}${c_off}

Creates a portable markdown memory vault for work.

Usage:
  ./install.sh [options]

Options:
  --vault PATH          Where to create the vault   (default: ~/work-vault)
  --owner NAME          Your name, seeded into the profile note
  --with-hermes-skill   Also install the optional Hermes skill, if Hermes is present
  --dry-run             Show what would happen; change nothing
  -h, --help            This text

Examples:
  ./install.sh
  ./install.sh --vault ~/Documents/work-vault --owner "Aaron"
  ./install.sh --vault /Volumes/Sync/work --with-hermes-skill
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --vault)   [ $# -ge 2 ] || { echo "--vault needs a path" >&2; exit 1; }; VAULT="$2"; shift 2 ;;
    --owner)   [ $# -ge 2 ] || { echo "--owner needs a name" >&2; exit 1; }; OWNER="$2"; shift 2 ;;
    --with-hermes-skill) WITH_SKILL=1; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 1 ;;
  esac
done

# --- expand a leading ~ without relying on eval ---------------------------------
case "$VAULT" in
  "~")   VAULT="$HOME" ;;
  "~/"*) VAULT="$HOME/${VAULT#\~/}" ;;
esac
# make absolute (portable: no readlink -f on macOS)
case "$VAULT" in
  /*) : ;;
  *)  VAULT="$(pwd)/$VAULT" ;;
esac

run() {
  if [ "$DRY" -eq 1 ]; then
    printf '  %s[dry-run]%s %s\n' "$c_dim" "$c_off" "$*"
  else
    "$@"
  fi
}

# --- platform check ------------------------------------------------------------
OS="$(uname -s 2>/dev/null || echo unknown)"
case "$OS" in
  Linux)  PLATFORM="linux" ;;
  Darwin) PLATFORM="macos" ;;
  *)      PLATFORM="other" ;;
esac
if grep -qi microsoft /proc/version 2>/dev/null; then PLATFORM="wsl"; fi

echo
echo "${c_bold}Work Memory Kit ${VERSION}${c_off}"
echo "${c_dim}platform: ${PLATFORM}   vault: ${VAULT}${c_off}"
echo

if [ "$PLATFORM" = "other" ]; then
  echo "${c_warn}This installer is written for bash (Linux, macOS, or WSL).${c_off}"
  echo "On native Windows, use WSL, or copy vault-template/ by hand — the vault"
  echo "itself is just markdown and needs no installer at all."
  echo
fi

# --- 1. the vault skeleton -----------------------------------------------------
echo "${c_bold}1. Vault structure${c_off}"
DIRS="Inbox Daily Meetings Projects People Reference Memory Templates Archive"
for d in $DIRS; do
  if [ -d "$VAULT/$d" ]; then
    printf '  %s= exists%s  %s/\n' "$c_dim" "$c_off" "$d"
  else
    run mkdir -p "$VAULT/$d"
    printf '  %s+ created%s %s/\n' "$c_ok" "$c_off" "$d"
  fi
done
echo

# --- 2. templates --------------------------------------------------------------
echo "${c_bold}2. Templates${c_off}"
copied=0; kept=0
for src in "$KIT_DIR"/vault-template/Templates/*.md; do
  [ -e "$src" ] || continue
  base="$(basename "$src")"
  dst="$VAULT/Templates/$base"
  if [ -e "$dst" ]; then
    printf '  %s= exists%s  Templates/%s\n' "$c_dim" "$c_off" "$base"; kept=$((kept+1))
  else
    run cp "$src" "$dst"
    printf '  %s+ added%s   Templates/%s\n' "$c_ok" "$c_off" "$base"; copied=$((copied+1))
  fi
done
echo "  ${c_dim}($copied added, $kept left alone — existing files are never overwritten)${c_off}"
echo

# --- 3. seed notes (only if absent) --------------------------------------------
echo "${c_bold}3. Seed notes${c_off}"
seed() {
  src="$1"; dst="$2"; label="$3"
  if [ -e "$dst" ]; then
    printf '  %s= exists%s  %s\n' "$c_dim" "$c_off" "$label"
    return 0
  fi
  if [ "$DRY" -eq 1 ]; then
    printf '  %s[dry-run]%s would create %s\n' "$c_dim" "$c_off" "$label"
    return 0
  fi
  mkdir -p "$(dirname "$dst")"
  if [ -n "$OWNER" ]; then
    sed "s/{{OWNER}}/$OWNER/g; s/{{DATE}}/$(date +%Y-%m-%d)/g" "$src" > "$dst"
  else
    sed "s/{{OWNER}}/me/g; s/{{DATE}}/$(date +%Y-%m-%d)/g" "$src" > "$dst"
  fi
  printf '  %s+ seeded%s %s\n' "$c_ok" "$c_off" "$label"
}
seed "$KIT_DIR/vault-template/Memory/about-me.md"     "$VAULT/Memory/about-me.md"     "Memory/about-me.md"
seed "$KIT_DIR/vault-template/Memory/work-context.md" "$VAULT/Memory/work-context.md" "Memory/work-context.md"
seed "$KIT_DIR/vault-template/memory-index.md"        "$VAULT/memory-index.md"        "memory-index.md"
seed "$KIT_DIR/vault-template/README.md"              "$VAULT/README.md"              "README.md (how to use this vault)"
echo

# --- 4. the scanner ------------------------------------------------------------
echo "${c_bold}4. Index scanner${c_off}"
BIN_DIR="$HOME/.local/bin"
if [ -d "$KIT_DIR/bin" ]; then
  if [ "$DRY" -eq 0 ]; then mkdir -p "$BIN_DIR"; fi
  dst="$BIN_DIR/vault-scan"
  if [ -e "$dst" ]; then
    printf '  %s= exists%s  %s (leave it; re-run with --force to replace)\n' "$c_dim" "$c_off" "$dst"
  else
    run cp "$KIT_DIR/bin/vault-scan.py" "$dst"
    run chmod +x "$dst"
    printf '  %s+ installed%s %s\n' "$c_ok" "$c_off" "$dst"
  fi
  # remember the vault path so the scanner needs no arguments
  cfg="$HOME/.config/work-memory-kit"
  if [ "$DRY" -eq 0 ]; then
    mkdir -p "$cfg"
    printf 'VAULT="%s"\n' "$VAULT" > "$cfg/vault.env"
  fi
  printf '  %s+ recorded%s %s/vault.env\n' "$c_ok" "$c_off" "$cfg"
else
  printf '  %s! no bin/ directory in the kit — skipping${c_off}\n' "$c_warn"
fi
echo

# --- 5. optional Hermes skill --------------------------------------------------
echo "${c_bold}5. Hermes skill (optional)${c_off}"
HERMES_SKILLS="${HERMES_SKILLS_DIR:-$HOME/.hermes/skills}"
if [ "$WITH_SKILL" -eq 1 ]; then
  if [ -d "$HOME/.hermes" ]; then
    dst="$HERMES_SKILLS/note-taking/work-vault-memory"
    if [ -e "$dst" ]; then
      printf '  %s= exists%s  %s\n' "$c_dim" "$c_off" "$dst"
    else
      run mkdir -p "$dst"
      run cp "$KIT_DIR/skills/work-vault-memory/SKILL.md" "$dst/SKILL.md"
      printf '  %s+ installed%s %s\n' "$c_ok" "$c_off" "$dst"
    fi
  else
    printf '  %s! no ~/.hermes found — skipping (the vault does not need Hermes)${c_off}\n' "$c_warn"
  fi
else
  printf '  %s- skipped%s (pass --with-hermes-skill to install it)\n' "$c_dim" "$c_off"
fi
echo

# --- done ----------------------------------------------------------------------
echo "${c_bold}Done.${c_off}"
echo
echo "  Vault:   ${c_bold}${VAULT}${c_off}"
echo
echo "  Next:"
echo "    1. Open the vault in Obsidian:  ${c_dim}Open folder as vault -> ${VAULT}${c_off}"
echo "    2. Fill in ${c_bold}Memory/about-me.md${c_off} and ${c_bold}Memory/work-context.md${c_off}"
echo "       — these are the identity layer; everything else is notes."
echo "    3. Build the index:             ${c_dim}vault-scan${c_off}"
echo "    4. Daily note:                  ${c_dim}cp Templates/daily-note.md Daily/\$(date +%F).md${c_off}"
echo
echo "  ${c_dim}The vault is plain markdown. Nothing here phones home, and nothing"
echo "  is shared with any other vault or machine unless you sync it yourself.${c_off}"
echo
