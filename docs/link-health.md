# Link health

Wikilinks are how the vault connects. When they break, backlinks, graph view,
and unlinked mentions all go dark — and the failure is silent, because the
links still look right in the editor.

## How wikilinks resolve

A wikilink `[[target]]` resolves by:

1. **Filename match.** `[[about-me]]` finds `about-me.md`. The `.md` extension
   is implicit.
2. **Alias match.** `[[Display Title]]` finds a note whose frontmatter
   `aliases:` includes `"Display Title"`.
3. **Path match.** `[[Memory/about-me]]` finds `Memory/about-me.md`.

A wikilink never resolves by the note's title or heading. So a vault whose
files are `kebab-case.md` but whose links are written in title style
(`[[Session Checkpoint — Nov 5, 2026]]`) has a link graph that looks fine and
connects nothing. In one real vault this was 94% of all links.

## Fix by alias, not by rename

When a link does not resolve, the first instinct is to rename the target file
to match. Do not do that. Cron jobs and sync scripts write notes *by name*, so
a rename silently breaks the writer. Add an alias to the target instead:

```yaml
---
aliases: ['Session Checkpoint — Nov 5, 2026']
---
```

Insert it as the first key of existing frontmatter. If the note has none,
create a block. Use single quotes unless the alias contains one (then double
quotes and escape the inner `"`). Keep it a single-line inline list — the
multi-line form breaks later edits.

## The pipename form

Any script that emits a wikilink must target the file, using the pipename form:

```
[[path/to/note|Display Title]]
```

The path before the pipe is what resolves. The display title after the pipe
is what the reader sees. This form resolves *and* keeps the readable label.
A title-targeted link like `[[Session Checkpoint — Nov 5, 2026]]` fails
because the file is named `2026-11-05-session-checkpoint.md`.

## Three false-positive sources

A link audit is a checker, and a wrong checker sends you fixing non-problems.
Three sources of false positives:

- **Code spans and fenced blocks.** Wikilinks inside documentation
  (`` `[[like this]]` `` in a template prompt) are placeholders, not links.
  Strip them before scanning.

- **Path-style links.** `[[Personal/finance/note]]` resolves fine in Obsidian;
  an audit that only compares basenames flags it as dangling.

- **Date formats.** Links may use a human-readable date
  (`Session Checkpoint — Nov 5, 2026`) or an ISO date
  (`Session Checkpoint — 2026-10-30`), while files are
  `YYYY-MM-DD-session-checkpoint.md`. Handle both, and never let token-overlap
  scoring decide a date — it will map a 10-30 link to the 10-04 note, which
  looks like a confident match and is simply the wrong day.

## Code spans are not links

A relationship written in a code span is not a link. An index note that listed
its related files as `` `Work/orcna-xxxviii-ci-schedule.md` `` was describing
the graph instead of being it. Converting those to `[[path|Title]]` took the
orphan count from 34 to 16 in a single pass. Always check an index note for
this pattern — it hides exactly where the links are most expected to work.

## Validate the checker before trusting its number

The built-in auditor is a checker too. Building it for a real vault produced
four false readings in a row:

| Symptom | Cause |
|---|---|
| 74% health (truly 98%) | Compared basenames only, so alias-resolved links looked dangling |
| `[[Financial Plan — Updated Oct 15]]` dangling | Naive `split(",")` split the alias on its own internal comma |
| `[[path/note.md]]` dangling | Trailing `.md` not stripped |
| `[[note\|alias]]` dangling | Escaped pipe in a markdown table not normalised |

An audit that under-reports hides a problem. One that over-reports sends you
"fixing" links that were never broken. The first one is the dangerous direction.

## Running the audit

```bash
audit-wikilinks                    # summary only
audit-wikilinks --verbose          # every broken link with its source file
audit-wikilinks --unlinked         # notes that nothing else links to (orphans)
```

Run it before and after any bulk edit that touches frontmatter or filenames.
Confirm the count moved and did not regress.

The auditor indexes filenames *and* aliases, so it reports what Obsidian
actually resolves. Files listed in `SKIP_FILES` still exist and resolve — the
auditor includes them.

## Related

- [deletion safety](deletion-safety.md) — removing a file leaves dangling links; check before deleting
- [canonical facts](canonical-facts.md) — the authority file that every note links to
- [scheduled jobs](scheduled-jobs.md) — the scanner that emits wikilinks
