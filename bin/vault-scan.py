#!/usr/bin/env python3
"""
vault-scan — build memory-index.md for a markdown vault.

Resolves the vault path in this order:
    1. --vault PATH
    2. $VAULT
    3. ~/.config/memory-kit/vault.env   (written by install.sh)
    4. ./vault

Usage:
    vault-scan
    vault-scan --vault ~/Documents/vault
    VAULT=/tmp/v vault-scan
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

SKIP_DIRS = {".obsidian", ".git", ".trash", ".stfolder", "processed", "node_modules", "Templates"}
SKIP_FILES = {"memory-index.md"}
INDEX_NAME = "memory-index.md"

CONFIG = Path.home() / ".config" / "memory-kit" / "vault.env"
# the kit was renamed; keep reading where the old name put it so an upgrade does not
# lose a recorded vault path
LEGACY_CONFIG = Path.home() / ".config" / "work-memory-kit" / "vault.env"


def resolve_vault(cli: str | None) -> Path:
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


def parse_frontmatter(text: str) -> dict[str, str]:
    fm: dict[str, str] = {}
    m = re.match(r"^---\n(.*?)\n---", text, re.DOTALL)
    if not m:
        return fm
    for line in m.group(1).splitlines():
        if ":" in line and not line.strip().startswith("#"):
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip().strip("[]").strip()
    return fm


def scan(vault: Path) -> list[dict]:
    notes: list[dict] = []
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for fname in sorted(files):
            if fname in SKIP_FILES or not fname.endswith(".md"):
                continue
            fp = Path(root) / fname
            try:
                content = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            rel = fp.relative_to(vault)
            fm = parse_frontmatter(content)

            title = fm.get("title", "")
            if not title:
                m = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
                title = m.group(1).strip() if m else fname[:-3].replace("-", " ").title()

            tags = fm.get("tags", "")
            tag_list = [t.strip() for t in tags.split(",") if t.strip()] if isinstance(tags, str) else []

            note_date = fm.get("date", "") or datetime.fromtimestamp(fp.stat().st_mtime).strftime("%Y-%m-%d")
            folder = str(rel).split("/")[0] if "/" in str(rel) else "root"

            notes.append({
                "title": title,
                "path": str(rel),
                "folder": folder,
                "date": note_date,
                "tags": tag_list,
                "actions": re.findall(r"-\s*\[\s*\]\s+(.+)", content),
            })
    return notes


def build_index(notes: list[dict], vault: Path) -> str:
    now = datetime.now()
    week_ago = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    by_date = sorted(notes, key=lambda n: n["date"], reverse=True)
    recent = [n for n in by_date if n["date"] >= week_ago]

    all_tags: dict[str, list[str]] = {}
    for n in notes:
        for t in n["tags"]:
            if t:
                all_tags.setdefault(t, []).append(n["title"])

    # Carry the PATH through, not just the title: a title is not a filename, so a
    # title-targeted link can never resolve. Per-note cap, newest first — a flat
    # slice lets whichever note os.walk hits first consume the whole section.
    actions = [(n["title"], a, n["path"]) for n in by_date for a in n["actions"][:4]]

    # Folders = what is actually on disk, not a hardcoded list, so this stays
    # correct when the vault grows a folder the kit never knew about.
    folders = sorted(
        {n["folder"] for n in notes}
        | {d.name for d in vault.iterdir() if d.is_dir() and d.name not in SKIP_DIRS and not d.name.startswith(".")}
    )

    L = ["---", f"date: {now.strftime('%Y-%m-%d')}", "type: system",
         "tags: [index, system, memory]", "---", "", "# Memory Index", "",
         f"> Auto-maintained by vault-scan. Do not edit by hand. ({len(notes)} notes)",
         "", "## Recent Notes (Last 7 Days)", ""]
    L += [f"- [{n['date']}] [[{n['path'][:-3]}|{n['title']}]]" for n in recent[:20]] or ["_No recent notes_"]

    L += ["", "## Tags Index", ""]
    L += [f"- **{t}** ({len(all_tags[t])}): {', '.join(all_tags[t][:5])}" for t in sorted(all_tags)] or ["_No tags yet_"]

    L += ["", "## Open Action Items", ""]
    L += [f"- [ ] {re.sub(r'#w+', '', a).strip()} — [[{p[:-3]}|{ti}]]" for ti, a, p in actions[:40]] or ["_No open action items_"]

    L += ["", "## Notes by Folder", ""]
    for folder in folders:
        fn = [n for n in notes if n["folder"] == folder]
        L.append(f"### {folder}")
        if fn:
            L += [f"- [{n['date']}] [[{n['path'][:-3]}|{n['title']}]] — {len(n['actions'])} actions"
                  for n in sorted(fn, key=lambda x: x["date"], reverse=True)[:10]]
        else:
            L.append("_No notes_")
        L.append("")

    L += ["---", f"_Last scan: {now.isoformat(timespec='seconds')}_"]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build memory-index.md for a markdown vault.")
    ap.add_argument("--vault", help="vault path (overrides $VAULT and the config file)")
    ap.add_argument("--dry-run", action="store_true", help="print the index, write nothing")
    args = ap.parse_args()

    vault = resolve_vault(args.vault)
    if not vault.is_dir():
        print(f"vault not found: {vault}", file=sys.stderr)
        print("pass --vault PATH, or set $VAULT, or re-run install.sh", file=sys.stderr)
        return 1

    notes = scan(vault)
    index = build_index(notes, vault)
    target = vault / INDEX_NAME

    if args.dry_run:
        print(index)
        return 0

    target.write_text(index, encoding="utf-8")
    print(f"vault:  {vault}")
    print(f"notes:  {len(notes)}")
    print(f"index:  {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
