# Research 001 — Measuring per-note accuracy and fretboard placement

Branch: `015-eval-per-note` (was `research-evaluation`) · Date: 2026-12-21 · Status: research only, no code changed.

**Verification status (added 2026-12-21).** The dataset, licence and TART/TabCNN
claims were re-read against the papers and dataset pages they cite; sources are
linked inline. Several first-draft claims were wrong and are corrected, mainly
dataset licences and label provenance (see section 6). Claims not re-checked in
that pass are marked **unchecked**: the `mir_eval` behaviour, the calibration and
bootstrap references, Slakh, EGDB's alignment, IDMT-SMT-Guitar and Leduc.

## Overview

**Question.** How do we determine, exactly, how accurately each note is heard
and how accurately it is placed on the fretboard? Should we hand-find tabs and
compare against them?

**Short answers.**

1. The current harness cannot answer the question per note. It matches notes,
   keeps only counts, and throws the pairs away. There is no fret metric, no
   end-to-end "heard and placed correctly" metric, no offset metric and no
   confidence intervals.
2. Placement is the weakest part, not transcription. With perfect pitches the
   mapper gets 66.8% of strings right; the full pipeline gets 58.8% on matched
   notes, against a note F1 of 0.807 (test split, player 05, run 2026-12-10).
3. Hand-found tabs (Ultimate Guitar, Songsterr) are a poor primary ground
   truth. Use them, if at all, as a small local sanity check. Better sources
   exist, listed below.
4. GuitarSet already has string truth from its hexaphonic pickup. The cheapest
   large gain is to keep it and score it properly, then add a second dataset
   and a small recorded set for real-world audio.

**Metrics this research says we can produce** (definitions in section 3):

| Metric | Possible with | Needs |
|---|---|---|
| Note F1, onset only and onset+offset | GuitarSet today | one flag (`offset_ratio`) |
| Strict tab F1 (pitch, onset, string and fret all right) | GuitarSet today | keep matched pairs, add a fret field |
| String/fret accuracy among pitch-matched notes (TDR) | GuitarSet today | same |
| Oracle-pitch placement accuracy, on one denominator | GuitarSet today | align oracle and full denominators |
| Per-note error taxonomy and a per-note log | GuitarSet today | keep pairs, classify |
| Confidence calibration (ECE, Brier, reliability) for note and placement confidence | GuitarSet today | per-note log |
| 95% intervals by resampling tracks | GuitarSet today | per-track scores |
| Electric/DI generalisation | GOAT, Guitar-TECHS | licence check, adapter |
| Robustness to mixes, noise, codecs | synthetic round trip | a private render set |
| Separation loss vs transcription loss | synthetic round trip | same set, stems and mixes |
| Real-song validity, exact placement | recorded or hand-verified set | labour |

No target values are proposed here. Targets should come after the first
per-note baseline run, not before (see section 6).

Not all claims were verified. Where a source was not read, the text says so.

## 1. What the harness does today

Source: read-only audit of `apps/eval/src/guitarvis_eval/`. Facts, with
the inferences marked.

- **Matching.** `mir_eval.transcription.match_notes`, onset ±50 ms, exact MIDI
  pitch, `offset_ratio=None` so offsets are ignored (`metrics.py:125-161`).
  Truth pitch is rounded to an integer MIDI note (`dataset.py:101`).
- **Note F1** is computed on the transcriber's raw output, counts summed over
  all excerpts, so long excerpts weigh more (`runner.py:310`).
- **String accuracy, full mode.** Share of matched pairs with equal string.
  Missed and spurious notes never enter the denominator (`runner.py:341-347`).
- **String accuracy, oracle mode.** Truth onsets and pitches go to the mapper
  with confidence 1.0. The denominator is every truth note
  (`metrics.py:87-103`). The two string numbers therefore use different
  denominators and are not directly comparable.
- **Fret.** Not scored anywhere. `TruthNote` has no fret field
  (`dataset.py:26-31`). Inference: fret is implied by string plus pitch in
  standard tuning, which would be wrong under a capo or alternate tuning.
