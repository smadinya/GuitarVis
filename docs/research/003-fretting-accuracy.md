# Research 003 — Improving fretting accuracy

Branch: `research-fretting-accuracy` · Date: 2026-12-21 · Research only, no code changed.
Companion notes (on PR #65, not yet on `main`): `001-evaluation-accuracy.md`,
`002-evaluation-next-steps.md`, and the spec `015-eval-per-note`.

## Overview

**Question.** How do we raise the accuracy of stage 4, the choice of string and
fret for each note: better models, better use of what we already compute,
training our own model, or an LLM?

**Where we are** (oracle pitches, test split, player 05, run 2026-12-10):
string accuracy 66.8% overall, 74.0% in comping, 45.5% in solos, against
37.7% for a lowest-fret baseline. With transcribed pitches the string figure
over matched notes is 58.8%. The mapper is a global Viterbi over voicings that
sees pitch, onset, duration and confidence, never audio.

**Short answers.**

1. **The ceiling for a pitch-only mapper is close.** The repository's own
   analysis (`docs/specs/010-tab-accuracy/research.md`) puts the pitch-only
   ceiling at roughly 75% in comping and 50–53% in solos with transcribed
   notes. Solo errors are mostly a valid position the player did not choose;
   pitch alone cannot say which. More tuning of the same kind buys points, not
   tens of points.
2. **Audio is the only evidence that can break that ceiling**, and the
   literature says it carries real string information. Published audio-to-tab
   models report much higher placement scores than ours, but on different
   metrics, so the gap cannot be read until the same test is run through our
   harness (section 5, experiment 0).
3. **A learned symbolic model is plausible but unproven for our metric.** On
   noisy human tabs, small trained models beat lowest-fret and A* by about
   10–15 points. On GuitarSet, scored against what was actually played, nobody
   has published the comparison.
4. **An LLM is not worth building as the assigner.** No published evidence
   exists that one beats a tuned dynamic program here. The one role with a
   case is reranking candidate paths, and that is last in line.
5. **The cheapest first moves need no new model**: learn the cost weights from
   GuitarSet, extend the untested parts of the sweep, and decode several
   candidate paths.

**What can be met.** No target is promised. These are the ranges the research
supports, with their source, to be replaced by measurements:

| Lever | Plausible gain on oracle string accuracy | Basis |
|---|---|---|
| Learn or auto-tune `MapperCosts` | a few points | agent estimate; `gap_weight` already sits at the top of its tried grid, `move_weight` was never swept |
| Chord-shape and position priors | comp mostly | idea-level; one unverified student report of +5 F1 |
| Symbolic model trained on DadaGP, tuned on GuitarSet | 72–78% overall (estimate) | analogy to Leduc/Riley-split results, +10–15 points over rule-based tools there; licence blocks DadaGP |
| Audio string evidence as a Viterbi cost | a third to half of same-pitch errors (guess), less on separated or mp3 input | inference from 82–90% isolated-note classifiers; no measurement on separated audio |
| LLM as assigner | none expected | no evidence |

None of these numbers is a measured result for this codebase.

## 1. What is already known and tried

From the mapper audit (`stages/fretboard.py`, specs 004 and 010):

- **Algorithm.** One Viterbi pass over the song. Voicings are notes within
  50 ms; each voicing enumerates one-note-per-string fingerings and keeps the
  50 cheapest. State is (fingering, hand fret). Costs: span 0.5/fret, gap 0.6
  per unused string in a chord of three or more, move 1.0/fret, open-string
  reach 0.2, ring 2.0. Hard limits: fret 20, span 4, three fingers beyond the
  barre, one note per string.
- **Inputs.** Pitch, onset, duration, confidence. Confidence only decides
  which note to drop when a voicing is unplayable. No audio, no timbre.
- **Where it fails** (oracle mode; per-genre numbers are the audit agent's own
  aggregation of the results JSON): comping ranges from 91.7%
  (singer-songwriter) to 47.4% (bossa nova), solos from 56.9%
  (singer-songwriter) to 30.3% (funk). Of solo misses, 52% land one string
  lower and 27% one string higher.
- **Already rejected** (spec 010): a height cost and open-string bonus (pulled
  everything to the nut); a hard ban on reusing a ringing string (−8 points on
  transcribed solos); a wider voicing window; ghost removal inside the mapper;
  octave-below rules; a learned fingering model, under ADR 0003.
- **Open leads.** Sweep `move_weight` (never swept); extend `gap_weight` past
  its grid's top; the free-landing fix for #27 (flips four pinned tie tests);
  the `ring_weight=0` check for #25; hear-the-string audio evidence, ranked
  first in `future.md`; chord-shape priors; minimising the worst jump
  (Hori & Sagayama 2016).

**Constraints on any change.**

- **ADR 0003** keeps stage 4 deterministic code, not a learned model. A learned
  or audio-driven mapper needs a new ADR that supersedes it.
- **Audio does not reach stage 4.** The contract is
  `assign(notes, tuning)`, and the stem is used only afterwards for loudness.
  `future.md` lists three ways in: an optional evidence argument, a new stage
  between 2 and 4 that annotates notes with string likelihoods, or a guitar
  transcriber that returns likelihoods with pitches. Pipeline rules (no stage
  imports another; stage 2 returns pitches) constrain all three.
- **Invariant 1** (`pitch_of(string, fret, tuning) == note.midi`) must hold on
  output. A learned model that predicts only the string, or a validate-and-
  fallback wrapper, keeps it.
- **Determinism and reproducible evaluation.** Any model in the worker must be
  seeded or cached. `apps/api` must not import ML libraries.
- **`CACHE_VERSION`** must be bumped when stage output changes (nothing
  enforces it).

## 2. The levers

### A. Learn the costs we already have (smallest step)

Treat `MapperCosts` as a linear model over features (span, jump, open-string,
string change, ring, gap) and fit the weights to GuitarSet's hexaphonic truth.
Options: CMA-ES or Bayesian search over the existing `make sweep` (needs no
gradients, optimises string accuracy directly); structured perceptron or
max-margin learning with the Viterbi as the decoder (the piano-fingering
recipe of Nakamura 2019 transfers; guitar result untested). Few weights, so
3 hours of data is enough in principle.

- **Risks.** Overfitting GuitarSet's style; the pinned tests that fixed the
  current weights (the docs report that two higher-scoring settings failed
  them). Split by player, keep comp and solo separate, and decide in advance
  whether pinned tests may be re-pinned.
- **Value beyond the points.** If tuned costs plateau near 70%, the cost
  *form* is the limit, which justifies richer models. If they climb, a
  learned model was not needed yet.

### B. Richer structure inside the Viterbi

From the algorithmic review. Cost-to-build S/M/L; most are idea-level, not
measured on this codebase.

| Idea | Targets | Cost |
|---|---|---|
| Hand-position "box" states (Hori's form states) | solos | M |
| Chord-shape states or priors from open/barre shapes and the pipeline's own chord estimate, as a soft prior weighted by chord confidence | comping | M |
| Phrase-repetition consistency (finger repeated riffs the same way) | riffs, solos | M |
| Tempo-aware movement cost | fast lead lines | S |
| Style prior (open/low position for rhythm, in-position for lead), switched by the existing comp/solo signal | repeated pitches | S |
| Key/scale position priors (pentatonic boxes) | rock and blues solos | S–M |
| Capo hypothesis: decode under capo 0–7, keep the cheapest path | capo songs | S–M |
| N-best (list-Viterbi) decoding | measures ambiguity; enables reranking and an "alternate fingering" UI | S |
| Joint decoding with the transcriber's alternative pitches | pitch and string decided together | L; touches the document contract |

N-best decoding does not raise accuracy by itself. It tells us **which notes
are ambiguous**, which is the input to every later idea (audio evidence only
where it matters; an LLM only on close calls; a confidence for placement).

### C. Audio as evidence for the string

Published evidence (abstracts and snippets only; several PDFs would not parse):

| Source | Result | Conditions |
|---|---|---|
| Abeßer (Fraunhofer IDMT) | F 0.90 electric guitar, 0.93 bass; human listeners 0.16 and 0.26 | isolated notes, spectral envelope + SVM |
| Kehling et al., DAFx 2014 | 82% string-number accuracy inside a tab pipeline | IDMT-SMT-Guitar, electric, polyphonic, not mixed |
| Fretiq (2026 preprint) | 97.3% shuffled split; 86.5% held-out session; 87.8% free play | monophonic electric; the shuffled split overstates by about 10 points |
| Barbancho et al., TASLP 2012 | inharmonicity-based string/fret estimation | accuracy not found |
| TabCNN reproduction (DAFx 2024) | TDR 0.899 on GuitarSet, 0.695 on amp-recorded electric; 0.755–0.819 with amp augmentation | six-fold CV |

- **Same-pitch cases are the point.** Fretiq's "comparison training" (record the
  same pitch on adjacent strings in alternation) gained 25.8 points on a
  held-out session. That is the case the mapper cannot decide from pitch.
- **Robustness is unmeasured.** No published figure covers source separation,
  mp3 at 128 kbps or distortion. The agent's inference: spectral-envelope or
  MFCC cues should survive better than inharmonicity, whose high partials
  mp3, Demucs and distortion all damage. The EGSet12 drop suggests 10–25 TDR
  points lost across timbre domains without augmentation.
- **A per-string classifier doubts itself.** One report of 91.5% on
  IDMT-SMT-Guitar warned the classifier may be guessing from pitch.
  Always evaluate **within the same pitch**.
- **Fusion design (recommended, not published for our setup).** Per-note
  P(string | audio) becomes an emission cost in the existing Viterbi, with
  playability transitions unchanged, calibrated, and down-weighted when the
  source is separated or compressed. This keeps the invariant, keeps
  determinism, and degrades to today's behaviour when the evidence is absent.
  It needs the contract change in section 1, hence a new ADR.
- **Training data.** GuitarSet's hexaphonic channels give per-string audio and
  labels; the mic channel gives realistic input. Hold out by player.

### D. Learned symbolic models (pitches in, strings out)

| Model | Input → output | Reported result | Code / weights | Fit |
|---|---|---|---|---|
| **Fretting-Transformer** (Hamberger et al., arXiv 2506.14223, ICMC 2025) | MIDI → string+fret tokens; T5-style, d_model 128, 3 layers; 20-note chunks; trained from scratch on DadaGP (~5%), GuitarToday, Leduc | Tab accuracy vs one human tab: Leduc 72.2% (lowest-fret 58.1%, A* 62.6%); DadaGP 81.6% (79.2%); GuitarToday 98.4% (98.3%) | none found | tiny, CPU-plausible |
| **MIDI-to-Tab** (Edwards et al., arXiv 2408.05024) | MIDI → string only (fret follows from pitch, so invariant 1 holds structurally); BART-style, 6 layers, hidden 384 | agreement 73.6% vs MuseScore 62.5%, Guitar Pro 8 62.3%, TuxGuitar 55.4%; 15-guitarist playability 6.0 vs 7.5 for the truth and ~4.7 for the tools; 9 test pieces | none found | CPU-plausible; standard tuning only |
| **Kaliakatsos-Papakostas et al.** (arXiv 2510.10619) | per-frame string/fret probabilities, then a playability search | 55–62% exact-plus-partial; no external baseline | code on GitHub (licence not checked) | the "learned emission plus search" shape we would want, weakly validated |
| **TART** (arXiv 2510.02597) | audio → MIDI → technique → string/fret (T5-style) → LSTM | pitch 94.9% but tab 42.1% on DadaGP acoustic; note F1 0.838 on GuitarSet | none found | not usable as is |

What the evidence says:

- **The gap is real on messy data and small on clean data.** The learned
  advantage is large on Leduc (+14 over lowest-fret) and small on DadaGP and
  GuitarToday, where lowest-fret is already high.
- **Pretrained language models did not help.** A pretrained t5-small ended
  about 4 points below the small from-scratch model.
- **Learned models break pitch, and are repaired.** Fretting-Transformer's raw
  pitch accuracy was 97.2%; overlap correction gave 99.9%, and a neighbour
  search with a fallback reached 100%. Predicting only the string, as
  MIDI-to-Tab does, avoids the problem.
- **They match tabs, not playability.** The Fretting-Transformer's difficulty
  score is *worse* than A*'s on Leduc, and MIDI-to-Tab still emitted chords
  spanning 12 frets. A playability constraint (our Viterbi) still has to sit on
  top.
- **Metric mismatch with us.** These numbers are agreement with one published
  tab. Ours is agreement with the string the player actually used, a stronger
  target. Models trained on tabs learn typical tab choices, not a player's.

### E. Audio-to-tab models, as a benchmark or a second opinion

| Model | Result | Notes |
|---|---|---|
| **Noise2Fret** (Simionato & Bigo; arXiv 2608.30854; MIT code at RiccardoVib/Noise2Fret) | tab F1 0.845 GuitarSet (FretNet 0.727, TabCNN 0.717), 0.795 on GOAT; TDR 0.988 and 0.993 | diffusion, ~15M parameters and ~341M FLOPs per pass (text garbled; verify), real-time factor 0.67 on an RTX 3090; CPU speed unmeasured; weights not confirmed |
| **TabCNN** (Wiggins & Kim 2019) | tab F1 0.717 (as re-measured by Noise2Fret), TDR ~0.90 in another reproduction | ~834k parameters; CC BY 4.0 weights on Zenodo per `future.md`; trained on GuitarSet |
| **FretNet** | tab F1 0.727 | continuous-pitch variant |

**The headline conflict to resolve.** Audio-to-tab models report TDR of
0.90–0.99: of the pitches they detect, nearly all get the right string. Our
pitch-only mapper gets 66.8% with perfect pitches. Three explanations, all
possible at once: (1) audio genuinely resolves same-pitch ambiguity, which is
the hypothesis behind lever C; (2) TDR is a frame-level measure over
detected pitches and is not our note-level string accuracy (the repo's docs
already warn that only trends compare); (3) the cross-validation folds may
overlap what we call the test player, or leak across excerpts of the same
piece. The study did not establish which.

**Concretely:** run a released audio-to-tab model on our player 05 mic audio
and score its string choices with our harness, using truth notes (oracle
alignment) and its own detections. That single experiment tells us how much of
the 66.8% to 90% gap is audio, and how much is the metric. It also needs no
change to the pipeline.

### F. LLMs

- **Evidence.** None found for GPT-, Claude- or Gemini-class models assigning
  strings and frets. The adjacent music studies (GPT-4 misreading ABC notes;
  ABC-Eval) are older and about reasoning, not tabs. Published wins are from
  small trained sequence models.
- **As the assigner: not recommended.** Chunking 1–5k notes loses consistency
  between chunks; output is non-deterministic unless pinned and cached; the
  invariant needs validation on every note; cost is roughly cents to a couple
  of dollars and tens of seconds to minutes per song (agent estimate, no
  prices checked). All of it for a task whose structure suits a dynamic
  program.
- **As a reranker over n-best paths: the only credible role.** Windows of 8–16
  notes, three to five valid candidates, answer by index. The invariant holds
  by construction. Restrict to windows where the top two path costs are close.
  Untested; it would be an A/B in the eval harness against the plain Viterbi
  pick and against a cheap learned reranker (perceptron or boosted trees on
  span, stretch, barre and consistency features).
- **As a judge of playability:** known biases (position, verbosity, version
  drift) and weak sensitivity to finger span. Deterministic metrics (span,
  shift) and GuitarSet agreement are better. At most a secondary, pinned,
  human-calibrated signal.
- **As a song-level prior** (chord names, key): do the same thing
  deterministically with chord recognition and a voicing table. Asking an LLM
  to recall the "real" tab is memorisation and carries licensing problems.
- **Operational.** Calls belong in the worker, never `apps/api`. Only notes,
  timings and chords would be sent, never audio, but that is derived from user
  uploads and needs disclosure and opt-in, or a self-hosted open model.
  Reproducible evaluation needs cached responses keyed by (model id, prompt
  hash).

## 3. Training our own model

**Data.**

| Source | Use | Catch |
|---|---|---|
| GuitarSet (~3 h, hexaphonic) | the only clean fretting truth; fine-tune and test | too small to train from scratch; 6 players |
| DadaGP (26,181 Guitar Pro songs, rock-heavy) | symbolic pretraining; matches uploaded music better than GuitarSet | access by request; **no dataset licence stated**; songs are copyrighted transcriptions; weights trained on it carry unresolved commercial risk |
| GOAT (5.9 h real DI electric with tab) | licence-clean real audio plus tab; second test set | metadata says CC BY 4.0 but its own access terms say research-only on request: **contradictory, resolve before use**; tab source unchecked |
| SynthTab (~13,000 h rendered) | pretraining the audio side | CC BY-NC: non-commercial |
| Guitar-TECHS | second test set | per-note string/fret labels unverified |

**Label bias.** A tab is one valid fingering, not the truth. In the
MIDI-to-Tab study, a plausible output agreed with the reference on 16.7% of
notes, and errors cascade after an early disagreement. Report an
"alternative but playable" score next to exact agreement.

**Model families, small enough for CPU inference** (under ~10M parameters for
the sequence models):

1. A BiLSTM or small transformer predicting the string per note, used as an
   emission cost in our Viterbi (keeps playability and the invariant).
2. The MIDI-to-Tab recipe: pretrain on DadaGP, fine-tune on GuitarSet by player.
3. Learned cost weights (lever A) as the linear special case.

**Cost** (estimates, not sourced): a 20–50M-parameter sequence model on DadaGP
is roughly 5–30 GPU-hours on one consumer or A10-class GPU, tens of dollars;
the real cost is data preparation, about 2–5 days (parse with PyGuitarPro, keep
standard-tuned six-string guitar, dedupe, convert to onset-pitch-string
sequences, add transposition, tempo jitter and **pitch errors that mimic the
transcriber**, because production input is predicted, not oracle, notes).

**Leakage control.** Split GuitarSet by player; deduplicate DadaGP against
GuitarSet titles; keep the test player out of every tuning loop including
hyperparameter search; consider leave-one-player-out for intervals.

**Risks.** Overfitting 3 h; acoustic-to-distorted-electric shift; the
transcriber's pitch errors differing from oracle pitches; DadaGP tab
conventions (drop tunings, power chords). Report oracle and transcribed-pitch
results separately.

## 4. Options, ranked

Ranked by expected gain per effort and by how much each tells us for the next
decision. Gains are not measured.

| # | Option | Effort | Needs | Decision it unlocks |
|---|---|---|---|---|
| 0 | Score a released audio-to-tab model (and TabCNN) on player 05 with our harness | days | per-note evaluation (spec 015) helps; weights and code access | whether audio is the headroom, or the metric is |
| 1 | Learn or auto-tune `MapperCosts`; sweep `move_weight`; extend `gap_weight` | days | none | how much the cost *form* is limiting |
| 2 | List-Viterbi n-best and a per-note ambiguity measure | days | none | where audio or a reranker would help |
| 3 | Chord-shape priors; hand-position boxes; repetition consistency | 1–2 weeks each | chord estimate exists | comping and solo structure |
| 4 | Audio string evidence as a Viterbi cost (needs a new ADR and a contract change) | weeks | #0 result; labelled data | the largest potential gain |
| 5 | Small learned string-emission model (symbolic) fused with Viterbi | 1–2 weeks plus data prep | data licence decision | whether learned beats tuned on our metric |
| 6 | Pretrain on DadaGP, fine-tune on GuitarSet | weeks | DadaGP licence cleared | upper bound of symbolic learning |
| 7 | LLM reranker on ambiguous windows | days to build, then an A/B | #2; cached, pinned model | whether the LLM adds anything over #1–#3 |
| 8 | LLM as assigner or judge | not recommended | | |

Suggested order: **0 and 2 first** (both cheap, and they say where to spend
effort), then 1, then 3. Choose between 4 and 5 using #0, and do 6 only if the
licence question resolves. #7 only after #2 shows enough close calls.

## 5. Experiments with decision gates

Each is measured on the `dev` split first, committed on `test` once. Each
needs the per-note records from spec 015 to read results by class.

| Experiment | Done when | Gate |
|---|---|---|
| 0. Audio-to-tab model on player 05, our harness | its string accuracy on truth notes and on its own detections, per style | if far above 66.8% on the same notes: do #4. If near it: the gap was the metric |
| 1. Weight search by CMA-ES, player-split | a table of tuned vs current on comp and solo | if gain under ~2 points, stop; the form is the limit |
| 2. N-best | share of notes whose top-2 path costs are within a margin | decides how much a reranker or audio term can touch |
| 3. Oracle ceiling with audio | string accuracy when the true string is revealed for the ambiguous notes only | an upper bound for lever C, free of classifier quality |
| 4. Per-note string classifier on isolated onsets, session-held-out, within-pitch | accuracy on same-pitch pairs, before and after simulated mp3 and separation | the single number that decides whether audio survives our pipeline |

Experiment 3 and 4 together bound lever C from above and from below without
building the fusion.

## 6. Prerequisites and interactions

- **Evaluation first.** Spec 015 gives the per-note record, strict tab F1, and
  intervals. Without them, most gains here (2–3 points) cannot be told from
  noise on a one-player test split.
- **A non-GuitarSet test set** (issue #40) matters more here than anywhere:
  tuned costs and trained models both fit GuitarSet's acoustic style. Claims
  about uploaded rock and distorted electric need GOAT, Guitar-TECHS or a
  recorded set.
- **Decisions needed from the team:** whether stage 4 may stop being
  deterministic code (ADR 0003); whether audio may reach it, and by which of
  the three routes; the DadaGP data position; whether any model may ship under
  CC BY-NC data.

## 7. Unverified and conflicting

- Whether Fretting-Transformer, MIDI-to-Tab or TART release code or weights
  (none found; may exist).
- Noise2Fret: parameter count (text garbled), shipped weights, CPU latency,
  and whether its folds overlap player 05. The arXiv ID looks late for a
  paper that resolved; the agent checked the PDF metadata.
- **Source conflicts resolved here.** One agent attributed the "learned
  emission plus search" hybrid to 2506.14223; the others, and the paper
  pages, place it at 2510.10619 (Kaliakatsos-Papakostas et al.), and 2506.14223
  is the Fretting-Transformer. This document follows the latter.
- A TART arXiv ID quoted as 2609.11904 by one agent conflicts with 2510.02597
  from the others; 2510.02597 is used. Its claim that heuristic playability
  costs diverge from what players chose is unverified.
- GOAT's licence: CC BY 4.0 in metadata, research-only in the access terms.
- Berkeley capstone figures (F1 0.77–0.78, +5 points from a DadaGP position
  prior) are a student summary, not peer reviewed.
- Per-genre accuracy is the audit agent's own aggregation. The
  "high 70s comp, low 50s solo" cap is that agent's inference and echoes the
  repository's own ceiling analysis.
- GPU-hour, dollar and LLM-cost figures, and every "gain" estimate, are
  estimates.
- No evidence found for general LLMs on fingering; searches were limited.
- Radicioni & Lombardo, Heijink & Meulenbroek and Sayegh were not read.
- Published TDR and tab-F1 figures are frame-level; our harness is
  note-level. Only trends compare.

## Sources

- https://arxiv.org/html/2506.14223v1 (Fretting-Transformer)
- https://arxiv.org/html/2408.05024v1 (MIDI-to-Tab)
- https://arxiv.org/html/2510.10619v1 (Kaliakatsos-Papakostas et al.)
- https://arxiv.org/html/2510.02597v1 (TART)
- https://arxiv.org/html/2608.30854 and https://github.com/RiccardoVib/Noise2Fret (Noise2Fret)
- https://arxiv.org/html/2405.14679v3 (TabCNN reproduction) · https://arxiv.org/abs/2402.15258 (Riley et al.)
- https://arxiv.org/abs/2509.22655 (GOAT) · https://arxiv.org/abs/2107.14653 and https://github.com/dada-bots/dadaGP (DadaGP)
- https://arxiv.org/abs/2607.18303 (Fretiq) · https://publica.fraunhofer.de/handle/publica/387270 (Abeßer)
- https://www.dafx14.fau.de/papers/dafx14_christian_kehling_automatic_tablature_trans.pdf (Kehling)
- https://riuma.uma.es/entities/publication/a6596b84-8c45-4440-827c-d79247375685 (Barbancho)
- https://robotics.ntua.gr/wp-content/uploads/sites/2/BastasKoutoupis_TablatureTranscription_ICASSP22_Paper.pdf (Bastas)
- https://archives.ismir.net/ismir2016/paper/000285.pdf (minimax Viterbi) · https://ipsj.ixsq.nii.ac.jp/records/91577 (Hori IOHMM)
- https://arxiv.org/pdf/1904.10237 (Nakamura, learned fingering costs) · https://arxiv.org/pdf/2204.08094 (pairwise feasibility)
- https://arxiv.org/html/2407.21531v1 · https://arxiv.org/html/2509.23350v1 (LLMs and symbolic music)
- https://www.ai.uga.edu/sites/default/files/inline-files/tuohy_daniel.pdf (Tuohy)
- In-repo: `docs/specs/004-fretboard-mapper/`, `docs/specs/010-tab-accuracy/{spec,research,future,tuning}.md`, `docs/decisions/0003-deterministic-fretboard.md`
