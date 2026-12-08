"""
Vault and token path resolution for the capture layer.

Vault resolution (same order as bin/vault-scan.py):
    1. --vault PATH
    2. $VAULT
    3. ~/.config/memory-kit/vault.env
    4. ~/.config/work-memory-kit/vault.env (legacy)
    5. ./vault

Token resolution:
    1. $CAPTURE_TOKEN
    2. --token-file PATH
    3. ~/.config/memory-kit/capture-token
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_CONFIG_DIR = Path.home() / ".config" / "memory-kit"
_VAULT_ENV = _CONFIG_DIR / "vault.env"
_LEGACY_VAULT_ENV = Path.home() / ".config" / "work-memory-kit" / "vault.env"
_DEFAULT_TOKEN_FILE = _CONFIG_DIR / "capture-token"


def resolve_vault(cli: str | None = None) -> Path:
    """Resolve the vault directory path."""
    if cli:
        return Path(os.path.expanduser(cli))
    if os.environ.get("VAULT"):
        return Path(os.path.expanduser(os.environ["VAULT"]))
    for cfg in (_VAULT_ENV, _LEGACY_VAULT_ENV):
        if not cfg.exists():
            continue
        for line in cfg.read_text().splitlines():
            m = re.match(r'\s*VAULT\s*=\s*"?([^"]+)"?\s*$', line)
            if m:
                return Path(os.path.expanduser(m.group(1)))
    return Path.cwd() / "vault"


def resolve_token(token_file: str | None = None) -> str:
    """Load the bearer token.  Returns empty string when none is configured."""
    tok = os.environ.get("CAPTURE_TOKEN")
    if tok:
        return tok.strip()
    paths = [token_file] if token_file else [_DEFAULT_TOKEN_FILE]
    for p in paths:
        try:
            return Path(os.path.expanduser(p)).read_text().strip()
        except Exception:
            continue
    return ""
