#!/usr/bin/env python3
"""vault-scan — build memory-index.md for a markdown vault.

The previous version emitted a directory listing: a title and a path per note.
That told a reader a note existed, never what it asserted, so relevance could not
be judged without opening it — and generated logs crowded the knowledge sections
out of the "recent" list entirely.

This version:
  * carries a MEANING line per note (frontmatter `summary:`, else the first
    substantive prose line), so relevance is judgeable from the index alone
  * carries `standing:` (current | generated | superseded | historical) so a
    superseded note is visible AS superseded, not as an equal
  * separates generated logs from knowledge — logs are counted, not listed
  * raises a needs-attention section: retracted terms still present anywhere,
    superseded notes still linked from live notes, and notes whose summary could
    not be derived (a parse failure, which must never look like an empty note)
  * points at the canonical-facts file, which outranks everything here

Resolves the vault path in this order:
    1. --vault PATH
    2. $VAULT
    3. ~/.config/memory-kit/vault.env   (written by install.sh)
    4. ~/.config/work-memory-kit/vault.env  (legacy — upgrade-safe)
    5. ./vault

Deterministic: no model, no network. Safe to run from cron.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

SKIP_DIRS = {".obsidian", ".git", ".trash", ".stfolder", "processed", "node_modules", "Templates"}
SKIP_FILES = {"memory-index.md"}
INDEX_NAME = "memory-index.md"
CANONICAL_REL = "Memory/canonical-facts.md"

CONFIG = Path.home() / ".config" / "memory-kit" / "vault.env"
# the kit was renamed; keep reading where the old name put it so an upgrade
# does not lose a recorded vault path
LEGACY_CONFIG = Path.home() / ".config" / "work-memory-kit" / "vault.env"

DEFAULT_GENERATED_DIRS = {"Daily", "Inbox", "Logs", "Journal"}
RECENT_DAYS = 14
PER_NOTE_ACTIONS = 4
MAX_ACTIONS = 40
MIN_SUMMARY = 30          # shorter than this is a label, not a claim


# ── vault resolution ────────────────────────────────────────────────────────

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


# ── parsing helpers ──────────────────────────────────────────────────────────

def unquote(s: str) -> str:
    return s.strip().strip('"').strip("'")


def load_vault_config(vault: Path) -> dict:
    """Read `<vault>/.memory-kit.conf` — vault-local classification rules.

    Lives in the vault on purpose: the rules describe *that vault's* conventions,
    so they belong with it, travel with it, and are reviewable in its history.
    Without this, a vault that mixes knowledge and logs inside one folder has to
    repeat a long flag list in every cron line.

    Format: `key: value` or `key = value`, one per line, `#` starts a comment.
    Recognised keys (both repeatable): `generated-dir`, `generated-pattern`.
    """
    cfg = {"generated_dirs": [], "generated_patterns": []}
    path = vault / ".memory-kit.conf"
    if not path.is_file():
        return cfg
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or (":" not in line and "=" not in line):
            continue
        key, _, value = line.partition(":") if ":" in line else line.partition("=")
        key, value = key.strip().lower(), value.strip()
        if not value:
            continue
        if key in ("generated-dir", "generated_dir"):
            cfg["generated_dirs"].append(value)
        elif key in ("generated-pattern", "generated_pattern"):
            cfg["generated_patterns"].append(value)
    return cfg


def glob_match(rel: str, pattern: str) -> bool:
    """Shell-style glob against the vault-relative path.

    `*` matches within one path segment and does NOT cross `/`, so
    `Daily/*-session-checkpoint.md` cannot accidentally swallow a nested note.
    Patterns are matched against the path, never the title — a title is not a
    filename, the same reason links target paths.
    """
    rx = "^" + "".join(
        "[^/]*" if ch == "*" else "[^/]" if ch == "?" else re.escape(ch)
        for ch in pattern
    ) + "$"
    return re.match(rx, rel) is not None


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Return (frontmatter dict, body after frontmatter). Handles YAML-like lists."""
    m = re.match(r"^---\n(.*?)\n---", text, re.DOTALL)
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).split("\n"):
        s = line.strip()
        if not s or s.startswith("#") or ":" not in s:
            continue
        key, _, val = s.partition(":")
        fm[key.strip()] = val.strip()
    return fm, text[m.end():]


def as_list(raw: str) -> list:
    raw = (raw or "").strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    return [unquote(x) for x in raw.split(",") if x.strip()]


