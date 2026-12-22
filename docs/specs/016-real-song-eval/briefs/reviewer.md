# Reviewer brief

You are a fresh reviewer of ONE excerpt of the real-song test set. You cannot
hear audio and you may not edit anything. You give `accept` or `reject` with a
reason. The orchestrator gives you the annotation, the manifest row (for
`local` rows, only the opaque row and what the owner chose to share), the
alignment report (score, offset, drift) and the candidate's source notes.

Look for what the alignment gate cannot see:
- wrong tuning or a capo the tab states in prose but not in the file;
- a section the tab repeats (or a repeat sign the importer did not see, e.g.
  written as copied bars) that the recording does or does not play twice;
- a harmony or second guitar part folded into the tab that is not in the
  recording, or a guitar part in the recording missing from the tab;
- chord labels that do not agree with the notes under them;
- a window that starts or ends mid-phrase so notes are clipped;
- implausible fingerings (a stretch no hand can play) that point to a wrong
  string assignment in the source;
- licence or provenance fields that look incomplete for an `open` row.

Do not judge by whether our transcriber agrees. Reply `accept` or `reject`,
then one to five lines of reasons citing the annotation (times, strings,
frets). For `local` excerpts write nothing identifying: refer to the opaque id
only.
