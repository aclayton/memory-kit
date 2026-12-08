# Capture Layer

The **capture half** of a memory system.  The phone is a capture device only
(the vault is not synced to it), so dictated text and meeting audio are posted
to a small local HTTP service that files them in the vault's Inbox/.  A
periodic processor picks them up, structures new notes via an LLM (optional),
and files them into the right folder.

## How it fits together

```
Phone                              Server                          Vault
─────                              ──────                          ─────
"Hey Siri, take a note"
  → Shortcut dictates text
  → POST /note  ──────────────→  server.py files raw .txt      → Inbox/
                                   in the vault Inbox/

Every N minutes (cron/timer):
                                 processor.py runs
                                   → structures via LLM           → Work/
                                   → files .md note              → Personal/
                                   → moves raw to processed/     → …

"Hey Siri, ask Hermes"
  → Shortcut dictates question
  → POST /ask  ──────────────→  server.py runs agent -z
                                   ← reply in same response
  ← spoken aloud
```

Two important design decisions:

1. **`/note` RECORDS for later** (queued for the periodic processor).
2. **`/ask` ANSWERS now** (a one-shot agent turn whose reply rides back in the
   HTTP response so a phone shortcut can speak it).

They are different jobs and must not be merged.

## Files

| File | Purpose |
|------|---------|
| `resolve.py` | Vault path and token resolution (shared by all scripts) |
| `server.py` | HTTP ingest endpoint (POST /note, /audio, /ask, GET /health) |
| `processor.py` | Periodic voice-note processor (runs from cron/timer) |
| `transcribe.py` | Audio-to-text via faster-whisper |

## Why not a chat-bot transport?  (Hard-won finding #1)

An earlier design tried to use a chat platform's bot API as the transport:
the phone shortcut would post a message as the bot, and another shortcut would
poll `getUpdates` for the agent's reply.  **This cannot work**, for two
independent reasons:

1. **A bot never receives its own outgoing message.**  When the bot calls
   `sendMessage`, Telegram makes the *bot* the author.  Updates are delivered
   for messages *sent to* the bot, so the agent never sees the question.
   There is nothing to reply to.

2. **`getUpdates` is single-consumer.**  If a gateway is already long-polling
   the update stream, every other caller gets zero updates.  Worse, a second
   caller can *steal* updates, so the shortcut could make the gateway miss
   real messages.  And anything it did return would be a message *received
   by* the bot — i.e. the user's own messages, never an assistant reply.

The lesson: **when wiring a phone to an agent, check who authors the message
and who consumes the update stream.**

## The working shape (Hard-won finding #2)

The workable design is a **synchronous HTTP round-trip**: the phone shortcut
POSTs dictated text to `/ask` and speaks whatever comes back in the response
body.  Nothing polls, nothing queues, nothing can race the gateway.

The response carries `reply` (the full answer, trimmed for speech) and
`chunks` (sentence-sized pieces so the shortcut can start speaking before the
whole answer arrives).

## Setup

### 1. Dependencies

```bash
pip install faster-whisper   # for audio transcription
```

faster-whisper is only needed if you plan to transcribe meeting recordings.
The server and processor work without it.

### 2. Vault path

The vault is resolved in this order (shared with the rest of memory-kit):

