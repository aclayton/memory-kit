#!/usr/bin/env python3
"""
Capture Ingest Server — HTTP endpoint for phone dictation and meeting audio.

Endpoints:
    POST /note    — file text into the vault Inbox/ (processed later)
    POST /audio   — receive audio, spawn transcription
    POST /ask     — run an agent one-shot and return the reply (spoken channel)
    GET  /health  — liveness check

Design notes:
    /note RECORDS for later (the periodic processor picks it up).
    /ask ANSWERS now — the agent reply rides back in the HTTP response so a
    phone shortcut can speak it directly.

Security:
    Token read from $CAPTURE_TOKEN or ~/.config/memory-kit/capture-token.
    Binds 127.0.0.1 by default.  Requires an explicit --bind or $CAPTURE_BIND
    to listen on a wider interface.  The server refuses to start on a
    non-loopback interface without a token.

Usage:
    python3 server.py
    python3 server.py --port 8585 --bind 0.0.0.0
    CAPTURE_TOKEN=secret python3 server.py --bind 0.0.0.0
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

from resolve import resolve_vault, resolve_token

# ── constants ───────────────────────────────────────────────────────────────

DEFAULT_PORT = 8585
ASK_TIMEOUT = 180          # seconds — the phone shortcut holds the connection
ASK_MAX_CHARS = 4000       # refuse absurdly long dictations
ASK_REPLY_MAX_CHARS = 320  # roughly three spoken sentences

# ── helpers ─────────────────────────────────────────────────────────────────

def _speakable(reply: str) -> tuple[str, bool]:
    """Trim an agent reply to something a person can actually hear."""
    reply = re.sub(r"[*_`#]+", "", reply)
    reply = re.sub(r"(?m)^\s*[-•]\s*", "", reply)
    reply = " ".join(reply.split())
    if len(reply) <= ASK_REPLY_MAX_CHARS:
        return reply, False
    window = reply[:ASK_REPLY_MAX_CHARS]
    cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if cut >= 40:
        return window[:cut + 1], True
    space = window.rfind(" ")
    head = window[:space] if space > 0 else window
    return head.rstrip(" ,;:") + " …", True


def _chunks(text: str, limit: int = 200) -> list[str]:
    """Split a reply into sentence-sized chunks for sequential speech."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p.strip()]
    out: list[str] = []
    for part in parts:
        if out and len(out[-1]) + len(part) + 1 <= 60:
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    if len(out) > 1 and len(out[-1]) < 25 and len(out[-2]) + len(out[-1]) + 1 <= limit:
        out[-2] = f"{out[-2]} {out[-1]}"
        out.pop()
    return out or [text]


def _resolve_agent_bin() -> str:
    """Find an agent binary to power /ask.

    Checks $CAPTURE_AGENT_BIN, then PATH, then common install locations.
    Returns the first executable match, or raises FileNotFoundError.
    """
    candidates = [
        os.environ.get("CAPTURE_AGENT_BIN"),
        "hermes",                       # plain name — resolved via PATH
    ]
    for cand in candidates:
        if not cand:
            continue
        resolved = shutil.which(cand)
        if resolved and os.access(resolved, os.X_OK):
            return resolved
    raise FileNotFoundError(
        "agent binary not found — set CAPTURE_AGENT_BIN or install an agent on PATH.\n"
        "If no agent is available, /ask will return 500 for every request; "
        "/note and /audio still work."
    )


def _ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


# ── request handler ─────────────────────────────────────────────────────────

