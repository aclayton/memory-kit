#!/usr/bin/env python3
"""Measure wikilink health in the vault.

A wikilink resolves by **filename** (minus .md) or by the target's frontmatter
`aliases:` — NEVER by title or heading. A vault whose files are kebab-case.md but
whose links are written in title style therefore has a graph that looks fine in
the editor and connects nothing.

Three false-positive sources, all of which produce wrong numbers if ignored:

  * **Code spans and fenced blocks.** Wikilinks inside documentation
    (`[[like this]]` in a template) are placeholders, not links. Stripped.
  * **Path-style links.** `[[Personal/finance/note]]` resolves in Obsidian; an
    audit that only compares basenames calls it dangling.
  * **Date formats.** Links read `Session Checkpoint — Nov 5, 2026` while files are
    `2026-11-05-session-checkpoint.md`. These resolve ONLY via an alias — never let
    token-overlap scoring decide one, or it maps a 10-30 link to the 10-04 note and
    looks confident while being simply wrong.

Writes nothing. Run before and after any bulk note/frontmatter edit.

Usage
-----
  audit-wikilinks.py                         # summary + dangling targets
  audit-wikilinks.py --verbose               # also show which note each dangling link lives in
  audit-wikilinks.py --unlinked              # knowledge notes with no links in or out
  audit-wikilinks.py --vault ~/Documents/vault
  VAULT=/tmp/v audit-wikilinks.py
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

SKIP_DIRS = {".obsidian", ".git", ".trash", ".stfolder", "processed", "node_modules", "Templates"}
SKIP_FILES = {"memory-index.md"}
NOT_NOTES = re.compile(r"\.(json|ya?ml|csv|txt)$|^[A-Z]{1,5}\.[A-Z]{1,3}$|^\.\.\.$")

CONFIG = Path.home() / ".config" / "memory-kit" / "vault.env"
LEGACY_CONFIG = Path.home() / ".config" / "work-memory-kit" / "vault.env"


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


def norm_target(raw: str) -> str:
    """Normalise a link target the way Obsidian does.

    Two things are stripped, both of which caused a false "dangling" in this
    auditor's own output:

    * a trailing `.md` — `[[Work/ORCNA-XXXVIII/actions.md]]` resolves fine
    * a backslash — a wikilink inside a markdown table is written `[[note\\|alias]]`,
      and Obsidian resolves it. Not stripping the backslash made the README's
      own links look broken.
    """
    t = raw.replace("\\", "").split("|")[0].split("#")[0].strip()
    return re.sub(r"\.md$", "", t, flags=re.I)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def strip_code(text: str) -> str:
    """Remove code spans and fenced blocks so placeholders are not counted."""
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return re.sub(r"`[^`\n]*`", "", text)


def _split_inline(raw: str) -> list:
    """Split an inline list on commas, respecting quotes.

    A naive `raw.split(",")` splits INSIDE a quoted alias — `['Financial Plan —
    Dude (Updated Oct 15, 2026)']` became two bogus aliases, so the real link
    silently failed to resolve. Quote-aware splitting is also what YAML does.
    """
    parts, buf, quote = [], [], None
    for ch in raw:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return [p.strip().strip('"').strip("'").strip() for p in parts if p.strip()]


def parse_aliases(fm_text: str) -> list:
    """Aliases as an inline list ['a', 'b'] OR a multi-line block. Both are handled."""
    m = re.search(r"^aliases:\s*\[(.*)\]\s*$", fm_text, re.M)
    if m:
        return _split_inline(m.group(1))
    m = re.search(r"^aliases:\s*\n((?:\s*-\s*.+\n?)+)", fm_text, re.M)
    if m:
        return [re.sub(r"^\s*-\s*", "", ln).strip().strip('"').strip("'")
                for ln in m.group(1).split("\n") if ln.strip()]
    return []


def collect(vault: Path) -> dict:
    """Walk the vault and collect every note's metadata."""
    notes = {}
    for path in sorted(vault.rglob("*.md")):
        if any(part in SKIP_DIRS for part in path.parts) or path.name in SKIP_FILES:
            continue
        text = path.read_text(errors="replace")
        fm = re.match(r"^---\n(.*?)\n---", text, re.DOTALL)
        fm_text = fm.group(1) if fm else ""
        rel = str(path.relative_to(vault))
        standing = ""
        sm = re.search(r"^standing:\s*(.+)$", fm_text, re.M)
        if sm:
            standing = sm.group(1).strip().strip('"').strip("'")
        notes[rel] = {
            "stem": rel[:-3],
            "basename": path.stem,
            "aliases": parse_aliases(fm_text),
            "standing": standing,
            "body": text[fm.end():] if fm else text,
        }
    return notes


