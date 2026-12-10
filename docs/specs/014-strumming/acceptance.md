# Manual acceptance

**Spec:** [014 — How it is judged](spec.md#how-it-is-judged)

Checks that cannot be automated honestly. A person runs each one by ear and in
a browser, against real services, and records the result here.

Filled in before the PR is merged.

## Setup

- Commit: …
- Machine and OS: …
- Browsers and versions: …
- Song: title, length, and where it is strummed and where it is picked

Use a song with both strummed and picked parts that this database has not seen,
or delete its job row first. The api dedupes uploads by content hash and returns
any job that has not failed, and the compose volumes keep old jobs across
restarts. To reuse a song, delete its row from the `jobs` table first, as
[008's record](../008-3d-guitar/acceptance.md#setup) explains (a job's `title`
is the upload's file name without its extension):

```
docker compose exec postgres psql -U guitarvis -d guitarvis -c "DELETE FROM jobs WHERE title = '<song title>'"
```

For the last check, keep a song that finished before this change.

## Checks

- [ ] The shapes follow the chord changes.
- [ ] Each change between strummed and picked is marked within about a bar.
- [ ] No picked line is drawn as slashes.
- [ ] "All notes" shows every note, and the choice survives a reload.
- [ ] On the guitar, a held chord stays on its strings.
- [ ] The header and the label row read well in light and dark, and at 400 px wide.
- [ ] A song finished before this change looks as it did.

Notes: …