- **Calibration.** Ten bands of note precision by transcriber confidence
  (`calibration.py`). The mapper's placement confidence is just the
  transcriber's, copied over (`fretboard.py:176-184`), and is not calibrated.
- **Output.** Per-excerpt totals plus `all`, `comp`, `solo`. No per-note data
  survives (`runner.py:249-260`, `results.py:256-265`).

Latest numbers (test split, player 05, 60 excerpts):

| Metric | Value |
|---|---|
| Note P / R / F1 | 0.798 / 0.817 / 0.807 |
| Note F1, comping | 0.772 |
| String accuracy, full, all | 58.8% (4186 of 7113) |
| String accuracy, full, comping | 65.4% |
| Chord accuracy | 33.5% |
| Mapper string accuracy, oracle, all | 66.8% (baseline: lowest fret, 37.7%) |
| Mapper, oracle, comping / solo | 74.0% / 45.5% |

Note precision by confidence band: 20% at 0.3, 45% at 0.4, 72% at 0.5,
83% at 0.6, 92% at 0.7.

### Gaps against the goal

1. No per-note output, so no error attribution.
2. No end-to-end placement metric (heard and placed right).
3. No fret metric.
4. No offset or duration metric; one fixed tolerance; sub-semitone detail lost.
5. Placement confidence is uncalibrated.
6. Test set is one player (`TEST_PLAYERS = {"05"}`), only the mono mic channel
   is used, and there are no confidence intervals. Inference: differences of a
   few tenths of a point between runs cannot be called real.
7. No breakdown by technique, string, fret region, polyphony or pitch range.
8. No external validation on real mixed songs.

## 2. Ground truth: what to compare against

### Datasets

