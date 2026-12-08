---
name: memory-vault
description: "Use when working with a work memory vault (notes, meetings, projects)."
version: 1.0.0
author: Memory Kit
license: MIT
platforms: [linux, macos, windows]
tags: [vault, memory, notes, obsidian, work]
metadata:
  hermes:
    tags: [vault, memory, notes, obsidian, work]
    category: note-taking
---

# Work vault memory

A markdown vault used as a second-tier memory store for work: meetings, projects,
decisions, people, daily logs. The vault is the source of truth; this skill is how
to read and write it correctly.

## When to Use

- The user asks about anything work-shaped: a project, a meeting, a decision, a colleague.
- Something needs to be recorded for later retrieval (a meeting outcome, a decision, a commitment).
- The user asks what they decided, promised, or were asked to do.
- The daily/weekly index needs rebuilding.

## Locate the vault first

Do not assume a path. Resolve it, in order:

1. `$VAULT` if set
2. `~/.config/memory-kit/vault.env` — written by `install.sh`, contains `VAULT="..."`
   (a version from before the kit was renamed wrote it to
   `~/.config/work-memory-kit/vault.env`; `vault-scan` still reads that too)
3. Ask. A wrong vault path is worse than a question.

## The layering rule

**`Memory/` is authoritative and is often more current than anything you remember.**
Read it before answering anything about the user's role, team, or context:

- `Memory/about-me.md` — who they are, what they actually do, standing preferences
- `Memory/work-context.md` — company, systems, people, cadence, terminology, boundaries
- `Memory/canonical-facts.md` — **the authority file**: the value of every named fact,
  each with a source and a date

Everything else in the vault is detail. If `Memory/` and your own memory disagree,
**the vault wins** — and say so, because the user needs to know which one they're
being told.

### When notes disagree with each other

`Memory/canonical-facts.md` outranks every other note, including the rest of
`Memory/`. When you find a note contradicting it, **fix the note** — or, if the note
is actually right, fix the canonical file. Never leave both standing: a contradiction
left in place means the next reader picks one at random and is wrong half the time.

Add new facts to the canonical file **first**, with a source and a date, and link to
it from elsewhere rather than restating it. Facts that turn out to be false are
**retired, not deleted** — move them to its `## Retracted` section and add their
distinctive term to the `retracted_terms:` frontmatter, which the scanner greps for.
A deleted fact gets re-learned; a retracted one is warned against.


## Reading

1. `memory-index.md` at the vault root is the entry point. It is generated — read
   it, never edit it.
2. Each entry carries **what the note asserts** (its `summary:`, or the first
   substantive prose line), plus recent notes, tag counts, open action items and a
   per-folder listing. You can judge relevance without opening the note.
3. **Read `## ⚠ Needs attention` first.** It lists notes asserting a *retracted* term,
   superseded notes that live notes still link to, and notes whose meaning line could
   not be derived. A parse failure there is not an empty note.
4. Machine-written logs are counted per folder rather than listed — they are not
   knowledge. Do not treat their absence from the listing as their absence from the
   vault.
5. Go to the specific note from there rather than listing directories.

Search across notes with a plain content search, not by guessing filenames.

## Writing

- **Match the frontmatter.** Every note starts with `date`, `type`, `tags`. Read a
  neighbouring note first and follow its shape; a note that doesn't match its
  folder's convention will not index correctly.
- **Action items are `- [ ]` at line start.** That is what the index collects. A
  task written any other way is a task nobody will find.
- **One note per thing.** Update a project note; do not create `project-v2.md`.
  Move finished work to `Archive/` rather than deleting it.
- **Date everything.** Undated notes are undateable later.
- **Link by file path**, not by title. A title is not a filename, so a
  title-targeted wikilink never resolves. When a link would resolve only through a
  note's *title*, add an `aliases:` entry to the target — **never rename the file**,
  because cron jobs and sync scripts write notes by name and a rename breaks the
  writer silently.
- **Write a `summary:`.** It becomes the note's line in the index, and it is the only
  part most readers will ever see. Without one the scanner derives a line from your
  first substantive prose, which is usually worse than what you would have written.
- **Set `standing:` deliberately; never touch `status:`.** `standing:`
  (`current`/`generated`/`superseded`/`historical`) is read by the tooling.
  `status:` is free-text human prose about where the document is and is load-bearing
  — overloading it destroys information. Two axes, two fields.
- **Before calling a note a duplicate or superseded, gather the evidence and state
  it.** Say what you compared and how similar they are; the same date and a similar
  filename are not evidence. A review that claims duplication without comparing has
  no way to be wrong, which makes it worthless.
- **Never delete without archiving first — the vault is usually not git-tracked, so
  a deletion is permanent.** `vault-archive FILE` copies it outside the vault and
  records the reason in a manifest. A dated daily log that mentions a file you are
  deleting is a historical record; leave it alone.

### Where things go

| Kind of thing | Folder |
|---|---|
| Raw capture, unfiled | `Inbox/` |
| Today's log | `Daily/YYYY-MM-DD.md` |
| A meeting | `Meetings/YYYY-MM-DD-topic.md` |
| A project, living | `Projects/` |
| A colleague, 1:1 notes | `People/` |
| Durable answers, decisions, terminology | `Reference/` |
| Identity, context | `Memory/` |
| Finished | `Archive/` |

## Rebuilding the index

```
vault-scan                       # uses $VAULT or the config file
vault-scan --vault /path/to/vault
vault-scan --dry-run             # print, write nothing
```

Run it after a batch of writes, not after every single note.

The other three tools are for the moments when the vault stops agreeing with itself:

```bash
audit-wikilinks [--verbose] [--unlinked]   # link health; run after any bulk edit
vault-status-migrate --dry-run             # then without --dry-run: add standing:
vault-archive PATH/TO/NOTE.md              # copy outside the vault before deleting
```

**The scheduled scan is the normal way this stays current — two passes, and the order
is the point.** A morning pass before anything generates content, so whatever reads the
index first gets a fresh one; an optional evening pass after the day's writers, so notes
written today are indexed tonight rather than tomorrow.

The vault may also have a scheduled scan (`install.sh --with-cron` writes one crontab
line marked `# memory-kit`, daily at 07:15 unless `--cron-at` said otherwise). If
the index looks stale, check whether that job is running before rebuilding by hand:

```
crontab -l
tail ~/.local/state/memory-kit/vault-scan.log
```

Do not add a scheduled scan by hand — re-running the installer replaces its own
entries rather than stacking them (both `# memory-kit` lines, morning and evening),
but a hand-written crontab line from somewhere else will not.

## Boundaries — check these before writing

`Memory/work-context.md` carries a **Boundaries** section stating what must not
enter this vault (client data, credentials, anything under an agreement). Read it
before writing anything sensitive, and **if the section is blank, treat it as
unanswered** — ask rather than assume.

Never write credentials into the vault. If the user pastes one, say so plainly.

## Report what changed

When you file something, say where it went and why. A note the user cannot find
again is a note that was never written.
