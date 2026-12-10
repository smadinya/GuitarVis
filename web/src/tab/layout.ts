/**
 * The tab strip as a list of things to draw. Pure: the same song, time,
 * viewport and loop always give the same list, so everything worth testing
 * about the strip is tested here, and TabStrip only paints.
 *
 * Position is linear in song seconds (ADR 0002): a bad beat grid moves the
 * bar lines and nothing else.
 */
import { CHORD_THRESHOLDS, emphasis, isHidden, type Passage } from "../confidence";
import { EMPTY_MESSAGE, UNCLEAR_LABEL, stringLabels } from "../labels";
import { inWindow } from "../playback/cursor";
import type { LoopPoints } from "../playback/engine";
import type { Song } from "../song";
import type { TabMode } from "../strums";

/** Song seconds to pixels. At 0.5× the strip scrolls half as fast. */
export const PX_PER_SEC = 150;
/** The playhead's place, as a fraction of the width. Right of it is look-ahead. */
export const PLAYHEAD_AT = 0.2;

const PAD = 8;
const ROW = 20;
const STRING_GAP = 18;
const GUTTER = 22; // the string labels' column, drawn over the scrolling notes
/** Estimated width of one character of text, in CSS pixels. */
export const GLYPH_W = 7;
const LABEL_INSET = 2; // between a chord or section label and the edge it follows
const PAST_ALPHA = 0.45;
const SLASH_HALF = 5; // half the height, and of the width, of a strum's slash

/** Colours by role. TabStrip maps each to a --tab-* custom property. */
export type Paint =
  | "background"
  | "text"
  | "muted"
  | "accent"
  | "string"
  | "bar"
  | "playhead"
  | "loop"
  | "hidden";

export type Font = "fret" | "fretBold" | "chord" | "chordLarge" | "label" | "message";
export type Align = "left" | "center";

export type DrawOp =
  | { kind: "rect"; x: number; y: number; w: number; h: number; paint: Paint; alpha: number }
  | {
      kind: "line";
      x1: number;
      y1: number;
      x2: number;
      y2: number;
      paint: Paint;
      width: number;
      alpha: number;
    }
  | {
      kind: "text";
      x: number;
      y: number;
      text: string;
      paint: Paint;
      font: Font;
      align: Align;
      alpha: number;
    };

/** CSS pixels. */
export interface Viewport {
  width: number;
  height: number;
}

export interface Rows {
  /** null when there are no sections: the row collapses. */
  sectionY: number | null;
  /** The strummed / picked labels. null when nothing is strummed. */
  playingY: number | null;
  /** null when there are no chords. */
  chordY: number | null;
  /** By string, 0 the lowest. The highest string is drawn on top. */
  stringY: number[];
  top: number;
  bottom: number;
  /** The strip's height in CSS pixels. */
  height: number;
}

export function rowsOf(song: Song): Rows {
  let y = PAD;
  let sectionY: number | null = null;
  let chordY: number | null = null;
  let playingY: number | null = null;
  if (song.sections.length > 0) {
    sectionY = y + ROW / 2;
    y += ROW;
  }
  if (song.strums.playing.length > 0) {
    playingY = y + ROW / 2;
    y += ROW;
  }
  if (song.chords.length > 0) {
    chordY = y + ROW / 2;
    y += ROW;
  }
  const count = song.tuning.length;
  const top = y + STRING_GAP / 2;
  const stringY = Array.from({ length: count }, (_, s) => top + (count - 1 - s) * STRING_GAP);
  const bottom = top + (count - 1) * STRING_GAP;
  return { sectionY, playingY, chordY, stringY, top, bottom, height: bottom + STRING_GAP / 2 + PAD };
}

