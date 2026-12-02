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

Everything else in the vault is detail. If `Memory/` and your own memory disagree,
**the vault wins** — and say so, because the user needs to know which one they're
being told.

## Reading

1. `memory-index.md` at the vault root is the entry point. It is generated — read
   it, never edit it.
2. It carries recent notes, tag counts, open action items, and a per-folder listing.
3. Go to the specific note from there rather than listing directories.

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
  title-targeted wikilink never resolves.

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

The vault may also have a scheduled scan (`install.sh --with-cron` writes one crontab
line marked `# memory-kit`, daily at 07:15 unless `--cron-at` said otherwise). If
the index looks stale, check whether that job is running before rebuilding by hand:

```
crontab -l
tail ~/.local/state/memory-kit/vault-scan.log
```

Do not add a second scheduled scan — re-running the installer replaces the entry
rather than adding one, but a hand-written crontab line from somewhere else will not.

## Boundaries — check these before writing

`Memory/work-context.md` carries a **Boundaries** section stating what must not
enter this vault (client data, credentials, anything under an agreement). Read it
before writing anything sensitive, and **if the section is blank, treat it as
unanswered** — ask rather than assume.

Never write credentials into the vault. If the user pastes one, say so plainly.

## Report what changed

When you file something, say where it went and why. A note the user cannot find
again is a note that was never written.
