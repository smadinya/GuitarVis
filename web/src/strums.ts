/**
 * Strummed passages, read into what the tab strip draws.
 *
 * A strum is drawn as its chord's shape, not as the notes heard in it. Those
 * notes stay in the document and are left out of the picked-note drawing, so
 * `noteIds` says which ones. No stroke direction exists here: the audio
 * cannot tell us one.
 */
import { isHidden, type Passage } from "./confidence";
import type { Note, StrummedPassage } from "./types/tabDocument";

export type TabMode = "strums" | "notes";

/** An onset this close to a passage's end counts as after it: the end is
 * t + dur, and rounding can put it just past the onset it was cut at. */
const EDGE_SEC = 1e-6;

export interface DrawnStrum {
  t: number;
  /** When it stops sounding: its longest note's end, or the next drawn strum. */
  end: number;
  /** Its shape's, whichever of them were heard. */
  places: readonly { string: number; fret: number }[];
  /** The highest confidence among its notes that sit on the shape. */
  confidence: number;
}

export interface PlayingSpan {
  t: number;
  dur: number;
  label: "strummed" | "picked";
}

export interface Strums {
  drawn: readonly DrawnStrum[];
  /** Notes that a strum stands for, drawn or hidden. */
  noteIds: ReadonlySet<string>;
  playing: readonly PlayingSpan[];
}

/** `notes` is sorted by onset. */
export function readStrums(
  passages: readonly StrummedPassage[],
  notes: readonly Note[],
  hidden: readonly Passage[],
  strings: number,
): Strums {
  if (passages.length === 0) return { drawn: [], noteIds: new Set(), playing: [] };

  const byId = new Map(notes.map((note) => [note.id, note]));
  const noteIds = new Set<string>();
  const found: (DrawnStrum & { longest: number })[] = [];
  for (const { frets, strums } of passages.flatMap((passage) => passage.shapes)) {
    const places: { string: number; fret: number }[] = [];
    frets.forEach((fret, string) => {
      if (fret !== null && string < strings) places.push({ string, fret });
    });
    for (const strum of strums) {
      const own = strum.note_ids.flatMap((id) => byId.get(id) ?? []);
      const onShape = own.filter((note) => frets[note.string] === note.fret);
      if (onShape.length === 0) continue; // unreadable: its notes stay ordinary notes
      for (const note of own) noteIds.add(note.id);
      if (own.every((note) => isHidden(hidden, note.t))) continue;
      found.push({
        t: strum.t,
        end: strum.t,
        places,
        confidence: Math.max(...onShape.map((note) => note.confidence)),
        longest: Math.max(...own.map((note) => note.t + note.dur)),
      });
    }
  }

  found.sort((a, b) => a.t - b.t);
  const drawn: DrawnStrum[] = found.map(({ longest, ...strum }, i) => ({
    ...strum,
    end: Math.max(strum.t, Math.min(longest, found[i + 1]?.t ?? Number.POSITIVE_INFINITY)),
  }));

  return { drawn, noteIds, playing: playingSpans(passages, notes) };
}

/** Strummed passages as they are, and the picked stretches between them. */
function playingSpans(
  passages: readonly StrummedPassage[],
  notes: readonly Note[],
): PlayingSpan[] {
  const sorted = [...passages].sort((a, b) => a.t - b.t);
  // For each stretch (0 is before the first passage), its first onset and last end.
  const stretches = new Map<number, { from: number; to: number }>();
  let j = 0;
  for (const note of notes) {
    while (j < sorted.length && note.t >= sorted[j].t + sorted[j].dur - EDGE_SEC) j++;
    if (j < sorted.length && note.t >= sorted[j].t) continue;
    const stretch = stretches.get(j);
    if (stretch === undefined) stretches.set(j, { from: note.t, to: note.t + note.dur });
    else stretch.to = Math.max(stretch.to, note.t + note.dur);
  }

  const spans: PlayingSpan[] = [];
  for (let k = 0; k <= sorted.length; k++) {
    const stretch = stretches.get(k);
    if (stretch !== undefined) {
      // Not on to the next passage: the silence before it is not picked.
      const to = Math.min(stretch.to, sorted[k]?.t ?? Number.POSITIVE_INFINITY);
      spans.push({ t: stretch.from, dur: to - stretch.from, label: "picked" });
    }
    if (k < sorted.length) {
      spans.push({ t: sorted[k].t, dur: sorted[k].dur, label: "strummed" });
    }
  }
  return spans;
}