export function layout(
  song: Song,
  now: number,
  viewport: Viewport,
  loop: LoopPoints,
  mode: TabMode = "strums",
): DrawOp[] {
  const rows = rowsOf(song);
  const { width, height } = viewport;
  const playheadX = width * PLAYHEAD_AT;
  const x = (t: number) => playheadX + (t - now) * PX_PER_SEC;
  const from = now - playheadX / PX_PER_SEC;
  const to = now + (width - playheadX) / PX_PER_SEC;
  // Only what is near the screen is read, so a frame costs the same an hour
  // into a song as at its start.
  const hidden = inWindow(song.hidden, from, to, (p) => p.from, (p) => p.to);
  // A label stays readable at the gutter while its span runs under the left
  // edge, but leaves with the span's end, so the next label never lands on it.
  const labelX = (start: number, end: number, label: string) =>
    Math.max(start, Math.min(GUTTER, end - label.length * GLYPH_W - LABEL_INSET)) + LABEL_INSET;
  const bandTop = rows.top - STRING_GAP / 2;
  const bandHeight = rows.bottom - rows.top + STRING_GAP;
  const ops: DrawOp[] = [];

  for (const y of rows.stringY) ops.push(line(0, y, width, y, "string"));

  for (const beat of inWindow(song.beats, from, to, (b) => b.t)) {
    if (beat.beat !== 1) continue;
    ops.push(line(x(beat.t), rows.top - 4, x(beat.t), rows.bottom + 4, "bar"));
  }

  for (const passage of hidden) {
    ops.push(rect(x(passage.from), bandTop, x(passage.to) - x(passage.from), bandHeight, "hidden", 0.85));
    if (!passage.chorded) {
      // Centred on the part that is on screen, so it stays readable as a long
      // passage scrolls by.
      const visibleFrom = Math.max(x(passage.from), GUTTER);
      const visibleTo = Math.min(x(passage.to), width);
      if (visibleTo > visibleFrom) {
        const middle = (visibleFrom + visibleTo) / 2;
        ops.push(text(middle, (rows.top + rows.bottom) / 2, UNCLEAR_LABEL, "muted", "label", "center"));
      }
    }
  }

  const notes = song.cursor.window(from, to);
  // A long note may have started in a passage that has scrolled off the left
  // edge, and stays hidden, as on the guitar: read the passages back to the
  // earliest onset in play.
  const since = Math.min(from, notes[0]?.t ?? from);
  const hiddenNotes = since < from ? inWindow(song.hidden, since, to, (p) => p.from, (p) => p.to) : hidden;
  const strummedIds = mode === "strums" ? song.strums.noteIds : null;
  for (const note of notes) {
    const y = rows.stringY[note.string];
    if (y === undefined || isHidden(hiddenNotes, note.t) || strummedIds?.has(note.id)) continue;
    const end = note.t + note.dur;
    const sounding = note.t <= now && now <= end;
    const alpha = (end < now ? PAST_ALPHA : 1) * emphasis(note.confidence);
    ops.push(line(x(note.t), y, x(end), y, sounding ? "accent" : "muted", 3, 0.3 * alpha));
    pushFret(ops, x(note.t), y, String(note.fret), sounding, alpha);
  }

  if (mode === "strums") {
    // Starts and ends both rise along `drawn`, so a window search is enough.
    for (const strum of inWindow(song.strums.drawn, from, to, (s) => s.t, (s) => s.end)) {
      const sounding = strum.t <= now && now <= strum.end;
      const alpha = (strum.end < now ? PAST_ALPHA : 1) * emphasis(strum.confidence);
      for (const place of strum.places) {
        const y = rows.stringY[place.string];
        if (y === undefined) continue;
        if (strum.numbers) {
          pushFret(ops, x(strum.t), y, String(place.fret), sounding, alpha);
        } else {
          const cx = x(strum.t);
          ops.push(
            line(cx - SLASH_HALF, y + SLASH_HALF, cx + SLASH_HALF, y - SLASH_HALF, sounding ? "accent" : "text", 2, alpha),
          );
        }
      }
    }
  }

  if (rows.playingY !== null) {
    for (const span of inWindow(song.strums.playing, from, to, (s) => s.t, (s) => s.t + s.dur)) {
      const start = x(span.t);
      const end = x(span.t + span.dur);
      if (end - start < span.label.length * GLYPH_W) continue;
      ops.push(text(labelX(start, end, span.label), rows.playingY, span.label, "muted", "label"));
    }
  }

  if (rows.chordY !== null) {
    for (const chord of song.chordCursor.window(from, to)) {
      // Over a hidden passage the chord is all there is to read, so it is
      // larger; its own confidence still sets its strength.
      const large = hidden.some((p) => overlaps(chord.t, chord.t + chord.dur, p));
      const left = labelX(x(chord.t), x(chord.t + chord.dur), chord.symbol);
      const font = large ? "chordLarge" : "chord";
      const alpha = emphasis(chord.confidence, CHORD_THRESHOLDS);
      ops.push(text(left, rows.chordY, chord.symbol, "text", font, "left", alpha));
    }
  }

  if (rows.sectionY !== null) {
    for (const section of song.sectionCursor.window(from, to)) {
      const left = labelX(x(section.t), x(section.t + section.dur), section.label);
      ops.push(text(left, rows.sectionY, section.label, "muted", "label"));
    }
  }

  if (song.notes.length === 0) {
    ops.push(text(width / 2, (rows.top + rows.bottom) / 2, EMPTY_MESSAGE, "muted", "message", "center"));
  }

  // The loop goes over the tab, as a selection does. Under it, each fret
  // number's knockout would cut an untinted box out of the band.
  const { a, b } = loop;
  if (a !== null && b !== null) {
    const [lo, hi] = [Math.min(a, b), Math.max(a, b)];
    ops.push(rect(x(lo), 0, (hi - lo) * PX_PER_SEC, height, "loop", 0.15));
  }
  for (const [name, at] of [["A", a], ["B", b]] as const) {
    if (at === null) continue;
    ops.push(line(x(at), 0, x(at), height, "loop", 2));
    ops.push(text(x(at) + 4, PAD, name, "loop", "label"));
  }

  ops.push(rect(0, bandTop, GUTTER, bandHeight, "background"));
  stringLabels(song.tuning).forEach((label, s) => {
    ops.push(text(GUTTER / 2, rows.stringY[s], label, "muted", "label", "center"));
  });

  ops.push(line(playheadX, 0, playheadX, height, "playhead", 2));
  return ops;
}

/** A fret number, with the box that keeps the string from striking through it. */
function pushFret(ops: DrawOp[], cx: number, y: number, fret: string, sounding: boolean, alpha: number): void {
  const knockout = fret.length * GLYPH_W + 4;
  ops.push(rect(cx - knockout / 2, y - 7, knockout, 14, "background"));
  ops.push(text(cx, y, fret, sounding ? "accent" : "text", sounding ? "fretBold" : "fret", "center", alpha));
}

function overlaps(start: number, end: number, passage: Passage): boolean {
  return start < passage.to && end > passage.from;
}

function rect(x: number, y: number, w: number, h: number, paint: Paint, alpha = 1): DrawOp {
  return { kind: "rect", x, y, w, h, paint, alpha };
}

function line(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  paint: Paint,
  width = 1,
  alpha = 1,
): DrawOp {
  return { kind: "line", x1, y1, x2, y2, paint, width, alpha };
}

function text(
  x: number,
  y: number,
  value: string,
  paint: Paint,
  font: Font,
  align: Align = "left",
  alpha = 1,
): DrawOp {
  return { kind: "text", x, y, text: value, paint, font, align, alpha };
}
