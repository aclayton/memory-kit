# Memory Kit

A portable, self-contained markdown memory vault for work. Copy this folder to any
machine, run one script, and you have a working notes system.

**No service, no account, no network.** The vault is plain markdown files. It works
with Obsidian, any editor, or nothing at all. The AI-assistant layer is optional.

## Install

```bash
./install.sh
```

That creates `~/vault` with the folder structure, templates, and seed notes, and
installs the tools that build and maintain the index.

```bash
./install.sh --vault ~/Documents/vault --owner "Your Name"
./install.sh --with-cron                     # refresh the index daily
./install.sh --with-cron --with-evening-scan  # ...and again at the end of the day
./install.sh --with-hermes-skill             # also install the optional Hermes skill
./install.sh --dry-run                       # show what it would do
```

**Idempotent.** Re-run it any time. It creates what's missing and **never
overwrites a note that already exists** — so it is safe to run on a vault you have
already been using.

Requires `bash` and `python3`. Works on Linux, macOS and WSL.

If you installed an earlier version of this kit, your vault is at `~/work-vault`.
Re-running the installer keeps using it rather than starting a second one — move the
folder and pass `--vault` if you would rather have it at `~/vault`.

## What you get

```
~/vault/
├── Inbox/            raw capture, unfiled
├── Daily/            one note per day
├── Meetings/         one note per meeting
├── Projects/         one living note per project
├── People/           1:1s and colleague notes
├── Reference/        durable answers, decisions, terminology
├── Memory/           the identity layer  <- read this first
│   ├── about-me.md          who you are
│   ├── work-context.md      company, systems, people, cadence, boundaries
│   └── canonical-facts.md   the authority file — see below
├── Templates/        starting points
├── Archive/          finished work
├── README.md         how to use the vault
└── memory-index.md   generated — never edit by hand
```

and four commands in `~/.local/bin`:

| Tool | What it does |
|---|---|
| `vault-scan` | rebuilds `memory-index.md` |
| `audit-wikilinks` | measures link health; finds links that resolve to nothing |
| `vault-status-migrate` | adds the `standing:` field to notes that lack it |
| `vault-archive` | copies a note outside the vault before you delete it |

## The idea in one paragraph

**`Memory/`** is the identity layer — short notes, read first, edited rarely.
**Everything else** is the actual work. **`memory-index.md`** is generated, and it is
the entry point: it tells you what is in the vault, what each note *claims*, and every
open action item in one place. The value is not in capturing things; it is in being
able to find them again, which is why the index is generated rather than hand-kept.

## The index says what notes claim, not just that they exist

An index of `title — path` tells you a note exists and leaves you to open it to find
out whether it matters. That is the cost the index was supposed to remove. So the
generated index carries, for each note, **one line saying what the note asserts** —
from the note's `summary:` field if it has one, otherwise derived from its first
substantive prose line.

It also separates **knowledge** from **logs**. Daily notes, session checkpoints and
other machine-written files are counted per folder rather than listed, because they
are regenerated constantly and would otherwise crowd real notes out of every
"recent" view. In the author's own vault that was two thirds of all notes.

And it raises a **needs-attention** section for the cases that should never pass
silently:

- a note asserting a **retracted** fact (see below)
- a `superseded` note that live notes still link to
- a note from which no meaning line could be derived, so a parse failure cannot
  masquerade as an empty note

If that section says `- Nothing.`, the vault agrees with itself.

## `Memory/canonical-facts.md` — the authority file

Every vault accumulates contradictions: two notes disagreeing about a date, a name, a
number, an account. Nothing compares them, so both get retrieved with equal
confidence and you pick the wrong one about half the time.

`Memory/canonical-facts.md` is the fix. It holds **the authoritative value for every
named fact, each with a source and a date**, and one rule:

> When another note disagrees with this file, **this file wins** — and the
> disagreement is a bug to fix, not an opinion to weigh.

Two habits make it work:

- **Add the fact here first**, with its source and date, and link to it from
  elsewhere instead of restating it.
