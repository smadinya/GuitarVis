/* GENERATED FILE — do not edit.
 * Source: schema/tab-document.schema.json (from packages/core tabdoc.py).
 * Regenerate with `make schema`.
 */

export type Technique = "bend" | "slide" | "hammer" | "pull" | "mute" | "harmonic";

export interface TabDocument {
  chords?: Chord[];
  instrument: Instrument;
  notes?: Note[];
  schema_version?: number;
  sections?: Section[];
  source: Source;
  /**
   * Passages to read as strums. Everything else is picked.
   */
  strummed?: StrummedPassage[];
  timing: Timing;
  /**
   * Quality degradation the client must surface. A tab the user cannot tell is degraded is worse than one labelled as such.
   */
  warnings?: string[];
}
export interface Chord {
  confidence: number;
  dur: number;
  symbol: string;
  t: number;
}
export interface Instrument {
  capo?: number;
  string_count?: number;
  /**
   * Scientific pitch names, low string first.
   */
  tuning?: string[];
}
export interface Note {
  confidence: number;
  dur: number;
  fret: number;
  id: string;
  /**
   * How loud the note is, relative to the song's loud notes. Not confidence.
   */
  loudness?: number | null;
  midi: number;
  /**
   * 0 is the lowest string.
   */
  string: number;
  /**
   * Onset in seconds. Authoritative.
   */
  t: number;
  technique?: Technique | null;
}
export interface Section {
  dur: number;
  label: string;
  t: number;
}
export interface Source {
  audio_url: string;
  duration_sec: number;
  title: string;
}
export interface StrummedPassage {
  dur: number;
  shapes: Shape[];
  t: number;
}
export interface Shape {
  dur: number;
  /**
   * One per string, lowest first. null is not played.
   */
  frets: (number | null)[];
  strums: Strum[];
  t: number;
}
export interface Strum {
  /**
   * @minItems 1
   */
  note_ids: [string, ...string[]];
  t: number;
}
export interface Timing {
  beats?: Beat[];
  tempo_bpm_avg?: number | null;
  time_signature?: string | null;
}
export interface Beat {
  bar: number;
  beat: number;
  t: number;
}
