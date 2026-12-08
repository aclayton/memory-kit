# Scheduled jobs

The scanner, the index, and the review are automated by cron. Getting the
schedule right prevents two failures: a stale index that misses today's notes,
and a review job that re-raises settled questions forever.

## Two scans, not one

A morning scan alone misses everything written that day. A scan at 07:15
builds an index that cannot contain the notes written at 07:30, 11:00, and
23:00 — so anything written after the morning pass sits unindexed until the
next morning.

The fix is a second scan after the last writer of the day:

| Run | When | Purpose |
|---|---|---|
| Morning | Before any content-generating job | The review reads a fresh index |
| Evening | After the day's writers finish | Same-day notes are indexed tonight, not tomorrow |

Map your writers first, then choose scan times. The morning scan should run
*before* the first writer; the evening scan should run *after* the last one.
In a typical setup the morning scan lands around 06:55 and the evening scan
around 23:15.

## The crontab shape

The installer writes one marked line per scan. Each line carries the marker
`# memory-kit` so re-running the installer replaces rather than stacks:

```
15 7 * * * PATH=/usr/local/bin:/usr/bin:/bin "~/.local/bin/vault-scan" >> "~/.local/state/memory-kit/vault-scan.log" 2>&1 # memory-kit
15 23 * * * PATH=/usr/local/bin:/usr/bin:/bin "~/.local/bin/vault-scan" >> "~/.local/state/memory-kit/vault-scan.log" 2>&1 # memory-kit
```

The PATH is explicit because cron runs with a bare environment. The log
destination is under `~/.local/state/` — the XDG state directory, which is
where runtime artefacts belong.

Install the schedule:

```bash
./install.sh --with-cron --with-evening-scan
```

Or set custom times:

```bash
./install.sh --with-cron --cron-at 06:55 --with-evening-scan --evening-at 23:15
```

## Verify it ran

A scheduled job that fails quietly is the normal failure mode. Two commands
confirm it is working:

```bash
crontab -l                                          # the entry is there
tail ~/.local/state/memory-kit/vault-scan.log       # and it ran
```

The log carries a timestamped line for each scan so you can see when the last
one completed.

## The review job trap

An automated review job that reads the index and flags problems — stale notes,
duplicates, missing frontmatter — must be able to see its own prior verdicts.
Without that, settled questions are re-raised forever.

The concrete failure: a review job flagged one file for deletion five times
over seven weeks. Each time a human cleared the flag in an interactive
session. The job never saw those clearances because they happened outside its
context. It kept proposing the same deletion, and the human eventually learned
to skim past the whole section.

Two fixes prevent this:

- **Continuity on the job's own output.** The job writes its findings to a
  durable note. The next run reads that note and skips anything it already
  reported and that was cleared.

- **Naming the settled items in the prompt.** The job's prompt includes the
  list of items that have been reviewed and dismissed, with the reason, so it
  can recognise a settled question without needing the full conversation
  history.

## Require evidence for any duplicate claim

A review job that claims two notes are duplicates must state what it compared.
"Same date and similar filename" is not evidence — a batch of notes written on
the same day will share a date by construction. The job should quote the
distinctive strings from each note and state the similarity measure. Without
evidence, every duplicate claim should be treated as unverified.

## Settled findings become noise

A job's own accumulated reports turn into noise. When a finding is settled —
duplicate confirmed, stale note archived, frontmatter fixed — write the
resolution into a durable note the next run reads, and stop reporting it.
Otherwise the output grows monotonically and the user learns to skip the whole
section, including the new findings that actually need attention.

## Platform notes

- **macOS:** `cron` cannot read `~/Documents`, `~/Desktop`, or `~/Downloads`
  unless it has Full Disk Access (System Settings → Privacy & Security → Full
  Disk Access). Keep the vault outside those folders, or grant the permission.
- **WSL:** cron does not run until started (`sudo service cron start`) and needs
  enabling to survive a restart.
- **Managed work machines** often disable user cron. Run `vault-scan` by hand;
  the index does not care who built it.

## Related

- [standing vs status](standing-vs-status.md) — the `generated` standing that cron-written notes get
- [deletion safety](deletion-safety.md) — the review job's deletion recommendations
- [link health](link-health.md) — the link audit to run after every scanner change
