/**
 * Strummed passages, read into what the tab strip draws.
 *
 * A strum is one vertical mark, not a column of notes. The notes it stands
 * for stay in the document and are left out of the picked-note drawing, so
 * `noteIds` says which ones. No stroke direction exists here: the audio
 * cannot tell us one.
 */
import { isHidden, type Passage } from "./confidence";
import { firstIndex } from "./playback/cursor";
import type { Note, StrummedPassage } from "./types/tabDocument";

export type TabMode = "strums" | "notes";

/** How long a shape's fret numbers stay unrepeated. */
export const RESTATE_SEC = 2;

/** Ordinary notes on this many strings between two strums read as a chord,
 * such as a strum that could not take the shape. A slash after it would seem
 * to repeat that chord, so the shape's numbers show again. */
const CHORD_STRINGS = 3;

/** An onset this close to a passage's end counts as after it: the end is
 * t + dur, and rounding can put it just past the onset it was cut at. */
const EDGE_SEC = 1e-6;

export interface DrawnStrum {
  t: number;
  /** When it stops sounding: its longest note's end, or the next drawn strum. */
  end: number;
  places: readonly { string: number; fret: number }[];
  /** Fret numbers, rather than slashes. */
  numbers: boolean;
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
  const shapes = passages
    .flatMap((passage) => passage.shapes)
    .map(({ t, frets, strums }) => ({
      t,
      frets,
      strums: strums.map((strum) => {
        const own = strum.note_ids.flatMap((id) => byId.get(id) ?? []);
        return { t: strum.t, own, onShape: own.filter((note) => frets[note.string] === note.fret) };
      }),
    }));

  // All of them, before any numbers are decided: what is left is drawn as
  // ordinary notes, and those can come between two strums.
  const noteIds = new Set<string>();
  for (const { own, onShape } of shapes.flatMap((shape) => shape.strums)) {
    if (onShape.length > 0) for (const note of own) noteIds.add(note.id);
  }
  const ordinary = notes.filter((note) => !noteIds.has(note.id));

  const found: (DrawnStrum & { longest: number })[] = [];
  for (const shape of shapes) {
    const places: { string: number; fret: number }[] = [];
    shape.frets.forEach((fret, string) => {
      if (fret !== null && string < strings) places.push({ string, fret });
    });
    let lastNumbered = Number.NEGATIVE_INFINITY;
    let previousDrawn = false;
    let next = firstIndex(ordinary, (note) => note.t >= shape.t);
    for (const { t, own, onShape } of shape.strums) {
      const between = new Set<number>(); // strings of the ordinary notes since the last strum
      for (; next < ordinary.length && ordinary[next].t < t; next++) between.add(ordinary[next].string);
      if (onShape.length === 0 || own.every((note) => isHidden(hidden, note.t))) {
        previousDrawn = false;
        continue;
      }
      const numbers = !previousDrawn || between.size >= CHORD_STRINGS || t - lastNumbered >= RESTATE_SEC;
      if (numbers) lastNumbered = t;
      previousDrawn = true;
      found.push({
        t,
        end: t,
        places,
        numbers,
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