1. `--vault PATH` on the command line
2. `$VAULT` environment variable
3. `~/.config/memory-kit/vault.env` (written by the kit's installer)
4. `~/.config/work-memory-kit/vault.env` (legacy; still read on upgrade)
5. `./vault` (the current working directory)

### 3. Auth token

The server requires a bearer token when bound to a non-loopback interface.
This is access control — the firewall controls exposure.

Token resolution order:

1. `$CAPTURE_TOKEN` environment variable
2. `--token-file PATH` on the command line
3. `~/.config/memory-kit/capture-token`

Generate one:

```bash
echo "$(openssl rand -hex 32)" > ~/.config/memory-kit/capture-token
```

The server **refuses to start** on a non-loopback interface without a token.
On loopback only token-less mode is allowed so local tooling keeps working.

### 4. systemd user service (server)

`~/.config/systemd/user/capture-ingest.service`:

```ini
[Unit]
Description=Capture Ingest Server
After=network.target

[Service]
Type=simple
ExecStart=/usr/bin/python3 /path/to/memory-kit/extras/capture/server.py --bind 0.0.0.0
Restart=on-failure
RestartSec=5
Environment=HOME=%h
Environment=CAPTURE_TOKEN=your-secret-token-here
# Or read the token from a file (see resolve.py):
# ExecStartPre=/bin/sh -c 'test -f %h/.config/memory-kit/capture-token || exit 1'

[Install]
WantedBy=default.target
```

Enable and start:

```bash
systemctl --user daemon-reload
systemctl --user enable --now capture-ingest
systemctl --user status capture-ingest
```

### 5. Periodic processor (cron or systemd timer)

**cron** (every 10 minutes):

```cron
*/10 * * * * /usr/bin/python3 /path/to/memory-kit/extras/capture/processor.py
```

**systemd timer** — `~/.config/systemd/user/capture-processor.service`:

```ini
[Unit]
Description=Capture Voice-Note Processor

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /path/to/memory-kit/extras/capture/processor.py
Environment=LLM_API_KEY=your-api-key   # optional; omit for degraded mode
Environment=LLM_MODEL=gpt-4o-mini       # optional
Environment=LLM_API_BASE_URL=https://api.openai.com/v1  # optional
```

`~/.config/systemd/user/capture-processor.timer`:

```ini
[Unit]
Description=Run capture processor every 10 minutes

[Timer]
OnCalendar=*:0/10
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now capture-processor.timer
```

### 6. iPhone shortcuts

On iOS, create Shortcuts that POST to the server.  The server must be
reachable from the phone (Tailscale, LAN, or a tunnel).

**"Take a Note"** — dictate and file:

1. **Dictate Text** — English, Stop Listening: On Pause
2. **Get Contents of URL** — `http://<server>:8585/note`, POST, JSON body:
   `{"text": "<Dictated Text>", "timestamp": "<Current Date> <Current Time>"}`,
   header `Authorization: Bearer <token>`
3. **Show Notification** — "Note saved ✅"

**"Ask Hermes"** — dictate, get a spoken answer:

1. **Dictate Text** — English, Stop Listening: On Pause
2. **Get Contents of URL** — `http://<server>:8585/ask`, POST, JSON body:
   `{"text": "<Dictated Text>"}`, header `Authorization: Bearer <token>`
3. **Get Dictionary Value** — key `reply`
4. **Speak Text** — the Dictionary Value
5. (Optional) Loop over `chunks` for lower perceived latency

**"Upload Meeting"** — send a Voice Memo recording:

1. **Select File** — pick the recording from Voice Memos
2. **Get Contents of URL** — `http://<server>:8585/audio`, POST,
   header `Content-Type: audio/m4a`, body = the file

Add Siri triggers: on iOS 27+ Siri can run Shortcuts by name ("Hey Siri,
take a note").  On iOS 18–26, register phrases explicitly via the Shortcut's
share icon → Add to Siri.

## Degraded mode

The processor runs **without an LLM** when no API key is set.  In degraded
mode it wraps the raw transcription in light markdown frontmatter and files it
as-is — the note is never lost, but it will need manual cleanup.

Enable LLM structuring by setting these environment variables:

| Variable | Purpose | Default |
|----------|---------|---------|
| `LLM_API_KEY` | API key (required to enable LLM) | *(none)* |
| `LLM_API_BASE_URL` | API base URL | `https://api.openai.com/v1` |
| `LLM_MODEL` | Model name | `gpt-4o-mini` |

## Failure modes and what happens

| What fails | What happens |
|-----------|-------------|
| Server not running | Shortcut shows "Could not connect". Check `systemctl --user status capture-ingest`. |
| Wrong/no token | Server returns 401. The shortcut shows nothing useful — test with curl first. |
| Processor not running | Notes pile up in `Inbox/` unprocessed. They're safe; the next run picks them up. |
| No API key (processor) | Degraded mode: raw text filed with minimal structure. |
| LLM API unreachable (processor) | Degraded mode: raw text filed. The curl call times out after 120s per file. |
| faster-whisper not installed | Audio transcribe fails, placeholder .txt written so the processor still runs. |
| Agent binary not found (`/ask`) | Every `/ask` returns 500 with a clear message. `/note` and `/audio` still work. |
| `/ask` times out (180s) | Server returns 504. The shortcut hangs then fails — the 180s timeout is the ceiling. |

## Not installed by default

**Nothing in this directory is installed by the kit's `install.sh`.**  These
files are optional — copy what you need, wire them up yourself, and read the
token warning above before binding to a reachable interface.

## Testing

```bash
# 1. Create a throwaway vault and token
mkdir -p /tmp/test-vault/Inbox/audio
mkdir -p /tmp/test-vault/Inbox/processed
echo "test-token-1234" > /tmp/test-token

# 2. Start the server
CAPTURE_TOKEN="$(cat /tmp/test-token)" \
  python3 server.py --vault /tmp/test-vault --port 18585 &

# 3. POST a note
curl -s -X POST http://127.0.0.1:18585/note \
  -H "Authorization: Bearer test-token-1234" \
  -H "Content-Type: application/json" \
  -d '{"text": "Remember to buy milk", "timestamp": "2026-12-08 10:00:00"}'

# Check the file landed
ls /tmp/test-vault/Inbox/voice-*.txt

# 4. Auth check — should get 401
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:18585/health
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:18585/health \
  -H "Authorization: Bearer wrong-token"

# 5. Run the processor (no API key → degraded mode)
python3 processor.py --vault /tmp/test-vault

# 6. Stop the server
kill %1
```