- **Retire, never delete.** A fact that was wrong moves to the `## Retracted`
  section *and* its distinctive term goes into the file's `retracted_terms:`
  frontmatter. The scanner greps every knowledge note for those terms and raises
  them in needs-attention, so a deleted fact cannot quietly come back — and a
  retracted one is actively warned against.

That second mechanism is worth the trouble because a wrong fact is not a one-time
error: it gets re-learned from any note that still carries it, and each re-learning
looks like a fresh discovery.

## `standing:` is not `status:`

`standing:` is a controlled field the tooling reads:

| Value | Means |
|---|---|
| `current` | live and believed accurate — the default for anything you wrote |
| `generated` | produced by a script or scheduled job; a log, not knowledge |
| `superseded` | replaced; name the replacement in `superseded_by:` |
| `historical` | kept for the record, no longer operative |

Run `vault-status-migrate` once to add it to notes that lack it, and
`vault-status-migrate --dry-run` first to see the counts. Notes written later by a
script never declare it, so the scanner **infers** `generated` from the folder and
treats everything else as `current` — the index stays correct without changing
whatever writes those notes.

`status:` is left completely alone. It is free-text human prose about where a
document is (`"RECOMMENDATION — for group conscience, not adopted"`), it is
load-bearing, and overloading it with four keywords would destroy real information.
Two axes, two fields.

## Links

A wikilink resolves by **filename** or by the target note's frontmatter `aliases:` —
**never** by its title or heading. A vault whose files are `kebab-case.md` but whose
links are written in title style therefore has a graph that looks fine in the editor
and connects nothing.

```bash
audit-wikilinks              # health summary + dangling targets
audit-wikilinks --verbose    # ...and which note each dangling link lives in
audit-wikilinks --unlinked   # knowledge notes with no links in or out
```

Run it after any bulk edit. When a link doesn't resolve, **add an alias to the
target — do not rename the file**: cron jobs and sync scripts write notes *by name*,
so a rename silently breaks the writer.

## Deleting things

**The vault is not git-tracked. A deletion is permanent.**

```bash
vault-archive Reference/old-plan.md     # copy it out first
```

This copies the file to `~/.local/state/memory-kit/archive/<date>/` — deliberately
*outside* the vault, or the next scan re-indexes what you just cleared out — and
records it in a `MANIFEST.txt` with the original path, the reason (you fill that in),
and the restore command. It never deletes the source; that part is yours.

## Keeping the index fresh

A generated index is only as current as the last scan. `--with-cron` schedules it,
and `--with-evening-scan` adds a second pass at the end of the day:

```bash
./install.sh --with-cron                       # scan at 07:15
./install.sh --with-cron --cron-at 06:30       # or whenever suits you
./install.sh --with-cron --with-evening-scan   # and again at 23:15
```

Two passes, and the order is the point: the **morning** scan runs before anything that
generates content, so whatever reads the index first thing gets a fresh one; the
**evening** scan runs after the day's writers, so notes written today are indexed
tonight instead of waiting for tomorrow morning. Without the evening pass, anything
written after the morning scan is missing from the index for up to a day.

Each line is marked `# memory-kit` so re-running the installer replaces it rather than
stacking duplicates, and your other crontab entries are left alone. What lands in the
file:

```
15 7 * * * PATH=/usr/local/bin:/usr/bin:/bin "<home>/.local/bin/vault-scan" >> "<home>/.local/state/memory-kit/vault-scan.log" 2>&1 # memory-kit
```

It is a local job against local files. No network calls, nothing listening on a port.

**Check that it worked** — a scheduled job that fails quietly is the normal failure
mode, so look at both:

```bash
crontab -l                                          # the entry is there
tail ~/.local/state/memory-kit/vault-scan.log       # and it ran
```

**Stop it:**

```bash
crontab -l | grep -v memory-kit | crontab -
```

If `crontab` is missing or refuses the entry, the installer says so and prints the line
for you to hand to whatever scheduler you do have — it does not fail the install, and
the vault is still complete. Three things worth knowing:

- **macOS:** `cron` cannot read `~/Documents`, `~/Desktop` or `~/Downloads` unless it has
  Full Disk Access (System Settings → Privacy & Security → Full Disk Access). Either
  grant it, or keep the vault outside those folders — the default `~/vault` is fine.
