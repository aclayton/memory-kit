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
# Three optional extras, all off by default, all degradable:
#   --with-hermes-skill   install the agent skill, if Hermes is present
#   --with-cron           schedule the daily index scan, if cron is available
#   --with-evening-scan   add a second scan after the day's writers, so notes
#                         written today are indexed tonight instead of tomorrow
#
set -euo pipefail

VERSION="1.3.0"
KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

VAULT="${HOME}/vault"
VAULT_SET=0
OWNER=""
WITH_SKILL=0
WITH_CRON=0
WITH_EVENING=0
CRON_AT="07:15"
CRON_AT_SET=0
EVENING_AT="23:15"
EVENING_AT_SET=0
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
  --with-evening-scan   Also scan in the evening, after the day's writers run
  --evening-at HH:MM    When that second scan runs, 24-hour (default: 23:15)
  --dry-run             Show what would happen; change nothing
  -h, --help            This text

Examples:
  ./install.sh
  ./install.sh --vault ~/Documents/vault --owner "Aaron"
  ./install.sh --vault /Volumes/Sync/work --with-hermes-skill
  ./install.sh --with-cron --cron-at 06:30
  ./install.sh --with-cron --with-evening-scan
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --vault)   [ $# -ge 2 ] || { echo "--vault needs a path" >&2; exit 1; }; VAULT="$2"; VAULT_SET=1; shift 2 ;;
    --owner)   [ $# -ge 2 ] || { echo "--owner needs a name" >&2; exit 1; }; OWNER="$2"; shift 2 ;;
    --with-hermes-skill) WITH_SKILL=1; shift ;;
    --with-cron) WITH_CRON=1; shift ;;
    --with-evening-scan) WITH_EVENING=1; WITH_CRON=1; shift ;;
    --cron-at) [ $# -ge 2 ] || { echo "--cron-at needs a time (HH:MM)" >&2; exit 1; }; CRON_AT="$2"; CRON_AT_SET=1; shift 2 ;;
    --evening-at) [ $# -ge 2 ] || { echo "--evening-at needs a time (HH:MM)" >&2; exit 1; }; EVENING_AT="$2"; EVENING_AT_SET=1; shift 2 ;;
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
if [ "$EVENING_AT_SET" -eq 1 ] && [ "$WITH_EVENING" -eq 0 ]; then
  echo "--evening-at only means something with --with-evening-scan" >&2
  exit 1
fi

# split HH:MM into unpadded cron fields; a bad time is rejected before any file
# is created, so a typo cannot leave a half-built vault behind.
split_time() {  # $1 = HH:MM, $2 = flag name for the error message
  case "$1" in
    [0-2][0-9]:[0-5][0-9]) ;;
    *) echo "$2 must be HH:MM in 24-hour time, got: $1" >&2; exit 1 ;;
  esac
  h="${1%%:*}"; m="${1##*:}"
  if [ "$h" -gt 23 ]; then
    echo "$2 hour out of range (00-23), got: $1" >&2
    exit 1
  fi
  # write the crontab fields unpadded: 15 7, not 15 07
  h="${h#0}"; [ -n "$h" ] || h=0
  m="${m#0}"; [ -n "$m" ] || m=0
  printf '%s %s' "$m" "$h"
}

CRON_FIELDS=""
if [ "$WITH_CRON" -eq 1 ]; then
  CRON_FIELDS="$(split_time "$CRON_AT" "--cron-at")"
fi
EVENING_FIELDS=""
if [ "$WITH_EVENING" -eq 1 ]; then
  EVENING_FIELDS="$(split_time "$EVENING_AT" "--evening-at")"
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
seed "$KIT_DIR/vault-template/Memory/about-me.md"        "$VAULT/Memory/about-me.md"        "Memory/about-me.md"
seed "$KIT_DIR/vault-template/Memory/work-context.md"    "$VAULT/Memory/work-context.md"    "Memory/work-context.md"
seed "$KIT_DIR/vault-template/Memory/canonical-facts.md" "$VAULT/Memory/canonical-facts.md" "Memory/canonical-facts.md (the authority file)"
seed "$KIT_DIR/vault-template/memory-index.md"          "$VAULT/memory-index.md"           "memory-index.md"
seed "$KIT_DIR/vault-template/README.md"                "$VAULT/README.md"                 "README.md (how to use this vault)"
echo

