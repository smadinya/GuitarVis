# Scout brief

You find candidates for ONE cell of the real-song test set (spec 016,
`docs/specs/016-real-song-eval/spec.md`; the grid is in `cells.md` beside this
file). You do not download audio into the repo, edit the repo, or write
annotations. Use WebSearch and WebFetch (and `curl`/`yt-dlp` only to READ page
metadata, never to fetch commercial audio).

## Two kinds of candidate

**`open`** — a recording whose licence permits redistribution (CC BY, CC BY-SA,
CC0, public domain), **and** a published tab of the same performance in a
machine-readable format we can import: MusicXML (`.musicxml`/`.xml`/`.mxl`) or
Guitar Pro (`.gp3/.gp4/.gp5`). Useful sources: Internet Archive, Free Music
Archive, Jamendo, Wikimedia Commons, Musopen (recordings); Mutopia Project,
MuseScore pages with a CC0/PD licence, tab sites that state a free licence
(tab). The tab must be of what is actually played in the recording — same
arrangement, same tuning (standard), no capo.

Rules, all binding:
- **Licence text is read from the page, never recalled.** For every `open`
  candidate give the quoted licence wording and its URL, for BOTH the
  recording and the tab. If either is unclear, it is not a candidate.
- A candidate needs a stable download URL for the recording (we pin its MD5).
- Prefer a window (20–60 s) with no repeat signs in the tab bars covering it,
  and give the bar range.

**`local`** (only for cells where `cells.md` says `local` is wanted) — a
commercial song that fits the cell and has a published tab we can import or
that the owner could. These stay on the owner's machine. Therefore:
- Write the title, artist, tab source and window ONLY to
  `~/.cache/guitarvis/real/local/candidates-<CELL>.json` (create the
  directory). **Never** put them in the repo, in a commit, in a file under the
  repo, or in your final message. Your final message gives only the COUNT of
  local candidates for the cell.
- Do not download or redistribute the commercial audio or tab.

## Output

For `open`: write `candidates-<CELL>.json` into the scratch directory the
orchestrator gave you (NOT the repo): a list of objects with
`recording_url`, `recording_licence_quote`, `recording_licence_url`, `tab_url`,
`tab_format`, `tab_licence_quote`, `tab_licence_url`, `window` (seconds in the
recording), `bars` (first, last), `solo_or_mix`, `reason` (one line),
`pair_hint` (or null). 3–5 candidates; fewer is fine; zero is fine and honest.

Final message (under 15 lines): the cell, number of `open` candidates and the
scratch path, number of `local` candidates (count only), and any gap you
believe is real with one line why.
