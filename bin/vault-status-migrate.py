#!/usr/bin/env python3
"""Add a machine-checkable `standing:` field to every vault note's frontmatter.

Why this exists
---------------
The vault had no way to say which note was authoritative. Two competing
iPhone-shortcut designs coexisted — one literally marked "Final Version" — and
nothing could tell which had replaced which. A reader (human or agent) retrieves
both with equal confidence and picks the wrong one half the time.

`standing` makes that machine-checkable, so the index can warn instead of shrug.

Why `standing` and not `status`
-------------------------------
`status:` is ALREADY in use across the vault as free-text human prose — and it is
load-bearing prose: "RECOMMENDATION — for group conscience, not adopted",
"final — for presentation at NASCNA", "resolved (partial — see remaining)".
Overloading it with a controlled vocabulary would destroy that, and normalising
those 34 notes to four keywords would throw away real information.

The two are different axes, so they get different fields:

  status:    free text — where a human is with the document      (left alone)
  standing:  controlled — whether the note still stands          (added here)

This tool NEVER touches `status:`. It only adds/updates `standing:`.

Values
------
  current     live and believed accurate — the default for anything hand-written
  generated   produced by a cron job; a log, not knowledge
  superseded  replaced by another note (the replacement is named in `superseded_by`)
  historical  kept for the record, no longer operative

Usage
-----
  vault-status-migrate.py --dry-run     # show what would change, write nothing
  vault-status-migrate.py               # apply
  vault-status-migrate.py --vault ~/Documents/vault
  VAULT=/tmp/v vault-status-migrate.py
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {".obsidian", ".git", ".trash", ".stfolder", "processed", "node_modules", "Templates"}
SKIP_FILES = {"memory-index.md"}

CONFIG = Path.home() / ".config" / "memory-kit" / "vault.env"
LEGACY_CONFIG = Path.home() / ".config" / "work-memory-kit" / "vault.env"

# Cron output is a log, not knowledge. Matched on path so it stays correct as
# the jobs keep writing new dated files.
GENERATED = [
    re.compile(r"^Daily/\d{4}-\d{2}-\d{2}-session-checkpoint\.md$"),
    re.compile(r"^Magick/magick-planetary-working-\d{4}-\d{2}-\d{2}(-\d{4})?\.md$"),
    re.compile(r"^Personal/finance/(financial-review|trends)-.*\.md$"),
]

# Notes a human has confirmed are replaced. Add to this map as the vault review
# finds more; never guess — a wrong "superseded" hides a live note.
SUPERSEDED: dict[str, str] = {
    "obsidian-vault-plan.md":
        "describes an architecture that was never built; superseded by the working vault",
    "iphone-shortcut-final-setup.md":
        "iphone-shortcut-ask-hermes.md",
}


def resolve_vault(cli: str | None) -> Path:
    """Resolve the vault path in the same order as vault-scan.py."""
    if cli:
        return Path(os.path.expanduser(cli))
    if os.environ.get("VAULT"):
        return Path(os.path.expanduser(os.environ["VAULT"]))
    for cfg in (CONFIG, LEGACY_CONFIG):
        if not cfg.exists():
            continue
        for line in cfg.read_text().splitlines():
            m = re.match(r'\s*VAULT\s*=\s*"?([^"]+)"?\s*$', line)
            if m:
                return Path(os.path.expanduser(m.group(1)))
    return Path.cwd() / "vault"


def classify(rel: str) -> tuple[str, str]:
    """Return (standing, superseded_by)."""
    for pat in GENERATED:
        if pat.match(rel):
            return "generated", ""
    if rel in SUPERSEDED:
        return "superseded", SUPERSEDED[rel]
    return "current", ""


def add_standing(content: str, standing: str, superseded_by: str) -> str:
    """Insert standing/superseded_by as the first key in existing frontmatter.

    Creates a frontmatter block if the note has none.  Preserves every other
    key untouched — in particular `status:` (free-text human prose) and
    `tags:` (single-line inline list).
    """
    fm = re.match(r"^---\n(.*?)\n---", content, re.DOTALL)
    if not fm:
        block = f"---\nstanding: {standing}\n"
        if superseded_by:
            block += f"superseded_by: {superseded_by}\n"
        return block + "---\n" + content.lstrip("\n")

    body = fm.group(1)
    if re.search(r"^standing\s*:", body, re.M):
        return content                                    # already migrated

    lines = [f"standing: {standing}"]
    if superseded_by:
        lines.append(f"superseded_by: {superseded_by}")

    # standing is always the first frontmatter key.
    out = lines + body.split("\n")
    return content[: fm.start()] + "---\n" + "\n".join(out) + "\n---" + content[fm.end():]


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Add a machine-checkable `standing:` field to every note's frontmatter.")
    ap.add_argument("--vault", help="vault path (overrides $VAULT and the config file)")
    ap.add_argument("--dry-run", action="store_true", help="show changes, write nothing")
    args = ap.parse_args()

    vault = resolve_vault(args.vault)
    if not vault.is_dir():
        print(f"vault not found: {vault}", file=sys.stderr)
        print("pass --vault PATH, or set $VAULT, or re-run install.sh", file=sys.stderr)
        return 1

    counts: dict[str, int] = {}
    changes: list[str] = []
    for path in sorted(vault.rglob("*.md")):
        rel = str(path.relative_to(vault))
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name in SKIP_FILES:
            continue

        try:
            content = path.read_text()
        except Exception as exc:                                    # noqa: BLE001
            print(f"  ! unreadable: {rel} ({exc})", file=sys.stderr)
            continue

        standing, sup = classify(rel)
        new = add_standing(content, standing, sup)
        if new == content:
            if re.search(r"^standing\s*:", content, re.M):
                counts[f"{standing} (already set)"] = counts.get(f"{standing} (already set)", 0) + 1
            continue

        counts[standing] = counts.get(standing, 0) + 1
        changes.append(rel)
        if not args.dry_run:
            path.write_text(new)

    verb = "WOULD CHANGE" if args.dry_run else "CHANGED"
    print(f"\n{verb}: {len(changes)} note(s)\n")
    for rel in changes:
        print(f"  {rel}")
    print("\nby standing:")
    for k in sorted(counts):
        print(f"  {k:22s} {counts[k]}")
    if args.dry_run:
        print("\n(dry run — nothing written)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