# --- 4. the tools --------------------------------------------------------------
# Every executable in bin/ is installed, stripped of its extension, so adding a
# tool to the kit does not mean editing the installer. Anything already at the
# destination is left alone — this installer does not upgrade a machine behind
# the user's back.
echo "${c_bold}4. Tools${c_off}"
BIN_DIR="$HOME/.local/bin"
if [ -d "$KIT_DIR/bin" ]; then
  if [ "$DRY" -eq 0 ]; then mkdir -p "$BIN_DIR"; fi
  installed=0
  for src in "$KIT_DIR"/bin/*; do
    [ -f "$src" ] || continue
    case "$src" in *.pyc) continue ;; esac
    name="$(basename "$src")"
    name="${name%.py}"; name="${name%.sh}"
    dst="$BIN_DIR/$name"
    if [ -e "$dst" ]; then
      printf '  %s= exists%s  %s\n' "$c_dim" "$c_off" "$dst"
    else
      run cp "$src" "$dst"
      run chmod +x "$dst"
      printf '  %s+ installed%s %s\n' "$c_ok" "$c_off" "$dst"
      installed=$((installed+1))
    fi
  done
  echo "  ${c_dim}($installed installed; the rest were already there)${c_off}"
  # remember the vault path so the tools need no arguments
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

# --- 5. scheduled index scans (optional) ---------------------------------------
# One scan before the day's writing starts, so anything reading the index first
# thing gets a fresh one; an optional second scan at the end of the day, so notes
# written today are indexed tonight instead of waiting for tomorrow morning.
echo "${c_bold}5. Scheduled index scans (optional)${c_off}"
if [ "$WITH_CRON" -eq 0 ]; then
  printf '  %s- skipped%s (pass --with-cron to schedule it)\n' "$c_dim" "$c_off"
elif [ ! -e "$BIN_DIR/vault-scan" ] && [ "$DRY" -eq 0 ]; then
  printf '  %s! the scanner is not installed — nothing to schedule%s\n' "$c_warn" "$c_off"
else
  LOG_DIR="$HOME/.local/state/memory-kit"
  SCAN_LOG="$LOG_DIR/vault-scan.log"
  # cron runs with a bare PATH; name the interpreters we depend on explicitly.
  CRON_LINE="${CRON_FIELDS} * * * PATH=/usr/local/bin:/usr/bin:/bin \"${BIN_DIR}/vault-scan\" >> \"${SCAN_LOG}\" 2>&1 ${CRON_MARK}"
  EVENING_LINE="${EVENING_FIELDS} * * * PATH=/usr/local/bin:/usr/bin:/bin \"${BIN_DIR}/vault-scan\" >> \"${SCAN_LOG}\" 2>&1 ${CRON_MARK}"

  if [ "$DRY" -eq 1 ]; then
    printf '  %s[dry-run]%s would create %s\n' "$c_dim" "$c_off" "$LOG_DIR"
    printf '  %s[dry-run]%s would add a crontab entry:\n' "$c_dim" "$c_off"
    printf '            %s\n' "$CRON_LINE"
    if [ "$WITH_EVENING" -eq 1 ]; then
      printf '  %s[dry-run]%s would add a second one:\n' "$c_dim" "$c_off"
      printf '            %s\n' "$EVENING_LINE"
    fi
  elif ! command -v crontab >/dev/null 2>&1; then
    printf '  %s! no crontab command on this machine — not scheduled%s\n' "$c_warn" "$c_off"
    printf '    The scan still works; run it yourself, or hand these lines to whatever\n'
    printf '    scheduler you do have:\n\n'
    printf '      %s\n\n' "$CRON_LINE"
    if [ "$WITH_EVENING" -eq 1 ]; then printf '      %s\n\n' "$EVENING_LINE"; fi
  else
    run mkdir -p "$LOG_DIR"
    tmp="$(mktemp)"
    # keep every other entry the user has, drop any previous line from this kit
    # (both scans carry the same marker, so both are replaced, never stacked),
    # and any left under the old kit name.
    crontab -l 2>/dev/null | grep -v -F "$CRON_MARK" | grep -v -F "$CRON_MARK_LEGACY" > "$tmp" || true
    printf '%s\n' "$CRON_LINE" >> "$tmp"
    if [ "$WITH_EVENING" -eq 1 ]; then printf '%s\n' "$EVENING_LINE" >> "$tmp"; fi
    if crontab "$tmp" 2>/dev/null; then
      CRON_INSTALLED=1
      if [ "$WITH_EVENING" -eq 1 ]; then
        printf '  %s+ scheduled%s the index scan for %s and %s daily\n' "$c_ok" "$c_off" "$CRON_AT" "$EVENING_AT"
      else
        printf '  %s+ scheduled%s the index scan for %s daily\n' "$c_ok" "$c_off" "$CRON_AT"
      fi
      printf '    %s%s%s\n' "$c_dim" "$CRON_LINE" "$c_off"
      if [ "$WITH_EVENING" -eq 1 ]; then printf '    %s%s%s\n' "$c_dim" "$EVENING_LINE" "$c_off"; fi
      printf '    log: %s\n' "$SCAN_LOG"
    else
      printf '  %s! crontab refused the entry — not scheduled%s\n' "$c_warn" "$c_off"
      printf '    Managed work machines often block user cron. Add these lines yourself\n'
      printf '    if you can, or just run %svault-scan%s by hand:\n\n' "$c_dim" "$c_off"
      printf '      %s\n\n' "$CRON_LINE"
      if [ "$WITH_EVENING" -eq 1 ]; then printf '      %s\n\n' "$EVENING_LINE"; fi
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
echo "    3. Start ${c_bold}Memory/canonical-facts.md${c_off} — it outranks every other note."
echo "       Add a fact there first, with a source and a date, and link to it"
echo "       rather than restating it elsewhere."
echo "    4. Build the index:             ${c_dim}vault-scan${c_off}"
echo "    5. Daily note:                  ${c_dim}cp Templates/daily-note.md Daily/\$(date +%F).md${c_off}"
if [ "$CRON_INSTALLED" -eq 1 ]; then
  echo "    6. The index now refreshes itself at ${CRON_AT}:  ${c_dim}crontab -l${c_off}"
  echo "       To stop it:  ${c_dim}crontab -l | grep -v memory-kit | crontab -${c_off}"
fi
echo
echo "  ${c_dim}Other tools land in ${BIN_DIR}: ${c_off}"
echo "  ${c_dim}audit-wikilinks        measure wikilink health before and after edits${c_off}"
echo "  ${c_dim}vault-status-migrate   add the standing: field to notes that lack it${c_off}"
echo "  ${c_dim}vault-archive          archive a note outside the vault before deleting it${c_off}"
echo
echo "  ${c_dim}The vault is plain markdown. Nothing here phones home, and nothing"
echo "  is shared with any other vault or machine unless you sync it yourself.${c_off}"
echo
