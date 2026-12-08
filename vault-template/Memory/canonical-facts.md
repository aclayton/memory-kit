---
date: {{DATE}}
standing: current
type: system
tags: [memory, canonical, system]
summary: "The authoritative value for every named fact. When any other note disagrees with this file, this file wins — and the disagreement is a bug to fix, not an opinion to weigh."
# Terms that were asserted and are FALSE. The scanner greps every note for
# these and raises them in the index's needs-attention section, so a retracted
# fact cannot quietly come back.
retracted_terms: []
---

# Canonical facts

The authoritative value for every named fact about you and your world.

**When another note disagrees with this file, this file wins.** A disagreement is a
bug to fix, not a matter of opinion. That rule exists because it did not: an
assistant's own memory asserted one thing about a family member while the vault
asserted another, both were retrieved confidently for weeks, and nothing ever
compared them.

Every entry carries a **source** and a **date**. An entry without a source is a rumour.

Format: `- **Fact** — value. *(source, date)*`

---

## People

_Add names, relationships, and the facts that would cause a mistake if they were wrong._

- **Your name** — fill in. *(source, date)*
- **Key relationship** — fill in. *(source, date)*

## Money

_Salaries, account identifiers, recurring commitments. A wrong number here is expensive._

- **Employer** — fill in. *(source, date)*

## Systems

_Environment facts that nothing else records: machine specs, model names, paths_
_that really are the authoritative ones._

- **Main machine** — fill in. *(source, date)*

## Terminology

_Words that mean something specific in your context. A word used wrong is a_
_decision made wrong._

- **Term** — meaning. *(source, date)*

## Retracted — do NOT re-add

Facts that were asserted and are **false**. Recorded here so they cannot quietly
return. If one of these reappears anywhere, the source is wrong.

- _None yet. When you discover a fact is wrong, move it here with the reason rather_
  _than deleting it. A deleted fact gets re-learned; a retracted one is warned against._

---

## Related

- [[Memory/about-me|About me]] — the narrative version of §People
- [[memory-index|Memory index]] — the generated entry point to the vault

---

## How to use this file

- **Adding a fact**: add it here *first*, with a source and a date, then reference it
  elsewhere by link. Never restate a canonical fact in another note — link to it.
- **Disagreeing**: if a note contradicts an entry here, fix the note. If the note is
  right, fix this file — but never leave both standing.
- **Retiring**: move the entry to *Retracted* with the reason, rather than deleting
  it. A deleted fact gets re-learned; a retracted one is warned against.
- **New sections**: add them as you need them. The four above are starting points.
  Every section works the same way — a fact, a source, and a date — so the format
  scales without rewriting.
