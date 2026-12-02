# Work vault

This is a plain-markdown memory vault. It is yours: no service reads it, nothing
is uploaded, and it works with or without any AI assistant attached.

## How it works

Three layers, in order of how often you touch them:

1. **`Memory/`** — the identity layer. Two short notes that say who you are and
   what your work context is. Read first, edited rarely.
2. **Everything else** — the notes themselves: daily logs, meetings, projects,
   decisions, people.
3. **`memory-index.md`** — generated. Never edit it by hand; run `vault-scan`.

## The one rule

**Write it down where you'll find it again, not where it's quickest to put it.**
A note filed in the wrong folder is a note you'll write twice.

## Folders

| Folder | What goes here |
|---|---|
| `Inbox/` | Raw capture. Anything, unfiled. Empty it weekly. |
| `Daily/` | One note per day. `Daily/YYYY-MM-DD.md`. |
| `Meetings/` | One note per meeting. Name it `YYYY-MM-DD-topic.md`. |
| `Projects/` | One note per project, living — updated, not recreated. |
| `People/` | Notes for 1:1s and anything you need to remember about a colleague. |
| `Reference/` | Durable answers: how-tos, decisions, terminology. |
| `Memory/` | The identity layer. `about-me.md`, `work-context.md`. |
| `Templates/` | Starting points. Copy one, don't edit the template. |
| `Archive/` | Finished. Move things here instead of deleting them. |

## Conventions

- **Every note starts with frontmatter** — `date`, `type`, `tags`. The scanner
  reads those to build the index; a note without them still works, it just
  files itself by filename.
- **Action items are `- [ ]`** at the start of a line. That is what the index
  picks up as an open item.
- **Link with `[[wikilinks]]`**, and link by file path when you can — a link to
  a title that is not a filename will never resolve.
- **Date everything.** Undated notes are undateable later.

## The index

```
vault-scan
```

Rebuilds `memory-index.md`: recent notes, tag counts, open action items, and a
per-folder listing. Point it at a different vault with `VAULT=/path vault-scan`.

## Using this with an assistant

If you attach an AI assistant to this vault, the useful instruction is one
sentence: **`Memory/` is authoritative, and it is often more current than
anything the assistant remembers.** The assistant's own memory should hold a
pointer to this vault, not a copy of what is in it — copies drift, and the copy
is what gets read.

## Boundaries

Put nothing here that you would not want on whatever machine this folder syncs
to. Credentials do not go in this vault. Client data does not go in this vault
unless you have confirmed you may store it here. `Memory/work-context.md` has a
section for writing down exactly where those lines are — fill it in.
