#!/usr/bin/env python3
"""
Periodic voice-note processor.

Scans the vault Inbox/ for new .txt transcriptions, structures each via an
LLM (optional — degrades gracefully when no API key is available), files the
note into the right vault folder, and moves the raw file to Inbox/processed/.

Designed to run from cron or a systemd timer every N minutes.

Usage:
    python3 processor.py
    python3 processor.py --vault /path/to/vault
    python3 processor.py --dry-run          # print actions, write nothing
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


# ── helpers ─────────────────────────────────────────────────────────────────

def _ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def _safe_filename(title: str, max_len: int = 50) -> str:
    """Turn a note title into a safe filesystem name."""
    safe = re.sub(r"[^a-zA-Z0-9\s-]", "", title).strip()[:max_len]
    safe = safe.replace(" ", "-").lower()
    return safe or "note"


def _discover_folders(vault: Path) -> dict[str, Path]:
    """Map lowercase folder names to their Path, excluding tool directories."""
    skip = {".obsidian", ".git", ".trash", ".stfolder", "processed",
            "Templates", "Inbox"}
    folders: dict[str, Path] = {}
    try:
        for child in sorted(vault.iterdir()):
            if child.is_dir() and child.name not in skip and not child.name.startswith("."):
                folders[child.name.lower()] = child
    except OSError:
        pass
    return folders


def _default_prompt() -> str:
    return (
        "You are a note structuring assistant. Take the raw voice transcription "
        "below and structure it into a clean markdown note.\n\n"
        "Rules:\n"
        "- Generate a clear, descriptive title (not just \"Voice Note\")\n"
        "- Add YAML frontmatter with: date, type: voice-note, tags, "
        "status: processed, source: dictation\n"
        "- Tags should reflect the content (e.g., meeting, finance, research, personal)\n"
        "- Extract action items as checkboxes\n"
        "- Add a Summary section\n"
        "- Add Key Points as bullet points\n"
        "- Keep it concise and useful\n"
        "- Output ONLY the markdown note, no commentary"
    )

# ── LLM call ────────────────────────────────────────────────────────────────

def _load_llm_config() -> dict | None:
    """Read LLM configuration from environment.

    Returns None when no config is available (degraded mode).
    Looks for:
        LLM_API_KEY          — required
        LLM_API_BASE_URL     — defaults to https://api.openai.com/v1
        LLM_MODEL            — defaults to gpt-4o-mini
    """
    key = os.environ.get("LLM_API_KEY")
    if not key:
        return None
    return {
        "key": key,
        "base_url": os.environ.get("LLM_API_BASE_URL", "https://api.openai.com/v1"),
        "model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
    }


def call_llm(prompt: str, text: str, config: dict) -> str | None:
    """Structure raw text via an LLM.  Returns the markdown note, or None."""
    full_prompt = (
        f"{prompt}\n\n--- RAW TRANSCRIPTION ---\n{text}\n--- END ---\n\n"
        "Now structure this into a proper markdown note. "
        "Output ONLY the markdown, nothing else."
    )

    payload = json.dumps({
        "model": config["model"],
        "messages": [{"role": "user", "content": full_prompt}],
        "temperature": 0.3,
        "max_tokens": 2000,
    })

    # Write payload to a temp file to avoid shell-escaping the JSON body.
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        f.write(payload)
        payload_file = f.name

    try:
        result = subprocess.run(
            [
                "curl", "-s", "-X", "POST",
                f"{config['base_url'].rstrip('/')}/chat/completions",
                "-H", f"Authorization: Bearer {config['key']}",
                "-H", "Content-Type: application/json",
                "-d", f"@{payload_file}",
            ],
            capture_output=True, text=True, timeout=120,
        )
        data = json.loads(result.stdout)
        if "choices" in data:
            return data["choices"][0]["message"]["content"]
        print(f"  LLM error: {data}", file=sys.stderr)
        return None
    except Exception as exc:
        print(f"  LLM call failed: {exc}", file=sys.stderr)
        return None
    finally:
        try:
            os.unlink(payload_file)
        except OSError:
            pass

# ── minimal structure (degraded mode) ───────────────────────────────────────

def _minimal_structure(raw_text: str) -> str:
    """Wrap raw dictation in very light markdown when no LLM is available."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    first_line = raw_text.split("\n", 1)[0].strip()[:80]
    title = first_line or "Voice Note"
    return (
        f"---\n"
        f"date: {now[:10]}\n"
        f"type: voice-note\n"
        f"tags: [raw, degraded]\n"
        f"status: raw\n"
        f"source: dictation\n"
        f"---\n\n"
        f"# {title}\n\n"
        f"_Structured without LLM — processor ran in degraded mode._\n\n"
        f"## Raw Transcription\n\n"
        f"{raw_text}\n"
    )

# ── category extraction ─────────────────────────────────────────────────────

