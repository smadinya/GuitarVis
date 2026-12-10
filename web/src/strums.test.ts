import { expect, it } from "vitest";
import { readStrums } from "./strums";
import type { Note, StrummedPassage } from "./types/tabDocument";

const FRETS = [3, 2, 0, 0, 0, 3];
const OPEN = [40, 45, 50, 55, 59, 64];

/** G strums at `times`, as notes and one passage holding one shape. */
function strummed(times: number[], confidence = 0.95) {
  const notes: Note[] = times.flatMap((t, i) =>
    FRETS.map((fret, string) => ({
      id: `s${i}-${string}`, t: t + string * 0.005, dur: 0.4, midi: OPEN[string] + fret, string, fret, confidence,
    })),
  );
  const strums = times.map((t, i) => ({
    t,
    note_ids: FRETS.map((_, s) => `s${i}-${s}`) as [string, ...string[]],
  }));
  const t = times[0];
  const dur = times[times.length - 1] + 0.425 - t;
  const passages: StrummedPassage[] = [{ t, dur, shapes: [{ t, dur, frets: FRETS, strums }] }];
  return { notes, passages };
}
const picked = (id: string, t: number): Note => ({ id, t, dur: 0.2, midi: 64, string: 5, fret: 0, confidence: 0.95 });

it("shows numbers on a shape's first strum, and again after two seconds", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5, 3, 3.5]);
  const { drawn } = readStrums(passages, notes, [], 6);
  expect(drawn.map((s) => s.numbers)).toEqual([true, false, false, false, true, false]);
  expect(drawn[0].places).toEqual(FRETS.map((fret, string) => ({ string, fret })));
});

it("ends a strum at the next one, or with its longest note", () => {
  const { notes, passages } = strummed([1, 1.2, 1.4, 1.6]);
  const ends = readStrums(passages, notes, [], 6).drawn.map((s) => s.end);
  expect(ends.slice(0, 3)).toEqual([1.2, 1.4, 1.6]);
  expect(ends[3]).toBeCloseTo(2.025);
});

it("hides a strum only when all its notes are hidden, and restates the shape after it", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5]);
  // Covers all of the strum at 1.5, and the strum at 2 but for its top string.
  const { drawn, noteIds } = readStrums(passages, notes, [{ from: 1.4, to: 2.022 }], 6);
  expect(drawn.map((s) => [s.t, s.numbers])).toEqual([[1, true], [2, true], [2.5, false]]);
  expect(noteIds.has("s1-0")).toBe(true); // hidden, and not drawn as a note either
});

it("takes its strength from the notes on the shape", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5], 0.55);
  notes[0] = { ...notes[0], string: 1, fret: 9, confidence: 1 }; // off the shape
  expect(readStrums(passages, notes, [], 6).drawn[0].confidence).toBe(0.55);
});

it("labels strummed and picked stretches in one song", () => {
  const a = strummed([1, 1.5, 2, 2.5]);
  const notes = [picked("p0", 0.2), ...a.notes, picked("p1", 4), picked("p2", 5)];
  const spans = readStrums(a.passages, notes, [], 6).playing;
  expect(spans.map((s) => s.label)).toEqual(["picked", "strummed", "picked"]);
  expect(spans.map((s) => s.t)).toEqual([0.2, 1, 4]);
  expect(spans[0].t + spans[0].dur).toBeCloseTo(1);
  expect(spans[2].t + spans[2].dur).toBeCloseTo(5.2);
});

it("counts an onset at a passage's end, to rounding, as after it", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5]);
  const end = passages[0].t + passages[0].dur;
  const spans = readStrums(passages, [...notes, picked("p", end - 1e-9)], [], 6).playing;
  expect(spans.map((s) => s.label)).toEqual(["strummed", "picked"]);
  expect(spans[1].t).toBeCloseTo(end);
});

it("is empty for a song with nothing strummed", () => {
  const strums = readStrums([], [picked("p", 1)], [], 6);
  expect([strums.drawn, strums.noteIds.size, strums.playing]).toEqual([[], 0, []]);
});

it("ignores a string the tuning lacks, and leaves a strum it cannot read as notes", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5]);
  passages[0].shapes[0].strums[3].note_ids = ["gone"];
  const strums = readStrums(passages, notes, [], 4);
  expect(strums.drawn[0].places.map((p) => p.string)).toEqual([0, 1, 2, 3]);
  expect(strums.drawn).toHaveLength(3);
  expect(strums.noteIds.has("s3-0")).toBe(false);
});
