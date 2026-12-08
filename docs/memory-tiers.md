# Memory tiers

When an assistant is attached to the vault, memory splits into two layers.
Understanding which layer does what prevents the most common failure: a copy
that drifts, and a copy that is what gets read.

## The two tiers

| Tier | Where it lives | Size | Loads | Purpose |
|---|---|---|---|---|
| Tier 1 | The assistant's always-loaded memory | Hard character limit | Every turn | Pointers, environment facts, standing conventions |
| Tier 2 | The vault | Unbounded | On demand | The source of truth for everything else |

Tier 1 is injected into every prompt. It is the most expensive real estate in
the system — every character is paid for on every turn. Tier 2 costs nothing
until read, and can hold as much as the filesystem allows.

## Write to Tier 2 first

The vault is written first, always. Tier 1 keeps at most a pointer. When a
fact is written to Tier 1 before the vault, two things happen:

1. The Tier-1 entry contradicts the vault entry (which is often fuller and more
   current).
2. The Tier-1 copy drifts — it is not updated when the vault is, because
   nothing ties them together.

The copy is what gets read, because Tier 1 is always in context. The correct
vault entry sits unseen. This is not hypothetical: a path in one such pointer
was already wrong before it was caught.

## What earns a place in Tier 1

Three things belong in always-loaded memory:

- **A pointer to the vault's entry points.** Not the content behind them — the
  path, and the fact that the vault is authoritative. "The vault at `~/vault`
  is the source of truth. Entry points: `memory-index.md` and
  `Memory/canonical-facts.md`."

- **An environment fact nothing else records.** The host machine's specs, the
  user account the assistant runs as, a filesystem path that matters in every
  turn.

- **A standing convention that applies to every turn.** A formatting rule, a
  naming convention, a tone constraint. A thing the assistant must know before
  it can do anything else.

Everything else belongs in Tier 2 or in a skill. Specifically:

- **Procedures** belong in a skill, not in memory. A skill loads only when
  relevant and travels between installs; an always-loaded procedure competes
  for a hard character budget and doesn't follow the user to another machine.
- **Facts already in the vault** do not belong in memory. They are already
  reachable; the copy is what drifts.

## Measure duplication before trimming

A Tier-1 store at 95% of its budget is a symptom, not the problem. The problem
is that the write path copies vault content into memory. Trimming the store
without fixing the path means the same facts return within days.

Measure what is actually duplicated before removing anything. Entries in the
assistant's memory store are separated by a `§` delimiter on its own line.
Count them:

```bash
python3 - <<'PY'
from pathlib import Path
store = Path.home() / '.hermes' / 'memories' / 'MEMORY.md'
text = store.read_text()
entries = [e.strip() for e in text.split('\n§\n') if e.strip()]
print(f'{len(entries)} entries, {sum(map(len, entries)) + 2*(len(entries)-1)} chars')
for i, e in enumerate(entries):
    print(f'  [{i}] {len(e):4d}  {e[:70]!r}')
PY
```

Then grep the vault for each entry's distinctive tokens. An entry already
present in `Memory/canonical-facts.md` is a copy, not a fact of its own — the
vault version carries a source and a date and wins on disagreement. Remove the
duplicates, keep the pointer.

## Consolidating without fixing the write path is a treadmill

A consolidation pass took a store from 95% to 59% of budget. It was back at
98% within days, re-learned from the vault — the same facts in the same words.
Trimming buys days, not months. The fix is in the write path: stop promoting
vault content into Tier 1.

## Migrate before you cut

Some Tier-1 entries have no vault home. Removing those loses the fact outright.
Grep first to establish which entries are genuinely memory-only, write those
into `canonical-facts.md` — or the note or skill that governs them — and only
then remove the duplicates.

Verify by token, not by count. Build the check from the distinctive strings of
the entries you deleted and grep the vault and the skills tree for each one.
Every token must resolve somewhere before the pass is done.

## Setting the character limit higher is the wrong fix

The limit is configurable, but a bigger always-on block is paid on every turn
and is exactly what refills. Fix the write path instead. If the prompt is too
expensive overall, look at the tool schemas first — they typically outweigh
memory by an order of magnitude.

## Related

- [canonical facts](canonical-facts.md) — the authority file that keeps facts from drifting
- [standing vs status](standing-vs-status.md) — how the scanner separates generated logs from knowledge
- [scheduled jobs](scheduled-jobs.md) — the cron jobs that produce generated content