| Dataset | What it is | Labels | Licence / access | Caveats |
|---|---|---|---|---|
| [GuitarSet](https://archives.ismir.net/ismir2018/paper/000188.pdf) | 360 excerpts of about 30 s, six players who each play the same 30 lead sheets, hexaphonic pickup plus a mic | per-string pitch; **fret is derived** from pitch and an assumed known tuning (§5.2.1); capo is not mentioned | in use; CC BY 4.0 on [Zenodo](https://zenodo.org/records/1492449) | small, clean, solo/comp acoustic only |
| [GOAT](https://arxiv.org/abs/2509.22655) (ISMIR 2025) | 5.9 h real DI electric; 29.5 h = 5 × 5.9 h through five amp configurations | Guitar Pro tab, text tokens, tunings, techniques | **[Zenodo](https://zenodo.org/records/15690894): CC BY-NC 4.0**, files restricted behind a request form, 25.1 TB; the "CC BY 4.0" on the arXiv page covers the paper only | non-commercial. Tabs: creators' DAW covers plus community tabs (linked to Songsterr), recorded as written |
| [Guitar-TECHS](https://arxiv.org/abs/2501.03720) (ICASSP 2025) | electric, three players, 05:12:02 | six per-string MIDI tracks (Fishman Triple Play); **no explicit fret or tab labels**, so fret must be derived | CC BY 4.0 ([Zenodo](https://zenodo.org/records/14963133)) | mostly techniques, scales, chords |
| [GAPS](https://arxiv.org/abs/2408.08653) | 14 h classical nylon, 205 performers, audio via YouTube links | note-level MIDI; fret from MusicXML tablature presumed crowdsourced and partly algorithmic | **no dataset licence found**; the CC BY-NC-SA on the arXiv page covers the paper | authors "have not verified" that the tabs match performers' choices, so fret labels are not measured fretting |
| [EGDB](https://arxiv.org/abs/2202.09907) | 118 min electric; DI plus five amplifiers rendered through Guitar Rig 5 | MIDI, per-string via hexaphonic pickup | **no dataset licence found**; shared via a Google Drive link | alignment subset claim **unchecked** |
| IDMT-SMT-Guitar | ~340 min (**unchecked**) | tab and string labels (**unchecked**) | **unchecked** | not checked |
| [SynthTab](https://arxiv.org/abs/2309.09085) | rendered from DadaGP: paper says ~13,113 h, 20,715 tracks, 23 timbres; the project website says ~6,700 h and 15,211 tracks | string/fret, per-string stems | CC BY-NC 4.0 ([README](https://github.com/yongyizang/SynthTab)) | synthetic; training and robustness only |
| [DadaGP](https://arxiv.org/abs/2107.14653) | 26,181 Guitar Pro songs, 739 genres | symbolic tab | access by request for research; **no dataset licence stated**, code MIT ([repo](https://github.com/dada-bots/dadaGP)); the paper says its files come from Ultimate Guitar's catalogue of user-submitted files and asks, without answering, whether training on copyrighted music is wrong | uneven human fingerings |
| Leduc | ~240 min (**unchecked**) | MIDI only (**unchecked**) | **unchecked** | no strings |

Fret labels in these sources are derived, or inherited from tabs, in every
case except GuitarSet's per-string pitch. None records the fret directly.

### Should we hand-find tabs and compare?

Only as a secondary check, never as the headline number.

- **Many fingerings per pitch set.** A tab is one valid choice, not the unique
  truth. A string/fret mismatch against a tab may still be a correct, playable
  answer. One reported result ([TART](https://arxiv.org/abs/2510.02597),
  Table 6, checked in the PDF): pitch accuracy 94.9% but tab accuracy 42.1% on
  the DadaGP acoustic subset. The paper gives no baselines, so it shows the gap
  between pitch and placement, not how good 42.1% is.
- **No timing.** Tabs have no seconds. Aligning to audio (DTW or forced
  alignment) adds its own error. GOAT's authors say they
  [hand-checked each song and fine-aligned the MIDI](https://arxiv.org/abs/2509.22655)
  (alignment method follows GAPS) rather than trust automatic alignment
  (as reported in the first draft; not re-read in the second pass). Align on pitch
  first, then compare string and fret, and hand-review anything the aligner
  drops.
- **Unknown quality.** No rigorous measurement of error rates in
  user-submitted tabs was found. A WPI thesis comparing Ultimate Guitar and
  Songsterr exists but was not opened.
- **Copyright.** Scraping and redistributing tabs is risky; publishers have
  treated user tabs as infringing. Check the terms of service. Keep any such
  tabs out of the repo and out of released data; commit only derived metrics.
  This is not legal advice.

**Better than hand-found tabs:** record players performing a chosen tab. Audio
and tab then agree by construction, with no alignment problem. GOAT's authors
did part of this.

## 3. Proposed metric suite

All headline metrics are computed per track first, then summarised (mean,
median, IQR) with a 95% interval from resampling **tracks**, not notes (notes
within a track are correlated). Compare two runs with a paired bootstrap on
per-track differences. These are standard statistics, not
transcription-specific sources.

**Headline**

1. Note F1, onset only (±50 ms, 50 cents) — what we have.
2. Note F1, onset and offset (mir_eval default: offset within
   max(50 ms, 0.2 × duration)).
3. **Strict tab F1.** A note counts only if it matches on onset and pitch
   *and* string and fret are equal to the truth. This is the closest to the
   goal "heard and placed correctly".
4. **TDR** (string/fret accuracy among pitch-matched notes). Defined as "how
   often a correctly-identified pitch gets assigned to the correct fret and
   string" ([Pedroza et al. 2024](https://arxiv.org/abs/2405.14679) §2.4), and
   in the original TabCNN paper as correct string-fret combinations divided by
   correctly identified pitches, **frame-level**
   ([Wiggins & Kim 2019](https://archives.ismir.net/ismir2019/paper/000033.pdf)
   §4.3.4). Noise2Fret computes it at note level
   ([arXiv 2608.30854](https://arxiv.org/abs/2608.30854) §3.5). Our full-mode
   string accuracy over matched notes is the closest analogue.
5. **Oracle-pitch placement accuracy**, on the same denominator as 3 and 4, so
   the mapper in isolation is comparable with the full pipeline.

**Diagnostics**

6. Frame-level multipitch P/R/F and chroma accuracy (`mir_eval.multipitch`,
   not fetched).
7. **Error taxonomy** per note, in this priority order: correct; wrong
   placement (same pitch, different string/fret; sub-bucket by distance);
   timing error (beyond 50 ms, within ~250 ms, signed); duration error;
   octave error (±12, also ±7 and ±19 for harmonics); other pitch error;
   missed; extra (split by "ghost near a real note" and "isolated").
   Written as a per-note JSON-lines log, so a note can be inspected.
8. Placement distance: |Δfret|, string distance, same-hand-box rate.
9. Playability: mean transition cost and the rate of impossible shapes. The
   [Fretting-Transformer](https://arxiv.org/abs/2506.14223) paper reports a
   difficulty score (adapted from a Radicioni–Lombardo transition cost, per the
   first-draft summary; the formula itself was not re-checked).
10. **Calibration**, for note confidence and separately for placement
    confidence: reliability diagram with bin counts, ECE (10–15 bins), MCE,
    Brier score, and a precision-versus-coverage curve. Fix with isotonic
    regression or temperature scaling fit on held-out songs, evaluated on
    another split.

**Ambiguity handling (proposal, not a published standard).** Report pitch-only,
strict, and *equivalent-fingering* scores side by side, where equivalent means
same pitch, a valid alternative position. Mark the equivalent score
experimental. It measures style match, not correctness.

**Slices.** Per player (6), per style (comp/solo), per string, fret region,
polyphony, and pitch range. GuitarSet's `name` field carries tempo, key and
progression and is not parsed today.

## 4. Methods for real-world accuracy

Ranked by value for cost.

1. **Synthetic round trip with controlled degradations.** Render 50–100 Guitar
   Pro or MIDI tabs through sample libraries and amp sims, then degrade one
   factor at a time: backing-stem mix at several SNRs, noise, extra
   distortion, MP3/AAC at 128 kbps or lower, loudness normalisation near
   -14 LUFS. Labels are exact because the tab is the source. Shows relative
   sensitivity and regressions. Cannot show realism: absolute numbers will be
   optimistic. Do not train and test on the same renderer.
2. **Separation versus transcription split.** From the same renders, transcribe
   the clean stem, the separated stem, and the mix. The first gap is the
   separation loss; the rest is transcription loss. Slakh2100 offers this too
   but its guitars are sampled and it has no string/fret labels, so own
   renders are better.
3. **Small human-verified set of real songs.** The only method that measures
   validity on real audio. Resample by song. Sample-size arithmetic (the
   research agent's estimate, not from a source): with a per-song F1 SD of
   0.12–0.15, ±5 points needs ~25–35 songs and ±3 points ~60–100. Measure the
   real SD on the first 10 songs first. Correcting the model's output is
   faster than transcribing from scratch but anchors the annotator toward its
   mistakes; do a blind pass on a subset. Double-annotate at least 20% to
   measure how often two humans disagree on fingering. That disagreement is a
   ceiling for the strict string/fret metric. No published figure was found.
4. **Analysis by synthesis.** Render the predicted tab and compare to the input
   with chroma or log-spectrogram distance. Needs no labels, so it could run
   per job as a quality signal. It cannot see wrong string/fret, since pitch
   sounds the same, and no published use as an accuracy metric was found.
   Calibrate against methods 1 and 3 before trusting it.
5. **New hardware or video capture.** A per-string MIDI pickup (Guitar-TECHS
   used a Fishman Triple Play; cost is the agent's unresearched estimate, a few
   hundred USD) gives true placement on a chosen guitar. Fretting-hand video
   has no existing dataset with per-frame fingering labels. Last priority.

Listening A/B and play-along studies measure usability and perceived
correctness, not note accuracy. Useful qualitatively with a handful of
players.

## 5. Recommended order

1. **Per-note log and strict tab F1 on GuitarSet.** Keep the pairs, add a fret
   field to the truth, unify denominators, add the taxonomy and bootstrap
   intervals. No new data needed; this is the largest gain for the least cost.
2. **Calibration of placement confidence**, from the same log. Re-check the
   client's `HIDE` and `FULL` thresholds against it.
3. **Confirm licences, then add GOAT and Guitar-TECHS** as held-out electric/DI
   sets. Add GAPS only if its fret labels prove measured.
4. **Synthetic degradation set** (private, not committed), including the
   stem/mix split.
5. **Recorded set of real songs**, played from chosen tabs, double-annotated
   in part.
6. Human-found tabs only for a local, un-redistributed sanity check.

Constraint: evaluation stays measured, never gated (ADR 0004). None of the
above touches `make check`. Any change to `tabdoc.py` follows the tab-document
rules; adding a fret field to the *eval* truth does not.

## 6. Open questions and unverified claims

- Still open: licences for EGDB, GAPS (data), IDMT-SMT-Guitar and Leduc; DadaGP
  has no dataset licence. **Resolved:** GOAT's data is CC BY-NC 4.0, not CC BY
  4.0; Guitar-TECHS has no fret labels; GAPS fret labels come from
  crowdsourced tablature, not measured fretting.
- Riley et al. 2024 ([arXiv 2402.15258](https://arxiv.org/abs/2402.15258))
  reports note-onset F1 only (e.g. 87.3 zero-shot on GuitarSet), no tablature
  numbers. Chen et al. 2022's tablature metrics and Zang et al. 2024–25 are
  unchecked.
- TDR's definition is now sourced (section 3, item 4). The 94.9% / 42.1% TART
  figure is verified against the PDF.
- Whether GuitarSet's capo excerpts break "fret = f(string, pitch)".
  Check before deriving truth fret.
- The diffusion-based tab paper is [Noise2Fret, arXiv 2608.30854](https://arxiv.org/abs/2608.30854)
  (Simionato & Bigo, 31 Aug 2026); its ID resolves.
- Sample-size and hardware-cost figures are estimates.
- Targets for each metric: set after the step 1 baseline exists.
- Do the two string-accuracy numbers (58.8% full, 66.8% oracle) stay
  comparable once denominators are unified? Unknown until measured.

## Sources

- https://mir-eval.readthedocs.io/stable/api/transcription.html
- https://zenodo.org/records/15690894 (GOAT data record, licence) · https://arxiv.org/html/2509.22655v1 (GOAT) · https://arxiv.org/html/2408.08653v2 (GAPS)
- https://arxiv.org/abs/2309.09085 and https://github.com/yongyizang/SynthTab
- https://arxiv.org/abs/2501.03720 · https://zenodo.org/records/14963133
- https://arxiv.org/html/2510.02597v1 (TART) · https://arxiv.org/html/2506.14223v1 (Fretting-Transformer)
- https://arxiv.org/pdf/2405.14679 (TabCNN reproduction) · https://arxiv.org/abs/2402.15258 (Riley et al.)
- https://arxiv.org/pdf/2202.09907.pdf (Chen et al., EGDB) · https://archives.ismir.net/ismir2019/paper/000033.pdf (TabCNN) · https://arxiv.org/abs/2608.30854 (Noise2Fret)
- https://proceedings.mlr.press/v70/guo17a.html (calibration) · https://arxiv.org/pdf/2106.07998
- https://arxiv.org/abs/1909.08494 (Slakh) · https://arxiv.org/abs/2107.14653 (DadaGP)
- https://ismir2018.ismir.net/doc/pdfs/188_Paper.pdf (GuitarSet) · https://zenodo.org/records/1492449
- https://help.ultimate-guitar.com/en/articles/6735517 · https://www.ultimate-guitar.com/about/dmca.htm
