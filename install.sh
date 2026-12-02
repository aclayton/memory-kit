#!/usr/bin/env bash
#
# Memory Kit — installer
#
# Creates a self-contained markdown memory vault (Obsidian-compatible) on any
# machine. The vault is plain files: it works with Obsidian, any editor, or
# nothing at all. The Hermes skill layer is optional.
#
# Idempotent: safe to re-run. It NEVER overwrites a note that already exists.
#
# Two optional extras, both off by default, both degradable:
#   --with-hermes-skill   install the agent skill, if Hermes is present
#   --with-cron           schedule the daily index scan, if cron is available
#
set -euo pipefail

VERSION="1.2.0"
KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

VAULT="${HOME}/vault"
VAULT_SET=0
OWNER=""
WITH_SKILL=0
WITH_CRON=0
CRON_AT="07:15"
CRON_AT_SET=0
DRY=0
CRON_INSTALLED=0
CRON_MARK="# memory-kit"
CRON_MARK_LEGACY="# work-memory-kit"   # written by versions before the kit was renamed

c_bold=""; c_dim=""; c_ok=""; c_warn=""; c_off=""
if [ -t 1 ]; then
  c_bold=$'\033[1m'; c_dim=$'\033[2m'; c_ok=$'\033[32m'; c_warn=$'\033[33m'; c_off=$'\033[0m'
fi

usage() {
  cat <<EOF
${c_bold}Memory Kit ${VERSION}${c_off}

Creates a portable markdown memory vault for work.

Usage:
  ./install.sh [options]

Options:
  --vault PATH          Where to create the vault   (default: ~/vault)
  --owner NAME          Your name, seeded into the profile note
  --with-hermes-skill   Also install the optional Hermes skill, if Hermes is present
  --with-cron           Also schedule the daily index scan, if cron is available
  --cron-at HH:MM       When that scan runs, 24-hour (default: 07:15)
  --dry-run             Show what would happen; change nothing
  -h, --help            This text

Examples:
  ./install.sh
  ./install.sh --vault ~/Documents/vault --owner "Aaron"
  ./install.sh --vault /Volumes/Sync/work --with-hermes-skill
  ./install.sh --with-cron --cron-at 06:30
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --vault)   [ $# -ge 2 ] || { echo "--vault needs a path" >&2; exit 1; }; VAULT="$2"; VAULT_SET=1; shift 2 ;;
    --owner)   [ $# -ge 2 ] || { echo "--owner needs a name" >&2; exit 1; }; OWNER="$2"; shift 2 ;;
    --with-hermes-skill) WITH_SKILL=1; shift ;;
    --with-cron) WITH_CRON=1; shift ;;
    --cron-at) [ $# -ge 2 ] || { echo "--cron-at needs a time (HH:MM)" >&2; exit 1; }; CRON_AT="$2"; CRON_AT_SET=1; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 1 ;;
  esac
done

# --- validate the schedule before anything is created --------------------------
if [ "$CRON_AT_SET" -eq 1 ] && [ "$WITH_CRON" -eq 0 ]; then
  echo "--cron-at only means something with --with-cron" >&2
  exit 1
fi
if [ "$WITH_CRON" -eq 1 ]; then
  case "$CRON_AT" in
    [0-2][0-9]:[0-5][0-9]) ;;
    *) echo "--cron-at must be HH:MM in 24-hour time, got: $CRON_AT" >&2; exit 1 ;;
  esac
  CRON_HOUR="${CRON_AT%%:*}"
  CRON_MIN="${CRON_AT##*:}"
  if [ "$CRON_HOUR" -gt 23 ]; then
    echo "--cron-at hour out of range (00-23), got: $CRON_AT" >&2
    exit 1
  fi
  # write the crontab fields unpadded: 15 7, not 15 07
  CRON_HOUR="${CRON_HOUR#0}"; [ -n "$CRON_HOUR" ] || CRON_HOUR=0
  CRON_MIN="${CRON_MIN#0}";   [ -n "$CRON_MIN" ]  || CRON_MIN=0
fi

# --- an earlier version of this kit defaulted to ~/work-vault -------------------
# Re-running on a machine that already has one must not quietly create a second vault,
# so keep using the old location unless the caller named a path themselves.
LEGACY_VAULT="${HOME}/work-vault"
LEGACY_USED=0
if [ "$VAULT_SET" -eq 0 ] && [ -d "$LEGACY_VAULT" ] && [ ! -d "${HOME}/vault" ]; then
  VAULT="$LEGACY_VAULT"
  LEGACY_USED=1
fi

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
echo "${c_bold}Memory Kit ${VERSION}${c_off}"
echo "${c_dim}platform: ${PLATFORM}   vault: ${VAULT}${c_off}"
echo

if [ "$LEGACY_USED" -eq 1 ]; then
  echo "${c_dim}Found the vault an earlier version created at ${LEGACY_VAULT} — using it,"
  echo "rather than starting a second one. Pass --vault PATH to choose elsewhere.${c_off}"
  echo
