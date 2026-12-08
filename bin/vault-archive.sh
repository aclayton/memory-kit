#!/bin/sh
# vault-archive.sh — safe archive for vault notes before deletion.
#
# Vaults are usually NOT git-tracked, so a deletion is permanent.  Archiving is
# the only safety net.  This tool copies each file to a dated directory outside
# the vault (preserving the vault-relative path) and records the move in a
# manifest — so a year later the "why" is not lost.
#
# Usage
# -----
#   vault-archive.sh FILE [FILE...]
#   vault-archive.sh --dry-run FILE [...]
#   vault-archive.sh --vault ~/Documents/vault FILE [...]
#
#   MEMORY_KIT_ARCHIVE=/mnt/backup/vault-archive vault-archive.sh FILE
#
# The archive directory defaults to:
#   ${MEMORY_KIT_ARCHIVE:-$HOME/.local/state/memory-kit/archive/<YYYY-MM-DD>}
#
# Each archived file lands at <archive>/<vault-relative-path>, e.g.
#   Personal/note.md  →  .../archive/2026-12-08/Personal/note.md
#
# A MANIFEST.txt in the archive directory records: original path, archive path,
# timestamp, size, and a blank `reason:` line for the user to fill in.
#
# Rules
# -----
# * Never deletes the source — the caller does that, deliberately.
# * Refuses to write if the archive directory is inside the vault.
# * Idempotent: if the destination already exists it is skipped.
# * Exit non-zero with a clear message on a missing source file.
# * POSIX-sh compatible; never uses readlink -f (absent on macOS).

set -e

# --- helpers ---------------------------------------------------------------

warn() { printf '%s\n' "$*" >&2; }
die()  { warn "$*"; exit 1; }

# Resolve a directory to an absolute physical path without readlink -f.
# Works by cd-ing into it and printing the physical working directory.
_physdir() {
    ( cd "$1" 2>/dev/null && pwd -P ) || echo "$1"
}

# True (exit 0) if $2 lives inside $1; false (exit 1) otherwise.
# Uses python3 for reliable path resolution across symlinks and mounts.
_inside() {
    python3 -c "
import os, sys
parent = os.path.realpath(os.path.expanduser(sys.argv[1]))
child  = os.path.realpath(os.path.expanduser(sys.argv[2]))
sys.exit(0 if child == parent or child.startswith(parent + os.sep) else 1)
" "$1" "$2"
}

_resolve_vault() {
    if [ -n "${VAULT_CLI:-}" ]; then
        printf '%s\n' "$VAULT_CLI"
        return
    fi
    if [ -n "${VAULT:-}" ]; then
        printf '%s\n' "$VAULT"
        return
    fi
    for _cfg in \
        "$HOME/.config/memory-kit/vault.env" \
        "$HOME/.config/work-memory-kit/vault.env"
    do
        if [ -f "$_cfg" ]; then
            _val=$(sed -n 's/^[[:space:]]*VAULT[[:space:]]*=[[:space:]]*"\{0,1\}\([^"]*\)"\{0,1\}[[:space:]]*$/\1/p' "$_cfg" | head -1)
            if [ -n "$_val" ]; then
                printf '%s\n' "$_val"
                return
            fi
        fi
    done
    printf '%s/vault\n' "$(pwd)"
}

usage() {
    cat <<'USAGE'
Usage: vault-archive.sh [--vault PATH] [--dry-run] FILE [FILE...]

  --vault PATH   vault root (overrides $VAULT and config)
  --dry-run      show what would be done, write nothing
  --help         show this message

Environment:
  MEMORY_KIT_ARCHIVE   archive root (default ~/.local/state/memory-kit/archive)
USAGE
    exit 1
}

# --- argument parsing -----------------------------------------------------

VAULT_CLI=""
DRY_RUN=""

while [ $# -gt 0 ]; do
    case "$1" in
        --vault)   VAULT_CLI="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1;    shift   ;;
        --help)    usage ;;
        -h)        usage ;;
        --)        shift; break ;;
        -*)        warn "Unknown option: $1"; usage ;;
        *)         break ;;
    esac
done

[ $# -eq 0 ] && { warn "No files specified."; usage; }

VAULT_DIR=$(_resolve_vault)
[ -d "$VAULT_DIR" ] || die "vault not found: $VAULT_DIR"

# Resolve the vault to a physical path so relative-path computation is reliable.
VAULT_DIR=$(_physdir "$VAULT_DIR")

TODAY=$(date +%Y-%m-%d)
ARCHIVE_ROOT="${MEMORY_KIT_ARCHIVE:-$HOME/.local/state/memory-kit/archive}"
ARCHIVE_DIR="$ARCHIVE_ROOT/$TODAY"

# --- safety: refuse to archive inside the vault ---------------------------

ARCHIVE_DIR=$(_physdir "$ARCHIVE_DIR" 2>/dev/null || printf '%s' "$ARCHIVE_DIR")
if _inside "$VAULT_DIR" "$ARCHIVE_DIR"; then
    die "refusing: archive directory ($ARCHIVE_DIR) is inside the vault ($VAULT_DIR)
       set MEMORY_KIT_ARCHIVE to a location outside the vault"
fi

# --- process each file ----------------------------------------------------

status=0
for SRC in "$@"; do
    # Resolve source to an absolute path.
    case "$SRC" in
        /*) ABS="$SRC" ;;
        *)  ABS="$(pwd)/$SRC" ;;
    esac

    if [ ! -f "$ABS" ]; then
        warn "missing file: $SRC"
        status=1
        continue
    fi

    # Compute vault-relative path.  If the file is not inside the vault the
    # relative path may start with ../ — that's fine; the archive preserves the
    # absolute relationship.
    REL="${ABS#"$VAULT_DIR/"}"
    if [ "$REL" = "$ABS" ]; then
        # ABS did not start with VAULT_DIR/ — file is outside the vault.
        # Use the full absolute path as the relative key.
        REL="$ABS"
    fi

    DEST="$ARCHIVE_DIR/$REL"
    DESTDIR=$(dirname "$DEST")

    if [ -f "$DEST" ]; then
        warn "skipping (already archived): $REL"
        continue
    fi

    SIZE=$(wc -c < "$ABS" | tr -d ' ')
    TS=$(date -u +%Y-%m-%dT%H:%M:%SZ)

    if [ -n "$DRY_RUN" ]; then
        printf '[DRY RUN] %s  →  %s  (%s bytes)\n' "$REL" "$DEST" "$SIZE"
    else
        mkdir -p "$DESTDIR"
        cp "$ABS" "$DEST"
        printf '%s\n' "$DEST" >> "$ARCHIVE_DIR/MANIFEST.txt.tmp"
        printf '%s  →  %s  (%s bytes)\n' "$REL" "$DEST" "$SIZE"
    fi

    # Append to manifest (one atomic write per file, even in dry-run we
    # don't write the manifest).
    if [ -z "$DRY_RUN" ]; then
        cat >> "$ARCHIVE_DIR/MANIFEST.txt" <<MANIFEST
original:  $ABS
archive:   $DEST
timestamp: $TS
size:      $SIZE
reason:    
---
MANIFEST
    fi
done

exit "$status"