# ── meaning line ─────────────────────────────────────────────────────────────

def derive_summary(body: str, fm: dict) -> str:
    """What does this note assert?  Frontmatter ``summary:`` wins; else best line.

    Ordered deliberately: a real prose sentence first, then a short bold/table
    total (a bills note's most useful line is "Total this month: $399.89"), then
    a blockquote — which is often the tl;dr but is also often autogenerated
    boilerplate, so it ranks last.
    """
    if fm.get("summary"):
        return unquote(fm["summary"])[:200]

    def clean(s: str) -> str:
        s = re.sub(r"^[-*+>]\s*", "", s.strip())
        s = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", s)
        s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        s = re.sub(r"[*_`]+", "", s)
        return re.sub(r"\s+", " ", s).strip()

    prose, quotes = [], []
    in_code = False
    for line in body.split("\n"):
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s:
            continue
        if s[0] in "#!" or s.startswith(("- [", "* [")):
            continue
        c = clean(s)
        if not c:
            continue
        if s.startswith(">"):
            quotes.append(c)
        elif not s.startswith("|"):
            prose.append(c)

    for c in prose:
        if len(c) >= MIN_SUMMARY:
            return c[:200]
    for c in prose:
        if len(c) >= 15:
            return c[:200]
    for c in quotes:
        if len(c) >= 20:
            return c[:200]
    return ""


# ── standing ─────────────────────────────────────────────────────────────────

def effective_standing(rel: str, declared: str, generated_dirs: set,
                       generated_patterns: tuple = ()) -> str:
    """Explicit frontmatter wins; then a path pattern; then the folder; else current.

    Inference-on-read means cron-written notes (which never declare standing)
    are classified correctly without a separate migration step.

    Order matters: a PATTERN beats the folder, because a vault that mixes
    knowledge and logs inside one folder cannot express that split with folder
    granularity at all. Classifying `Magick/` as generated would hide the one
    real note in it; classifying it as knowledge would file 85 logs as
    knowledge. Only a per-path rule gets both right.
    """
    if declared:
        return declared
    for pat in generated_patterns:
        if glob_match(rel, pat):
            return "generated"
    folder = rel.split("/")[0] if "/" in rel else "root"
    if folder in generated_dirs:
        return "generated"
    return "current"


# ── link extraction ──────────────────────────────────────────────────────────

def links_in(body: str) -> set:
    """Wikilink targets, normalised to vault-relative paths without .md."""
    out = set()
    for raw in re.findall(r"\[\[([^\]]+)\]\]", body):
        target = raw.split("|")[0].split("#")[0].strip()
        if target:
            out.add(target)
    return out


# ── integrity checks ─────────────────────────────────────────────────────────

def check_retracted(notes: list, canonical: Path, vault: Path) -> list:
    """Knowledge notes still asserting a term the canonical file has retracted.

    Restricted to current/historical notes.  A generated log that *describes*
    the retraction is doing its job; flagging it is a false positive.
    """
    if not canonical.exists():
        return []
    fm, _ = parse_frontmatter(canonical.read_text())
    terms = as_list(fm.get("retracted_terms", ""))
    if not terms:
        return []
    hits = []
    for term in terms:
        for n in notes:
            if n["path"] == str(canonical.relative_to(vault)):
                continue
            if n["standing"] not in ("current", "historical"):
                continue
            if re.search(re.escape(term), n["body"], re.I):
                hits.append((term, n))
    return hits


def check_superseded_linked(notes: list) -> list:
    """Superseded notes still linked from current/historical notes."""
    out = []
    for n in notes:
        if n["standing"] != "superseded":
            continue
        stem = n["stem"]
        name = stem.split("/")[-1]
        citers = [o for o in notes
                  if o["path"] != n["path"]
                  and o["standing"] in ("current", "historical")
                  and (stem in o["links"] or name in o["links"])]
        if citers:
            out.append((n, citers))
    return out


# ── scan ─────────────────────────────────────────────────────────────────────

