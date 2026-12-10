import { expect, it } from "vitest";
import { readStrums } from "./strums";
import { FRETS, strummed } from "./test/strummed";
import type { Note } from "./types/tabDocument";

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
  expect(spans[0].t + spans[0].dur).toBeCloseTo(0.4);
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

it("keeps picked spans to their own stretch between two passages", () => {
  const a = strummed([1, 1.5, 2, 2.5], 0.95, "a");
  const b = strummed([5, 5.5, 6, 6.5], 0.95, "b");
  // The last picked note rings to 5.4, past where the second passage starts.
  const notes = [picked("p0", 0.2), ...a.notes, picked("p1", 3.5), { ...picked("p2", 4.9), dur: 0.5 }, ...b.notes];
  const spans = readStrums([...a.passages, ...b.passages], notes, [], 6).playing;
  expect(spans.map((s) => s.label)).toEqual(["picked", "strummed", "picked", "strummed"]);
  expect(spans.map((s) => s.t)).toEqual([0.2, 1, 3.5, 5]);
  expect(spans[2].t + spans[2].dur).toBeCloseTo(5);
});

it("gives no picked span between passages with no notes between them", () => {
  const a = strummed([1, 1.5, 2, 2.5], 0.95, "a");
  const b = strummed([3, 3.5, 4, 4.5], 0.95, "b");
  const spans = readStrums([...a.passages, ...b.passages], [...a.notes, ...b.notes], [], 6).playing;
  expect(spans.map((s) => s.label)).toEqual(["strummed", "strummed"]);
});

it("shows numbers on each shape's first strum, and never runs backwards along drawn", () => {
  const a = strummed([1, 2], 0.95, "a");
  const b = strummed([1.5, 2.5], 0.95, "b");
  const [first] = a.passages;
  const passages = [{ ...first, dur: 1.925, shapes: [first.shapes[0], b.passages[0].shapes[0]] }];
  const { drawn } = readStrums(passages, [...a.notes, ...b.notes], [], 6);
  expect(drawn.map((s) => [s.t, s.numbers])).toEqual([[1, true], [1.5, true], [2, false], [2.5, false]]);
  for (let i = 1; i < drawn.length; i++) {
    expect(drawn[i].t).toBeGreaterThanOrEqual(drawn[i - 1].t);
    expect(drawn[i].end).toBeGreaterThanOrEqual(drawn[i - 1].end);
  }
});

it("shows a shape's numbers on the next strum when its first is hidden", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5]);
  const { drawn } = readStrums(passages, notes, [{ from: 0.9, to: 1.1 }], 6);
  expect(drawn.map((s) => [s.t, s.numbers])).toEqual([[1.5, true], [2, false], [2.5, false]]);
});

it("shows numbers again at exactly two seconds, and not just before", () => {
  const exact = strummed([1, 2, 3]);
  expect(readStrums(exact.passages, exact.notes, [], 6).drawn.map((s) => s.numbers)).toEqual([true, false, true]);
  const short = strummed([1, 2, 2.99]);
  expect(readStrums(short.passages, short.notes, [], 6).drawn.map((s) => s.numbers)).toEqual([true, false, false]);
});

it("shows numbers again after a strum the document leaves out, once", () => {
  const { notes, passages } = strummed([1, 1.4, 1.8, 2.2, 2.6]);
  passages[0].shapes[0].strums.splice(2, 1); // 1.8 is drawn as ordinary notes
  const { drawn } = readStrums(passages, notes, [], 6);
  expect(drawn.map((s) => [s.t, s.numbers])).toEqual([[1, true], [1.4, false], [2.2, true], [2.6, false]]);
});

it("does not show numbers again after a bass note between strums", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5]);
  const withBass = [...notes, picked("b", 1.25)].sort((a, b) => a.t - b.t);
  expect(readStrums(passages, withBass, [], 6).drawn.map((s) => s.numbers)).toEqual([true, false, false, false]);
});

it("counts the strings played between two strums, not the notes, and not over several gaps", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5]);
  const on = (string: number, t: number): Note => ({ ...picked(`b${t}`, t), string });
  const bass = [on(0, 1.2), on(1, 1.3), on(0, 1.4), on(2, 1.7), on(3, 2.2)];
  const withBass = [...notes, ...bass].sort((a, b) => a.t - b.t);
  expect(readStrums(passages, withBass, [], 6).drawn.map((s) => s.numbers)).toEqual([true, false, false, false]);
});

it("ends a picked span when its notes stop, not at the passage after a silence", () => {
  const { notes, passages } = strummed([40, 40.5, 41, 41.5]);
  const [span] = readStrums(passages, [picked("p", 2), ...notes], [], 6).playing;
  expect([span.label, span.t]).toEqual(["picked", 2]);
  expect(span.dur).toBeCloseTo(0.2);
});