class IngestHandler(BaseHTTPRequestHandler):
    """HTTP request handler with bearer-token auth on every endpoint."""

    # Set by main() before the server starts.
    token: str = ""
    inbox: Path = None         # type: ignore[assignment]
    audio_inbox: Path = None   # type: ignore[assignment]
    agent_bin: str = ""

    # Quiet default logging — we print our own.
    def log_message(self, format, *args):  # noqa: A002
        pass

    # ── auth ────────────────────────────────────────────────────────────

    def _authorized(self) -> bool:
        """Constant-time bearer-token check."""
        if not self.token:
            return True
        header = self.headers.get("Authorization", "")
        presented = header[7:].strip() if header[:7].lower() == "bearer " else ""
        ok = hmac.compare_digest(presented, self.token)
        if not ok:
            if not header:
                why = "no Authorization header"
            elif not presented:
                why = "no 'Bearer ' prefix"
            else:
                why = f"wrong token ({len(presented)} chars, expected {len(self.token)})"
            print(
                f"[{datetime.now(timezone.utc).isoformat(timespec='seconds')}] "
                f"401 REJECTED ({why}) {self.command} {self.path} "
                f"from {self.client_address[0]}",
                flush=True,
            )
        return ok

    # ── response helpers ────────────────────────────────────────────────

    def _send_json(self, code: int, data: dict) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    # ── routing ─────────────────────────────────────────────────────────

    def do_GET(self):
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"})
            return
        if self.path == "/health":
            self._send_json(200, {"status": "ok"})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"})
            return
        if self.path == "/note":
            self._handle_note()
        elif self.path == "/audio":
            self._handle_audio()
        elif self.path == "/ask":
            self._handle_ask()
        else:
            self._send_json(404, {"error": "unknown endpoint"})

    # ── /note ───────────────────────────────────────────────────────────

    def _handle_note(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)

        try:
            data = json.loads(body)
            text = data.get("text", "")
            timestamp = data.get("timestamp",
                                 datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        except (json.JSONDecodeError, AttributeError):
            text = body.decode("utf-8", errors="replace")
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not text.strip():
            self._send_json(400, {"error": "empty text"})
            return

        now = datetime.now()
        filename = f"voice-{now.strftime('%Y-%m-%d-%H%M%S')}.txt"
        filepath = self.inbox / filename

        filepath.write_text(f"{timestamp}\n\n{text}\n", encoding="utf-8")
        print(f"[{now.isoformat()}] Note received: {filename} ({len(text)} chars)")
        self._send_json(200, {"status": "ok", "file": filename})

    # ── /audio ──────────────────────────────────────────────────────────

    def _handle_audio(self):
        content_type = self.headers.get("Content-Type", "")
        content_length = int(self.headers.get("Content-Length", 0))

        if content_length == 0:
            self._send_json(400, {"error": "empty body"})
            return

        body = self.rfile.read(content_length)
        ext = ".m4a"  # default for iOS Voice Memos

        # Resolve extension from the content-type header.
        if "wav" in content_type:
            ext = ".wav"
        elif "mp3" in content_type:
            ext = ".mp3"
        elif "mp4" in content_type or "m4a" in content_type:
            ext = ".m4a"

        # Multipart: extract the file part.
        if "multipart" in content_type:
            boundary = content_type.split("boundary=")[1].strip('"')
            parts = body.split(f"--{boundary}".encode())
            file_data = None

            for part in parts:
                if b"filename=" not in part or len(part) <= 100:
                    continue
                data_start = part.find(b"\r\n\r\n")
                if data_start < 0:
                    continue
                file_data = part[data_start + 4:]
                if file_data.endswith(b"\r\n"):
                    file_data = file_data[:-2]

                # Grab extension from the part's filename.
                fname_idx = part.find(b"filename=")
                if fname_idx >= 0:
                    fn = (
                        part[fname_idx:]
                        .split(b'"')[1]
                        .decode("utf-8", errors="replace")
                    )
                    if "." in fn:
                        ext = "." + fn.rsplit(".", 1)[1].lower()
                break

            if file_data:
                body = file_data

        now = datetime.now()
        filename = f"meeting-{now.strftime('%Y-%m-%d-%H%M%S')}{ext}"
        filepath = self.audio_inbox / filename
        filepath.write_bytes(body)

        print(f"[{now.isoformat()}] Audio received: {filename} ({len(body):,} bytes)")

        # Fire off transcription in the background.
        transcript_path = self.audio_inbox / filename.replace(ext, ".txt")
        transcribe_script = Path(__file__).resolve().parent / "transcribe.py"
        try:
            subprocess.Popen(
                [sys.executable, str(transcribe_script),
                 str(filepath), str(transcript_path)],
            )
            print(f"  Transcription started → {transcript_path}")
        except Exception as exc:
            print(f"  Transcription failed to start: {exc}")

        self._send_json(200, {"status": "received", "file": filename,
                              "transcription": "pending"})

    # ── /ask ────────────────────────────────────────────────────────────

    def _handle_ask(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)
        try:
            data = json.loads(body)
            text = (data.get("text") or "").strip()
        except (json.JSONDecodeError, AttributeError):
            text = body.decode("utf-8", errors="replace").strip()

        if not text:
            self._send_json(400, {"error": "empty text"})
            return
        if len(text) > ASK_MAX_CHARS:
            self._send_json(
                400,
                {"error": f"text too long ({len(text)} > {ASK_MAX_CHARS} chars)"},
            )
            return

        now = datetime.now()
        print(f"[{now.isoformat()}] ASK: {text[:120]!r}")

        # Run the agent one-shot.  The answer comes back synchronously so the
        # phone shortcut can speak it without polling.
        try:
            proc = subprocess.run(
                [self.agent_bin, "-z", text],
                capture_output=True,
                text=True,
                timeout=ASK_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            print(f"  TIMEOUT after {ASK_TIMEOUT}s")
            self._send_json(
                504, {"error": f"agent timed out after {ASK_TIMEOUT}s"}
            )
            return
        except FileNotFoundError:
            self._send_json(
                500,
                {"error": "agent binary not available on this host. "
                          "Set CAPTURE_AGENT_BIN to enable /ask."},
            )
            return

        reply = (proc.stdout or "").strip()
        if proc.returncode != 0 or not reply:
            err = (proc.stderr or "").strip()[:400]
            print(f"  FAILED rc={proc.returncode} err={err!r}")
            self._send_json(
                500,
                {"error": "agent run failed", "detail": err,
                 "reply": reply or ""},
            )
            return

        spoken_reply, trimmed = _speakable(reply)
        chunks = _chunks(spoken_reply)
        print(
            f"  reply: {len(spoken_reply)} chars in {len(chunks)} chunk(s)"
            + (f" (trimmed from {len(reply)})" if trimmed else "")
        )
        self._send_json(
            200,
            {"status": "ok", "reply": spoken_reply, "chunks": chunks},
        )


# ── main ────────────────────────────────────────────────────────────────────

def _bind_address(cli_bind: str | None) -> str:
    if cli_bind:
        return cli_bind
    return os.environ.get("CAPTURE_BIND") or "127.0.0.1"


def _is_loopback(addr: str) -> bool:
    return addr in ("127.0.0.1", "::1", "localhost")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Capture Ingest Server — HTTP endpoint for phone dictation."
    )
    ap.add_argument("--vault", help="vault path (see resolve.py for fallback order)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT,
                    help=f"listen port (default: {DEFAULT_PORT})")
    ap.add_argument("--bind", help="bind address (default: 127.0.0.1; "
                                   "set 0.0.0.0 for LAN/tailnet access)")
    ap.add_argument("--token-file", help="token file path (default: "
                                         "~/.config/memory-kit/capture-token)")
    args = ap.parse_args()

    bind = _bind_address(args.bind)
    port = args.port
    vault = resolve_vault(args.vault)
    token = resolve_token(args.token_file)

    if not vault.is_dir():
        print(f"vault not found: {vault}", file=sys.stderr)
        print("pass --vault PATH, or set $VAULT, or create "
              "~/.config/memory-kit/vault.env", file=sys.stderr)
        return 1

    # Fail closed: never serve on a reachable interface without a token.
    if not token and not _is_loopback(bind):
        print("=== Capture Ingest Server — REFUSING TO START ===", file=sys.stderr)
        print(f"  Bind address {bind} is reachable off-box but no token is set.",
              file=sys.stderr)
        print("  Set one:  echo \"$(openssl rand -hex 32)\" > "
              "~/.config/memory-kit/capture-token", file=sys.stderr)
        print("  Or, for local-only use:  --bind 127.0.0.1", file=sys.stderr)
        raise SystemExit(1)

    # Resolve the agent binary for /ask (may fail; we warn but don't refuse).
    try:
        agent_bin = _resolve_agent_bin()
    except FileNotFoundError as exc:
        agent_bin = ""
        print(f"WARNING: {exc}", file=sys.stderr)
        print("  /ask will return 500.  /note and /audio still work.",
              file=sys.stderr)

    inbox = _ensure_dir(vault / "Inbox")
    audio_inbox = _ensure_dir(inbox / "audio")

    IngestHandler.token = token
    IngestHandler.inbox = inbox
    IngestHandler.audio_inbox = audio_inbox
    IngestHandler.agent_bin = agent_bin

    server = HTTPServer((bind, port), IngestHandler)
    print(f"=== Capture Ingest Server ===")
    print(f"Listening on {bind}:{port}")
    print(f"Auth: {'token required' if token else 'NONE (loopback only)'}")
    if bind == "0.0.0.0":
        print("  Bound to every interface — reachable on LAN, tailnet or tunnel.")
    elif not _is_loopback(bind):
        print(f"  Bound to {bind} specifically.")
    else:
        print("  Loopback only — a phone will NOT reach this. "
              "Use --bind 0.0.0.0 for LAN/tailnet access.")
    print(f"Vault: {vault}")
    print(f"Inbox: {inbox}")
    print(f"Audio inbox: {audio_inbox}")
    print(f"Endpoints:")
    print(f"  POST /note   — text notes (JSON: {{text, timestamp}})")
    print(f"  POST /audio  — audio files (multipart or raw)")
    print(f"  POST /ask    — one-shot agent query (JSON: {{text}})")
    print(f"  GET  /health — liveness check")
    print(f"Ready.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.shutdown()

    return 0


if __name__ == "__main__":
    sys.exit(main())