fi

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
  cfg="$HOME/.config/memory-kit"
  if [ "$DRY" -eq 1 ]; then
    printf '  %s[dry-run]%s would write %s/vault.env\n' "$c_dim" "$c_off" "$cfg"
  else
    mkdir -p "$cfg"
    printf 'VAULT="%s"\n' "$VAULT" > "$cfg/vault.env"
    printf '  %s+ recorded%s %s/vault.env\n' "$c_ok" "$c_off" "$cfg"
  fi
else
  printf '  %s! no bin/ directory in the kit — skipping%s\n' "$c_warn" "$c_off"
fi
echo

# --- 5. scheduled index scan (optional) ----------------------------------------
echo "${c_bold}5. Scheduled index scan (optional)${c_off}"
if [ "$WITH_CRON" -eq 0 ]; then
  printf '  %s- skipped%s (pass --with-cron to schedule it)\n' "$c_dim" "$c_off"
elif [ ! -e "$BIN_DIR/vault-scan" ] && [ "$DRY" -eq 0 ]; then
  printf '  %s! the scanner is not installed — nothing to schedule%s\n' "$c_warn" "$c_off"
else
  LOG_DIR="$HOME/.local/state/memory-kit"
  SCAN_LOG="$LOG_DIR/vault-scan.log"
  # cron runs with a bare PATH; name the interpreters we depend on explicitly.
  CRON_LINE="${CRON_MIN} ${CRON_HOUR} * * * PATH=/usr/local/bin:/usr/bin:/bin \"${BIN_DIR}/vault-scan\" >> \"${SCAN_LOG}\" 2>&1 ${CRON_MARK}"

  if [ "$DRY" -eq 1 ]; then
    printf '  %s[dry-run]%s would create %s\n' "$c_dim" "$c_off" "$LOG_DIR"
    printf '  %s[dry-run]%s would add one crontab entry:\n' "$c_dim" "$c_off"
    printf '            %s\n' "$CRON_LINE"
  elif ! command -v crontab >/dev/null 2>&1; then
    printf '  %s! no crontab command on this machine — not scheduled%s\n' "$c_warn" "$c_off"
    printf '    The scan still works; run it yourself, or hand this line to whatever\n'
    printf '    scheduler you do have:\n\n'
    printf '      %s\n\n' "$CRON_LINE"
  else
    run mkdir -p "$LOG_DIR"
    tmp="$(mktemp)"
    # keep every other entry the user has, drop any previous line from this kit
    # drop this kit's line under its current name, and any left under the old one
    crontab -l 2>/dev/null | grep -v -F "$CRON_MARK" | grep -v -F "$CRON_MARK_LEGACY" > "$tmp" || true
    printf '%s\n' "$CRON_LINE" >> "$tmp"
    if crontab "$tmp" 2>/dev/null; then
      CRON_INSTALLED=1
      printf '  %s+ scheduled%s the index scan for %s daily\n' "$c_ok" "$c_off" "$CRON_AT"
      printf '    %s%s%s\n' "$c_dim" "$CRON_LINE" "$c_off"
      printf '    log: %s\n' "$SCAN_LOG"
    else
      printf '  %s! crontab refused the entry — not scheduled%s\n' "$c_warn" "$c_off"
      printf '    Managed work machines often block user cron. Add this line yourself\n'
      printf '    if you can, or just run %svault-scan%s by hand:\n\n' "$c_dim" "$c_off"
      printf '      %s\n\n' "$CRON_LINE"
    fi
    rm -f "$tmp"
  fi
fi
echo

# --- 6. optional Hermes skill --------------------------------------------------
echo "${c_bold}6. Hermes skill (optional)${c_off}"
HERMES_SKILLS="${HERMES_SKILLS_DIR:-$HOME/.hermes/skills}"
if [ "$WITH_SKILL" -eq 1 ]; then
  if [ -d "$HOME/.hermes" ]; then
    dst="$HERMES_SKILLS/note-taking/memory-vault"
    if [ -e "$dst" ]; then
      printf '  %s= exists%s  %s\n' "$c_dim" "$c_off" "$dst"
    else
      run mkdir -p "$dst"
      run cp "$KIT_DIR/skills/memory-vault/SKILL.md" "$dst/SKILL.md"
      printf '  %s+ installed%s %s\n' "$c_ok" "$c_off" "$dst"
    fi
  else
    printf '  %s! no ~/.hermes found — skipping (the vault does not need Hermes)%s\n' "$c_warn" "$c_off"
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
if [ "$CRON_INSTALLED" -eq 1 ]; then
  echo "    5. The index now refreshes itself at ${CRON_AT}:  ${c_dim}crontab -l${c_off}"
  echo "       To stop it:  ${c_dim}crontab -l | grep -v memory-kit | crontab -${c_off}"
fi
echo
echo "  ${c_dim}The vault is plain markdown. Nothing here phones home, and nothing"
echo "  is shared with any other vault or machine unless you sync it yourself.${c_off}"
echo