def build_resolver(notes: dict) -> dict:
    """Every string that Obsidian would resolve: full paths, basenames, aliases."""
    resolvable = {}
    for rel, n in notes.items():
        for key in (n["stem"], n["basename"], *n["aliases"]):
            resolvable.setdefault(norm(key), rel)
    # Files the scanner deliberately skips still EXIST and Obsidian resolves them
    # — memory-index.md is the obvious one, and a link to it is not dangling.
    for skipped in SKIP_FILES:
        resolvable.setdefault(norm(skipped[:-3] if skipped.endswith(".md") else skipped),
                              skipped)
    return resolvable


def main() -> int:
    ap = argparse.ArgumentParser(description="Measure wikilink health in a markdown vault.")
    ap.add_argument("--vault", help="vault path (overrides $VAULT and the config file)")
    ap.add_argument("--verbose", action="store_true",
                    help="name the note each dangling link lives in")
    ap.add_argument("--unlinked", action="store_true",
                    help="report knowledge notes with no links in or out")
    args = ap.parse_args()

    vault = resolve_vault(args.vault)
    if not vault.is_dir():
        print(f"vault not found: {vault}", file=sys.stderr)
        print("pass --vault PATH, or set $VAULT, or re-run install.sh", file=sys.stderr)
        return 1

    notes = collect(vault)
    resolver = build_resolver(notes)

    total = resolved = 0
    dangling = Counter()
    where = defaultdict(list)

    for rel, n in notes.items():
        body = strip_code(n["body"])
        for lineno, line in enumerate(body.split("\n"), 1):
            for raw in re.findall(r"\[\[([^\]]+)\]\]", line):
                target = norm_target(raw)
                if not target:
                    continue
                total += 1
                if norm(target) in resolver or norm(Path(target).name) in resolver:
                    resolved += 1
                else:
                    dangling[target] += 1
                    where[target].append(f"{rel}:{lineno}")

    pct = (resolved / total * 100) if total else 100.0
    print(f"\n=== Wikilink health — {vault} ===")
    print(f"  notes            : {len(notes)}")
    print(f"  aliases indexed  : {sum(len(n['aliases']) for n in notes.values())}")
    print(f"  total links      : {total}")
    print(f"  resolved         : {resolved}")
    print(f"  dangling         : {total - resolved}")
    print(f"  health           : {pct:.0f}%" + ("  ✅" if pct > 95 else "  ← needs work"))

    if dangling:
        print(f"\n=== {len(dangling)} distinct dangling target(s) ===")
        for target, count in dangling.most_common():
            kind = " → NOT A NOTE (de-link)" if NOT_NOTES.search(target) else ""
            print(f"  {count}× [[{target}]]{kind}")
            if args.verbose:
                for loc in where[target][:4]:
                    print(f"        {loc}")

    if args.unlinked:
        incoming = Counter()
        for _rel, n in notes.items():
            for raw in re.findall(r"\[\[([^\]]+)\]\]", strip_code(n["body"])):
                t = raw.split("|")[0].split("#")[0].strip()
                if norm(t) in resolver:
                    incoming[resolver[norm(t)]] += 1
        orphans = []
        for rel, n in notes.items():
            # Knowledge notes only — a generated log with no links is normal.
            if n["standing"] not in ("current", "historical", ""):
                continue
            outgoing = len(re.findall(r"\[\[", strip_code(n["body"])))
            if outgoing == 0 and incoming[rel] == 0:
                orphans.append(rel)
        print(f"\n=== knowledge notes with no links in or out: {len(orphans)} ===")
        for rel in orphans:
            print(f"  · {rel}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
