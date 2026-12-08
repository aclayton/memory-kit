# Deletion safety

A vault is usually not git-tracked. A deletion is permanent. Before removing
anything, confirm there is no undo.

## Check for git first

```bash
test -d ~/vault/.git && echo "git-tracked — undoable" || echo "no undo"
```

If the vault is not under version control, archiving is the only safety net.

## Ship before delete

Four steps, in order:

```bash
# 1. Archive a copy outside the vault
ARCHIVE=~/vault-archive/deleted-$(date +%Y-%m-%d)
mkdir -p "$ARCHIVE"
cp ~/vault/path/to/note.md "$ARCHIVE/$(echo path/to/note.md | tr '/' '_')"

# 2. Write the reason
cat >> "$ARCHIVE/MANIFEST.txt" <<EOF
$(date -Iseconds)  path/to/note.md
  reason: (why this was safe to remove)
  restore: cp "$ARCHIVE/path_to_note.md" ~/vault/path/to/note.md
EOF

# 3. Verify nothing unique is lost
grep -r "the distinctive fact" ~/vault --include='*.md'

# 4. Now delete
rm ~/vault/path/to/note.md
```

The `vault-archive` tool does steps 1 and 2 in one command:

```bash
vault-archive path/to/note.md "reason for archiving"
```

## The archive must live outside the vault

Place the archive outside the vault. If it lives inside, the next scan
re-indexes what you just cleared out, and the note reappears in the index
as if nothing happened. A common path is `~/vault-archive/`.

## Check what the deletion breaks

Removing a file leaves dangling references:

- **`memory-index.md`** — the scanner will remove the entry on its next run,
  but until then the index points at a missing file. The scanner also
  *duplicates* an entry if two notes share a title and one is deleted.

- **Any note citing the deleted file by name** — a wikilink to a nonexistent
  target breaks silently. Sweep for the old filename:

  ```bash
  grep -r "old-filename" ~/vault --include='*.md'
  ```

  Then run the link auditor to catch the rest:

  ```bash
  audit-wikilinks
  ```

## A dated daily log is a historical record

A daily checkpoint that mentions a deleted file should be left alone. It is
a record of what that day's review found, not a live action list. Editing it
to remove the reference destroys the historical record. The index section it
appears in — generated logs — is already excluded from the knowledge index,
so the reference does not pollute current knowledge.

## A superseded document is a live trap

When a newer version of a document exists, mark the old one as superseded
rather than deleting it immediately. A `superseded_by:` field in the old
note's frontmatter lets the scanner warn anyone who cites it. Once every
reference has been updated, archive the old note.

If a documented approach turns out to be impossible, replace the recipe with
an explicit correction — do not merely add the working one beside it. A future
reader will faithfully rebuild the broken thing, because the document is
exactly what it trusts.

## Verify a recommendation before acting on it

An automated vault review is good at spotting files worth a second look and
unreliable at diagnosing *why*. A file was recommended for deletion three
times, each time with a different reason — two of those reasons were simply
wrong (it was correctly named and not a duplicate; it was merely stale).

Before deleting on a review's recommendation:

- **"Duplicate"** — open both files. State what you compared and how similar
  they are. Same date and a similar filename are not evidence of duplication.
- **"Superseded"** — the newer note must actually cover the same ground.
  A note about the same topic from a different angle is not superseded.
- **"Stale"** — stale is not false. A stale note may still be the only record
  of a decision.

Delete on the valid ground, and say so when the stated ground does not hold.

## Related

- [link health](link-health.md) — the audit that catches dangling references after deletion
- [scheduled jobs](scheduled-jobs.md) — the review job that makes deletion recommendations
- [canonical facts](canonical-facts.md) — facts that are retracted instead of deleted