def scan(vault: Path, generated_dirs: set,
         generated_patterns: tuple = ()) -> tuple[list, float]:
    """Walk the vault, build note dicts.  Returns (notes, max_mtime)."""
    notes = []
    max_mtime = 0.0

    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs
                         if d not in SKIP_DIRS and not d.startswith("."))
        for fname in sorted(files):
            if fname in SKIP_FILES or not fname.endswith(".md"):
                continue
            fp = Path(root) / fname
            try:
                text = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            mtime = fp.stat().st_mtime
            if mtime > max_mtime:
                max_mtime = mtime

            rel = str(fp.relative_to(vault))
            fm, body = parse_frontmatter(text)

            title = fm.get("title", "")
            if not title:
                m = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
                title = m.group(1).strip() if m else fname[:-3].replace("-", " ").title()

            note_date = unquote(fm.get("date", "")) or \
                datetime.fromtimestamp(mtime).strftime("%Y-%m-%d")

            notes.append({
                "title": title,
                "path": rel,
                "stem": rel[:-3],
                "folder": rel.split("/")[0] if "/" in rel else "root",
                "date": note_date,
                "type": unquote(fm.get("type", "")),
                "tags": as_list(fm.get("tags", "")),
                "standing": effective_standing(rel, unquote(fm.get("standing", "")),
                                               generated_dirs, generated_patterns),
                "superseded_by": unquote(fm.get("superseded_by", "")),
                "summary": derive_summary(body, fm),
                "actions": re.findall(r"-\s*\[\s*\]\s+(.+)", body),
                "links": links_in(body),
                "body": body,
            })

    return notes, max_mtime


# ── index builder ────────────────────────────────────────────────────────────

def build_index(notes: list, vault: Path, generated_dirs: set,
                scan_mtime: float) -> str:
    """Build the memory-index.md text."""
    # Use the vault's newest mtime as the scan timestamp so that a run with
    # no changes produces an identical file (deterministic output).
    if scan_mtime > 0:
        now = datetime.fromtimestamp(scan_mtime)
    else:
        now = datetime.fromtimestamp(vault.stat().st_mtime)
    cutoff = (now - timedelta(days=RECENT_DAYS)).strftime("%Y-%m-%d")

    by_standing = Counter(n["standing"] for n in notes)
    knowledge = [n for n in notes if n["standing"] in ("current", "historical")]
    logs = [n for n in notes if n["standing"] == "generated"]
    knowledge.sort(key=lambda n: n["date"], reverse=True)

    canonical = vault / CANONICAL_REL

    L = [
        "---",
        f"date: {now.strftime('%Y-%m-%d')}",
        "type: system",
        "tags: [index, system, memory]",
        "standing: generated",
        "---",
        "",
        "# Memory Index",
        "",
        "> Auto-maintained by vault-scan — do not edit by hand.",
        f"> **{len(notes)} notes** — {by_standing.get('current', 0)} current · "
        f"{by_standing.get('generated', 0)} generated · "
        f"{by_standing.get('superseded', 0)} superseded · "
        f"{by_standing.get('historical', 0)} historical",
        "",
        "## Authority",
        "",
        "[[Memory/canonical-facts|Canonical facts]] holds the authoritative "
        "value for every",
        "named fact. **When a note disagrees with it, the canonical file wins** "
        "— and the",
        "disagreement is a bug to fix, not an opinion to weigh.",
        "",
    ]

    # ── needs attention ──────────────────────────────────────────────────
    attention = []

    for term, n in check_retracted(notes, canonical, vault):
        attention.append(
            f"- **Retracted term `{term}`** still appears in "
            f"[[{n['stem']}|{n['title']}]] — this fact was disproven; "
            f"fix or delete it."
        )

    for n, citers in check_superseded_linked(notes):
        who = ", ".join(f"[[{c['stem']}|{c['title']}]]" for c in citers[:3])
        attention.append(
            f"- **Superseded note still cited** — "
            f"[[{n['stem']}|{n['title']}]] is marked superseded but "
            f"referenced by {who}"
        )

    missing = [n for n in knowledge if not n["summary"]]
    if missing:
        names = ", ".join(
            f"[[{n['stem']}|{n['title']}]]" for n in missing[:5]
        )
        attention.append(
            f"- **No summary derivable** — {len(missing)} note(s) have no "
            f"frontmatter `summary:` and no prose line to fall back on: {names}"
        )

    L.append("## ⚠ Needs attention")
    L.append("")
    L.extend(attention or ["- Nothing."])
    L.append("")

    # ── recent knowledge ─────────────────────────────────────────────────
    recent = [n for n in knowledge if n["date"] >= cutoff]
    L.extend([f"## Changed in the last {RECENT_DAYS} days", ""])
    if recent:
        for n in recent[:25]:
            L.append(
                f"- [{n['date']}] [[{n['stem']}|{n['title']}]] — "
                f"{n['summary'] or '_no summary_'}"
            )
    else:
        L.append("_Nothing changed._")
    L.append("")

    # ── knowledge by folder ──────────────────────────────────────────────
    L.extend(["## Knowledge by folder", ""])
    folders = sorted({n["folder"] for n in knowledge})
    for folder in folders:
        kn = [n for n in knowledge if n["folder"] == folder]
        if not kn:
            continue
        label = "(vault root)" if folder == "root" else folder
        L.append(f"### {label} ({len(kn)})")
        L.append("")
        for n in sorted(kn, key=lambda x: x["date"], reverse=True):
            L.append(
                f"- [{n['date']}] [[{n['stem']}|{n['title']}]] — "
                f"{n['summary'] or '_no summary_'}"
            )
        L.append("")

    # ── generated logs ───────────────────────────────────────────────────
    if logs:
        total_logs = len(logs)
        L.extend([
            f"## Generated logs ({total_logs} — excluded from knowledge above)",
            "",
        ])
        groups = defaultdict(list)
        for n in logs:
            groups[str(Path(n["path"]).parent)].append(n)
        for folder, items in sorted(groups.items()):
            newest = max(i["date"] for i in items)
            L.append(
                f"- `{folder}/` — {len(items)} file(s), newest {newest}"
            )
        L.append("")

    # ── open action items ────────────────────────────────────────────────
    L.extend(["## Open action items", ""])
    actions = []
    for n in knowledge:
        for a in n["actions"][:PER_NOTE_ACTIONS]:
            actions.append((n, a))
    if actions:
        for n, a in actions[:MAX_ACTIONS]:
            clean = re.sub(r"#\w+", "", a).strip()
            L.append(f"- [ ] {clean} — [[{n['stem']}|{n['title']}]]")
        if len(actions) > MAX_ACTIONS:
            L.append(
                f"_…capped at {MAX_ACTIONS}; open each note for the rest_"
            )
    else:
        L.append("_None._")
    L.append("")

    L.extend([
        "---",
        f"_Last scan: {now.isoformat(timespec='seconds')}_",
    ])
    return "\n".join(L)