def _extract_category(structured: str) -> str:
    """Guess the best vault folder from tags/frontmatter."""
    fm_match = re.search(r"tags:\s*\[([^\]]*)\]", structured)
    if fm_match:
        tags = fm_match.group(1).lower()
        # Common mappings; the caller then matches against actual folders.
        for word in ["work", "meeting", "personal", "finance",
                      "magick", "research", "daily", "journal"]:
            if word in tags:
                return word
    cat_match = re.search(r"category:\s*(\w+)", structured)
    if cat_match:
        return cat_match.group(1).lower()
    return ""


def _extract_title(structured: str) -> str | None:
    m = re.search(r"^#\s+(.+)$", structured, re.MULTILINE)
    return m.group(1).strip() if m else None


def _resolve_target_folder(
    category: str,
    folders: dict[str, Path],
    vault: Path,
) -> Path:
    """Pick the best folder for a note given its guessed category."""
    if category and category in folders:
        return folders[category]
    # Try common fallbacks
    for key in ("daily", "personal", "inbox"):
        if key in folders:
            return folders[key]
    # If nothing matches, file in the vault root.
    return vault

# ── processing ──────────────────────────────────────────────────────────────

def process_file(
    filepath: Path,
    vault: Path,
    inbox: Path,
    processed_dir: Path,
    llm_config: dict | None,
    prompt: str,
    dry_run: bool = False,
) -> bool:
    """Process a single .txt file from the inbox."""
    try:
        raw_text = filepath.read_text(encoding="utf-8").strip()
    except OSError:
        print(f"  Skipping unreadable: {filepath}", file=sys.stderr)
        return False

    if not raw_text:
        print(f"  Skipping empty: {filepath}", file=sys.stderr)
        return False

    print(f"  Processing: {filepath.name}")
    print(f"  Raw text:  {raw_text[:100]}...")

    # Try LLM, fall back to minimal structure.
    if llm_config:
        structured = call_llm(prompt, raw_text, llm_config)
        degraded = False
    else:
        structured = None
        degraded = True

    if not structured:
        print("  (degraded — no LLM available)", file=sys.stderr)
        structured = _minimal_structure(raw_text)
        degraded = True

    # Clean up any wrapping code fences the LLM might have added.
    structured = re.sub(r"^```(?:markdown)?\n?", "", structured, flags=re.MULTILINE)
    structured = re.sub(r"\n?```$", "", structured)

    folders = _discover_folders(vault)
    category = _extract_category(structured)
    target_folder = _resolve_target_folder(category, folders, vault)

    title = _extract_title(structured) or "voice-note"
    timestamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    filename = f"{timestamp}-{_safe_filename(title)}.md"
    target_path = target_folder / filename

    if dry_run:
        print(f"  [dry-run] Would write: {target_path}")
        print(f"  [dry-run] Would move:  {filepath} → {processed_dir / filepath.name}")
        return True

    target_path.write_text(structured, encoding="utf-8")
    print(f"  Written: {target_path}")

    raw_dest = processed_dir / filepath.name
    filepath.rename(raw_dest)
    print(f"  Moved raw to: {raw_dest}")

    if degraded:
        print("  ⚠  Filed in degraded mode — review before relying on it.",
              file=sys.stderr)

    return True


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Process voice-note transcriptions in the vault inbox."
    )
    ap.add_argument("--vault", help="vault path (see resolve.py for fallback order)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print actions, write nothing")
    args = ap.parse_args()

    # Local import so the file can be used as a module without a vault on disk.
    from resolve import resolve_vault

    vault = resolve_vault(args.vault)
    if not vault.is_dir():
        print(f"vault not found: {vault}", file=sys.stderr)
        print("pass --vault PATH, or set $VAULT, or create ~/.config/memory-kit/vault.env",
              file=sys.stderr)
        return 1

    inbox = _ensure_dir(vault / "Inbox")
    processed_dir = _ensure_dir(inbox / "processed")

    # Load the structuring prompt from a file if present, else use the default.
    prompt_path = vault / "Templates" / "voice-note-prompt.md"
    prompt = prompt_path.read_text() if prompt_path.exists() else _default_prompt()

    llm_config = _load_llm_config()
    if llm_config:
        print(f"LLM: {llm_config['model']} @ {llm_config['base_url']}")
    else:
        print("LLM: none — running in degraded mode (set LLM_API_KEY to enable)")

    print(f"Vault: {vault}")
    print(f"Inbox: {inbox}")

    txt_files = sorted(inbox.glob("*.txt"))
    if not txt_files:
        print("No new files to process.")
        return 0

    print(f"\nFound {len(txt_files)} file(s) to process\n")

    ok = 0
    for fp in txt_files:
        if process_file(fp, vault, inbox, processed_dir, llm_config, prompt,
                        dry_run=args.dry_run):
            ok += 1

    print(f"\nProcessed {ok}/{len(txt_files)} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
