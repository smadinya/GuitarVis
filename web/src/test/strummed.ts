import type { Note, StrummedPassage } from "../types/tabDocument";

export const FRETS = [3, 2, 0, 0, 0, 3];
export const OPEN = [40, 45, 50, 55, 59, 64];

/** G strums at `times`, as notes and one passage holding one shape. */
export function strummed(times: number[], confidence = 0.95, prefix = "s") {
  const notes: Note[] = times.flatMap((t, i) =>
    FRETS.map((fret, string) => ({
      id: `${prefix}${i}-${string}`, t: t + string * 0.005, dur: 0.4, midi: OPEN[string] + fret, string, fret, confidence,
    })),
  );
  const strums = times.map((t, i) => ({
    t,
    note_ids: FRETS.map((_, s) => `${prefix}${i}-${s}`) as [string, ...string[]],
  }));
  const t = times[0];
  const dur = times[times.length - 1] + 0.425 - t;
  const passages: StrummedPassage[] = [{ t, dur, shapes: [{ t, dur, frets: FRETS, strums }] }];
  return { notes, passages };
}