# ── main ─────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(
        description="Build memory-index.md for a markdown vault."
    )
    ap.add_argument(
        "--vault",
        help="vault path (overrides $VAULT and the config file)",
    )
    ap.add_argument(
        "--dry-run", action="store_true",
        help="print the index, write nothing",
    )
    ap.add_argument(
        "--generated-dir", action="append", dest="generated_dirs",
        default=None, metavar="NAME",
        help="folder treated as generated logs "
             "(repeatable; replaces the built-in default list)",
    )
    ap.add_argument(
        "--generated-pattern", action="append", dest="generated_patterns",
        default=None, metavar="GLOB",
        help="vault-relative PATH pattern treated as a generated log "
             "(repeatable; e.g. 'Daily/*-session-checkpoint.md'). Use this when "
             "one folder holds both logs and knowledge. `*` does not cross '/'",
    )
    args = ap.parse_args()

    vault = resolve_vault(args.vault)
    if not vault.is_dir():
        print(f"vault not found: {vault}", file=sys.stderr)
        print(
            "pass --vault PATH, or set $VAULT, or re-run install.sh",
            file=sys.stderr,
        )
        return 1

    # Vault-local rules, then flags on top.
    #   dirs     — an explicit list REPLACES the built-in defaults. A vault whose
    #              config file declares any generated rule gets NO hidden defaults
    #              at all: declaring your conventions should silence the generic
    #              ones, or you end up fighting rules you cannot see.
    #   patterns — additive, since a pattern is the only way to split one folder.
    cfg = load_vault_config(vault)
    cfg_declares_rules = bool(cfg["generated_dirs"] or cfg["generated_patterns"])
    if args.generated_dirs:
        generated_dirs = set(args.generated_dirs)
    elif cfg["generated_dirs"]:
        generated_dirs = set(cfg["generated_dirs"])
    elif cfg_declares_rules:
        generated_dirs = set()
    else:
        generated_dirs = set(DEFAULT_GENERATED_DIRS)
    generated_patterns = tuple(cfg["generated_patterns"] +
                               (args.generated_patterns or []))

    notes, max_mtime = scan(vault, generated_dirs, generated_patterns)
    index = build_index(notes, vault, generated_dirs, max_mtime)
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