- **WSL:** cron does not run until you start it (`sudo service cron start`), and it needs
  enabling to survive a restart.
- **Managed work machines** often disable user cron entirely. Then run `vault-scan`
  yourself; the index does not care who built it.

Prefer systemd? The installer only writes crontab, but a user timer is equivalent:
`~/.config/systemd/user/vault-scan.service` with `ExecStart=%h/.local/bin/vault-scan`
and a matching `.timer` with `OnCalendar=*-*-* 07:15:00`, then
`systemctl --user enable --now vault-scan.timer`. A user timer only fires while you are
logged in unless you enable lingering.

## Attaching an assistant

If you point an AI assistant at this vault, the useful instruction is one sentence:

> **`Memory/` is authoritative, and it is often more current than anything you remember.**

The assistant's own memory should hold a *pointer* to this vault, not a copy of what
is inside it. Copies drift, and the copy is the one that gets read. This is not
hypothetical — a path in one such pointer was already wrong before it was caught.

`--with-hermes-skill` installs a skill encoding the read/write conventions. The
`docs/` folder is the longer version, written for whoever maintains the system next:

| Page | Covers |
|---|---|
| [canonical-facts](docs/canonical-facts.md) | the authority file and retracted terms |
| [standing-vs-status](docs/standing-vs-status.md) | the two frontmatter axes |
| [memory-tiers](docs/memory-tiers.md) | what belongs in the assistant's memory vs the vault |
| [link-health](docs/link-health.md) | wikilink resolution, aliases, auditing |
| [deletion-safety](docs/deletion-safety.md) | archiving, and verifying before you delete |
| [scheduled-jobs](docs/scheduled-jobs.md) | scheduling the scans without noise |

## Capture from a phone (optional)

`extras/capture/` holds the pieces for turning dictated notes and meeting audio into
filed vault notes: a small HTTP endpoint (`POST /note`, `POST /audio`) plus a periodic
processor and a transcriber. Nothing installs it; read
[extras/capture/README.md](extras/capture/README.md) first. The endpoint requires a
token and binds to loopback by default — an ingest service that answers on your LAN
without auth lets anyone file notes into your vault.

## What this kit deliberately does not do

- **No sync.** Point Syncthing, iCloud, Dropbox, git or nothing at it. Your call, and
  your responsibility for what lands where.
- **No telemetry, no network calls.** Nothing here talks to anything.
- **No service.** `--with-cron` writes lines into the scheduler your machine already
  has; it installs no daemon and starts nothing that stays resident.
- **No personal data.** The templates carry placeholders. Nothing in this kit knows
  who you are until you fill in `Memory/about-me.md`.
- **No shared state.** This vault is independent of every other vault. Installing it
  twice gives you two unrelated vaults.

## Before you put work data in it

Read `Memory/work-context.md` → **Boundaries** and fill it in. A vault on a work
machine may hold client names, internal documents, or material under an agreement.
Whether that is acceptable on *this* machine, syncing to *those* devices, is a
question for your employer, not for this installer.

## Tests

CI installs into an isolated `HOME` and asserts the whole contract — structure,
idempotency, that a note you wrote is not clobbered, that the index carries meaning
lines and separates logs from knowledge, that a planted retracted term is raised and
then clears, that link auditing resolves aliases but not title-style guesses, that
`--dry-run` leaves the tree byte-identical, and that the scheduled command actually
runs when cron invokes it.

Run the same steps yourself before pushing:

```bash
python3 scripts/run-ci-locally.py
```

## Uninstall

Delete the vault folder, the four tools in `~/.local/bin` (`vault-scan`,
`audit-wikilinks`, `vault-status-migrate`, `vault-archive`),
`~/.local/state/memory-kit/` and `~/.config/memory-kit/`. If you installed a version
from before the rename, also check for a `~/.local/state/work-memory-kit/` and
`~/.config/work-memory-kit/` left behind by it — nothing reads them any more. If you
scheduled the scan, remove its crontab lines too:

```bash
crontab -l | grep -v memory-kit | crontab -
```

Nothing else is touched.
