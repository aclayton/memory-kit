# Standing vs status

Two frontmatter fields that serve different purposes. Mixing them destroys one of
them, and the collision is silent.

## The two axes

| Field | Who writes it | What it means |
|---|---|---|
| `status:` | A human | Free-text prose about where the document is in a process |
| `standing:` | The scanner (inferred on read) | Controlled vocabulary about whether the note still stands |

`status:` carries human process state. Real values look like:

```
status: "RECOMMENDATION — for group conscience, not adopted"
status: "final — for presentation"
status: "resolved (partial — see remaining)"
```

This field is load-bearing prose. Do not replace it with a controlled vocabulary —
the four keywords would either clobber the detail or lose it entirely. Leave it
alone.

`standing:` is a machine-readable classification:

| Value | Means |
|---|---|
| `current` | The note is live knowledge and should be trusted |
| `generated` | The note was written by a cron job or script — a log, not a claim |
| `superseded` | A newer note replaces this one; use `superseded_by:` to point at it |
| `historical` | Still true, but about the past — a closed project, a former role |

## Inference on read

Cron-written notes arrive every day without a `standing:` field. If the scanner
trusts the field alone, new notes report as unset and the index degrades on its
own. The fix is inference as a fallback:

- A note in a generated folder (`Daily/`, and any path the vault config marks as
  a log source) is inferred as `generated`.
- Everything else defaults to `current` unless a `superseded_by:` field says
  otherwise.
- A human can override by setting `standing:` explicitly.

The scanner still writes `standing: generated` into the index for generated
notes so the reader can tell at a glance. It does not modify the note's
frontmatter — the note itself stays as its writer left it.

## Splitting one folder: `generated-pattern` and `.memory-kit.conf`

Folder-level classification breaks down the moment one folder holds both kinds of
note. A real vault had a `Magick/` folder with **85 generated daily workings and one
genuine note** in it. Calling the folder `generated` hides the real note; calling it
knowledge files 85 logs as knowledge. Neither is acceptable, and no folder rule can
express the difference.

So classification is by **path pattern** as well as by folder:

```bash
vault-scan --generated-pattern 'Magick/magick-planetary-working-*.md' \
           --generated-pattern 'Daily/*-session-checkpoint.md'
```

`*` matches within one path segment and does not cross `/`, so a pattern cannot
accidentally swallow a nested note. Anything matching is a log: counted per folder,
excluded from the knowledge sections.

**Put the rules in the vault instead of in every command.** A `.memory-kit.conf` at the
vault root holds them, which means they travel with the vault, are version-controlled
with it, and keep cron lines short:

```
# .memory-kit.conf
generated-pattern: Daily/*-session-checkpoint.md
generated-pattern: Magick/magick-planetary-working-*.md
generated-dir: Journal
```

Two rules make the result predictable:

- **Declaring rules silences the built-in defaults.** The generic `Daily, Inbox, Logs,
  Journal` folder list applies only when the vault and the command line are both silent.
  Otherwise you would be fighting rules you cannot see — and `Inbox` in particular means
  *unfiled*, not *generated*, so silently classifying it is wrong for most vaults.
- **An explicit `standing:` in a note's frontmatter still wins** over any pattern. A
  generated-looking filename that a human has marked `current` stays knowledge.

Order of resolution: declared frontmatter → path pattern → folder → `current`.

## Before claiming a field name is free

Run this against the vault before choosing a field name:

```bash
grep -rh --include='*.md' -E '^status:' ~/vault | sort | uniq -c
```

If `status:` already carries prose, pick a different field for the controlled
vocabulary. The two axes need two fields — if the vault already uses `status:`
for human prose, use `standing:` for machine classification. Never reuse a field
that already has content you cannot replace.

## Why the split matters

A vault without `standing:` has no way to tell a log from a fact. The morning
index fills with generated content (session checkpoints, daily workings) and the
reader cannot tell which notes hold durable knowledge and which are yesterday's
output. Separating them lets the index put logs in their own section and keeps
the knowledge index clean.

A vault without a controlled `standing:` also has no way to mark a note as
replaced. Two competing documents sit side by side — one labelled "Final" in its
title, the other newer and correct — and nothing surfaces the relationship.
`superseded_by:` makes it explicit, and the scanner raises any citation of a
superseded note in the **⚠ Needs attention** section.

## Adding the field to existing notes

The kit includes `vault-status-migrate`, a one-shot tool that adds `standing:`
to notes that lack it. Always run it with `--dry-run` first — it reports the
count per inferred standing, and in a vault where most notes are generated logs,
that preview tells you whether the inference rules match your folder layout
before a single file is touched.

```bash
vault-status-migrate --dry-run
```

## Related

- [canonical facts](canonical-facts.md) — the authority file that uses `standing: current`
- [scheduled jobs](scheduled-jobs.md) — the cron jobs that write `generated` notes
- [memory tiers](memory-tiers.md) — where each standing lives in the two-tier model
