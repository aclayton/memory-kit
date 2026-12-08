# Canonical facts

An authority file that outranks every other note in the vault. It exists because
without one, a wrong fact and its correction can sit side by side for weeks with
nothing ever comparing them.

## The problem it fixes

An assistant's own memory asserted that a family member was a son. The vault
asserted a daughter, correctly. Both were retrieved confidently — the assistant
read its Tier-1 memory, and the vault returned its own entry — and the
contradiction went unnoticed because nothing cross-checked the two sources. The
assistant gave the wrong answer in several conversations over several weeks
before a human spotted it.

An authority file stops that by declaring one source as the winner. When a
disagreement exists, it is a bug to fix, not an opinion to weigh. Fix it: update
whichever side is wrong, and never leave both standing.

## How it works

Every entry carries a **source** and a **date**:

```
- **Fact** — value. *(source, date)*
```

A fact without a source is a rumour. The source can be a person, a document, a
config file, or a measurement — but it must name where the fact came from and
when it was last confirmed.

The file is the first place an assistant reads when it needs a named fact about
the user. It is also the first place to write to when a new fact is learned:
add it here *first*, then link to it from other notes. Never restate a canonical
fact elsewhere — a copy drifts, and the copy is the one that gets read.

## Sections

The file starts with four placeholder sections — **People**, **Money**,
**Systems**, **Terminology** — but you can add more. Every section works the
same way: a fact, a source, and a date. Add facts that, if wrong, would cause
real harm: names, relationships, salaries, account identifiers, machine specs,
and domain-specific vocabulary.

## Retracted terms

When a fact turns out to be wrong, do not delete it from the file. Move it to
the **Retracted — do NOT re-add** section with the reason it was retracted. A
deleted fact gets re-learned the next time an assistant encounters the old
text; a retracted one is recorded as false and actively warned against.

The retracted terms list lives in the file's frontmatter:

```yaml
retracted_terms: ["term-one", "term-two"]
```

The scanner greps every vault note for these strings and surfaces any match in
the index's **⚠ Needs attention** section. That means a retracted fact cannot
quietly return — the scanner catches it before a human needs to.

What earns a spot in the list: a fact that was asserted in a real note and
turned out to be false. A synthetic test string that was never in the vault
does not belong. A fact that was merely outdated (a salary that changed, a team
that moved) is better handled by updating the canonical entry — retraction is
for things that were *never* true.

A retracted-term match against a generated log is a false alarm — logs describe,
they do not assert. The scanner checks knowledge notes (`current`/`historical`)
only, so a session checkpoint that documented the correction does not trigger
its own alert.

## Related

- [standing vs status](standing-vs-status.md) — the two axes that tell the scanner how to classify a note
- [memory tiers](memory-tiers.md) — why the authority file lives in the vault, not in always-loaded memory
- [link health](link-health.md) — how to link to this file so the reference actually resolves
