# Research 003 — Improving fretting accuracy

Branch: `research-fretting-accuracy` · Date: 2026-12-21 · Research only, no code changed.
Companion notes (on PR #65, not yet on `main`): `001-evaluation-accuracy.md`,
`002-evaluation-next-steps.md`, and the spec `015-eval-per-note`.

**How the claims were checked.** Every figure below was re-read against the
paper, page or file it cites, in a second pass after the first draft. Agents
fetched arXiv HTML pages and decoded PDFs. Where a fetch tool summarised a page
instead of returning its text, the quote is near-verbatim, not exact; those
claims are marked *(summary)*. A claim marked **not found** was searched for
and is not in the source. A claim marked **unverified** was not opened.
Several first-draft claims were wrong and are corrected here; section 7 lists
them, including two errors in the repository's own notes.

## Overview

**Question.** How do we raise the accuracy of stage 4, the choice of string and
fret for each note: better models, better use of what we already compute,
training our own model, or an LLM?

**Where we are** (oracle pitches, test split, player 05, run 2026-12-10,
[`eval/results/2026-12-10-aa01768-oracle-test.json`](../../eval/results/2026-12-10-aa01768-oracle-test.json)):
string accuracy 66.8% overall, 74.0% in comping, 45.5% in solos, against
37.7% for a lowest-fret baseline. With transcribed pitches the string figure
over matched notes is 58.8%. The mapper is a global Viterbi over voicings that
sees pitch, onset, duration and confidence, never audio.

**Short answers.**

1. **The repository's own analysis says a pitch-only mapper is already near its
   ceiling.** [`010-tab-accuracy/research.md`](../specs/010-tab-accuracy/research.md)
   puts "the ceiling from pitch alone" at "roughly where the spike already is",
   and the shipped mapper (66.8%) is above that spike (65.5% on the test split).
   Solo errors are mostly a valid position the player did not choose; pitch
   alone cannot say which. More tuning of the same kind buys points, not tens
   of points.
2. **Audio is the only evidence that can break that ceiling.** The audio-to-tab
   papers report much higher placement scores than ours, with a closer analogue
   to our metric than the first draft claimed (section 2.E). The gap is large
   enough that leakage between players, who all play the same 30 lead sheets,
   is a live explanation, so it must be measured on our own test split before
   it is believed (experiment 0).
3. **A learned symbolic model is plausible but unproven for our metric.** On
   human jazz tabs (Leduc), small trained models beat lowest-fret and A* by
   about 10–14 points. On GuitarSet, scored against what was played, I found no
   peer-reviewed comparison. One student capstone reports 0.72 → 0.77 F1 from a
   DadaGP prior and a transformer; its metric and scope are unclear.
4. **An LLM is not worth building as the assigner.** Six searches found no
   paper evaluating a general-purpose LLM on string/fret assignment. The one
   credible role is reranking candidate paths.
5. **The cheapest first moves need no new model**: learn the cost weights from
   GuitarSet, extend the untested parts of the sweep, and decode several
   candidate paths.

**What can be met.** No target is promised. The ranges below are what the
sources support, with their basis. None is a measured result for this codebase.

| Lever | Plausible gain on oracle string accuracy | Basis |
|---|---|---|
| Learn or auto-tune `MapperCosts` | a few points | estimate; `gap_weight` 0.6 is the top of the grid tried, `move_weight` was "1.0, not swept" ([tuning.md](../specs/010-tab-accuracy/tuning.md)) |
| Chord-shape and position priors | comping mostly | idea-level; student capstone reports +18 F1 from CAGED + DadaGP prior stages (unverified method) |
| Audio string evidence fused with playability | large if it survives separation; unknown | audio alone 82–85% on monophonic GuitarSet, 91–93% when a playability search is added ([Bastas 2022](https://robotics.ntua.gr/wp-content/uploads/sites/2/BastasKoutoupis_TablatureTranscription_ICASSP22_Paper.pdf)); no measurement on separated or compressed audio |
| Symbolic model trained on DadaGP, tuned on GuitarSet | unknown; the 72–78% first-draft guess has no source and is withdrawn | no published GuitarSet comparison found |
| LLM as assigner | none expected | no evidence |

## 1. What is already known and tried

From the mapper audit
([`stages/fretboard.py`](../../apps/worker/src/guitarvis_worker/stages/fretboard.py),
[004](../specs/004-fretboard-mapper/spec.md),
[010](../specs/010-tab-accuracy/spec.md)):

- **Algorithm.** One Viterbi pass over the song. Voicings are notes within
  50 ms; each voicing enumerates one-note-per-string fingerings and keeps the
  50 cheapest. State is (fingering, hand fret). Costs: span 0.5/fret, gap 0.6
  per unused string in a chord of three or more, move 1.0/fret, open-string
  reach 0.2, ring 2.0. Hard limits: fret 20, span 4, three fingers beyond the
  barre, one note per string.
- **Inputs.** Pitch, onset, duration, confidence. Confidence only decides
  which note to drop when a voicing is unplayable. No audio, no timbre.
- **Where it fails** (oracle mode; I recomputed these from the results JSON
  above and they match): comping ranges from 91.7% (singer-songwriter) to 47.4%
  (bossa nova), solos from 56.9% (singer-songwriter) to 30.3% (funk). Of solo
  misses, 52% land one string lower and 27% one string higher, and the
  mapper's median fret matches the player's in 40 of 150 dev solos
  ([research.md](../specs/010-tab-accuracy/research.md)).
- **With transcribed notes** the dev-sample spike scored 38.0% in solos, 50.3%
  with false notes removed and 53.0% with harmonic ghosts removed; comping
  74.9% with ghosts removed ([research.md](../specs/010-tab-accuracy/research.md),
  "What the noise does to strings"). These are the "75% / 50–53%" figures the
  first draft called a ceiling; they are dev-sample, ghost-removed, spike-mapper
  figures, not a ceiling of the shipped mapper.
- **Already rejected** ([010 spec](../specs/010-tab-accuracy/spec.md)): a height
  cost and open-string bonus (pulled everything to the nut); a hard ban on
  reusing a ringing string (cost eight points on transcribed solos); a wider
  voicing window; ghost removal inside the mapper; octave-below rules; a learned
  fingering model, under ADR 0003.
- **Open leads.** Sweep `move_weight`; extend `gap_weight` past 0.6; the
  free-landing fix for #27; the `ring_weight=0` check for #25; hear-the-string
  audio evidence, ranked first in
  [`future.md`](../specs/010-tab-accuracy/future.md); chord-shape priors;
  minimise the worst jump ([Hori & Sagayama 2016](https://archives.ismir.net/ismir2016/paper/000285.pdf)).

**Constraints on any change.**

- **[ADR 0003](../decisions/0003-deterministic-fretboard.md)** keeps stage 4
  deterministic code, not a learned model. A learned or audio-driven mapper
  needs a new ADR that supersedes it.
- **Audio does not reach stage 4.** The contract is `assign(notes, tuning)`;
  the stem is used only afterwards for loudness. `future.md` lists three ways
  in: an optional evidence argument, a new stage between 2 and 4 that annotates
  notes with string likelihoods, or a guitar transcriber that returns
  likelihoods with pitches. Pipeline rules (no stage imports another; stage 2
  returns pitches) constrain all three.
- **Invariant 1** (`pitch_of(string, fret, tuning) == note.midi`) must hold on
  output. A model that predicts only the string, or a validate-and-fallback
  wrapper, keeps it.
- **Determinism and reproducible evaluation.** `apps/api` must not import ML
  libraries; any model lives in the worker and must be seeded or cached.
- **`CACHE_VERSION`** must be bumped when stage output changes.

## 2. The levers

### A. Learn the costs we already have (smallest step)

Treat `MapperCosts` as a linear model over features (span, jump, open-string,
string change, ring, gap) and fit the weights to GuitarSet's hexaphonic truth.
Options: CMA-ES or Bayesian search through the existing `make sweep`; or
structured perceptron or max-margin learning with the Viterbi as decoder.

- **Evidence that learning weights helps, and its limits.**
  [Nakamura et al.](https://arxiv.org/abs/1904.10237) learn HMM transition and
  output probabilities for **piano** fingering and tune balance weights by
  Bayesian optimisation. On their 14-piece subset the best HMM (63.1) beat the
  rule-based VNS baseline (56.7) by about 4–6 points, against 70.2 agreement
  between humans (Table 4). Guitar is not tested in that paper.
- **Evidence that a data prior may not help.**
  [Cwitkowitz et al.](https://arxiv.org/abs/2204.08094) add DadaGP-derived string
  co-occurrence weights to a TabCNN loss; plain DadaGP weights scored 0.763
  tablature F1 against 0.767 without, boosted 0.766, and a hard string
  constraint alone was best at 0.773 (Table 1, six-fold on GuitarSet). A
  different method from ours, but a caution.
- **Risks.** Overfitting GuitarSet's style; the pinned tests that fixed the
  current weights (two higher-scoring settings failed them,
  [tuning.md](../specs/010-tab-accuracy/tuning.md)). Split by player, keep comp
  and solo separate, and decide in advance whether pinned tests may be re-pinned.
- **Value beyond the points.** If tuned costs plateau near 70%, the cost *form*
  is the limit; if they climb, a learned model was not needed yet.

### B. Richer structure inside the Viterbi

From the algorithmic review. Cost-to-build S/M/L. These are idea-level; none
was measured on this codebase, and the sources are not benchmarks.

| Idea | Targets | Cost | Source |
|---|---|---|---|
| Hand-position "form" states | solos | M | [Hori et al. 2013, J. Inf. Process.](https://ipsj.ixsq.nii.ac.jp/records/91577): hidden states are left-hand forms (abstract); parameters set by hand for beginners (abstract) |
| Chord-shape states or priors from open/barre shapes and the pipeline's chord estimate, as a soft prior | comping | M | idea; the CAGED reference is pedagogy, not a paper |
| Phrase-repetition consistency | riffs, solos | M | idea |
| Tempo-aware movement cost | fast lead lines | S | the claim that Hori's IOHMM makes transitions depend on note intervals is **not found** in its abstract; unverified |
| Minimax cost (worst jump, not sum) | solos | S | [Hori & Sagayama 2016](https://archives.ismir.net/ismir2016/paper/000285.pdf): finds the path that "maximizes the minimum transition probability"; evidence is qualitative on two classical pieces, no human-fingering accuracy |
| Style prior (open/low for rhythm, in-position for lead) | repeated pitches | S | idea |
| Key/scale position priors | rock and blues solos | S–M | idea |
| Capo hypothesis: decode under capo 0–7, keep the cheapest | capo songs | S–M | idea; [Fretting-Transformer](https://arxiv.org/abs/2506.14223) conditions on capo tokens |
| N-best (list-Viterbi) decoding | measures ambiguity; enables reranking | S | standard |
| Joint decoding with transcriber alternatives | pitch and string together | L; touches the document contract | idea |

Older anchors: Sayegh 1989 (*Computer Music Journal* 13(3):76–84), cited by
[Hori & Sagayama](https://archives.ismir.net/ismir2016/paper/000285.pdf) as the
first path-optimisation formulation (paper itself not opened);
[Radicioni & Lombardo](https://escholarship.org/uc/item/7cp5z258), a
constraint model of chord fingering tested against three human experts
(abstract; venue unconfirmed); Tuohy & Potter, ICMC 2005, a genetic algorithm
(citation confirmed, paper not opened);
[Heijink & Meulenbroek 2002](https://doi.org/10.1080/00222890209601952), finding
that guitarists keep joints in the middle of their range (abstract).
[Bontempi et al. 2024](https://arxiv.org/abs/2407.09052) is a *system* paper
that generates enriched tablature from MIDI by constrained optimisation using
mySongBook statistics, not a review.

N-best decoding does not raise accuracy by itself. It tells us **which notes are
ambiguous**, the input to every later idea.

### C. Audio as evidence for the string

| Source | Result | Conditions | Status |
|---|---|---|---|
| [Abeßer 2012, CMMR](https://link.springer.com/chapter/10.1007/978-3-642-41248-6_18) | F = 0.93 bass (4 strings), 0.90 electric guitar (6); human listeners 0.26 and 0.16 | isolated notes; best case over varying train/test separation by instrument, playing style and pickup, with plausibility rejection and aggregation over frames | abstract only (paywalled); the features and classifier are **not stated** in what I could read |
| [Kehling et al. 2014, DAFx](https://www.dafx14.fau.de/papers/dafx14_christian_kehling_automatic_tablature_trans.pdf) | 82% string number, "including polyphonic estimation and the use of plausibility filtering" (§5.3) | polyphonic, monotimbral electric guitar; 10-fold CV; mean normalised class accuracy; the paper notes earlier work reached "around 90%" with different methods | verified |
| [Bastas et al. 2022, ICASSP](https://robotics.ntua.gr/wp-content/uploads/sites/2/BastasKoutoupis_TablatureTranscription_ICASSP22_Paper.pdf) | audio-only 82.2–85.1%; with a genetic algorithm adding playability constraints 90.8–92.9% (Table 2) | 52 monophonic GuitarSet performances chosen to have at least 60 ms between onsets; pickup or microphone channel | verified; the playability gain is the useful finding |
| [Hjerrild & Christensen 2019, ICASSP](https://vbn.aau.dk/ws/files/333801680/icassp_plucking_position_estimation.pdf) | 1.5% average string/fret error | isolated notes, two guitars, 40 ms segments, plausibility filter, pitch known; electric about 3% | verified; not comparable to music |
| [Geib et al. 2017, INFORMATIK](https://dl.gi.de/items/21b202b4-9cab-4974-8f92-68a83b231d1b) | F1 up to 72% | **best case with ground-truth pitch given**; with the pitch detector in the loop electric guitar is 44% against 43% chance (Table 2); 392 purpose-recorded samples | verified |
| [Fretiq 2026](https://arxiv.org/abs/2607.18303) | 97.25% shuffled split; 86.53% held-out session; 87.8% free play | monophonic electric, one player, one clean amp preset; single-author preprint | verified; "comparison training" gain of +25.78 points is **confounded**: 2.75× more data (a size-matched control still gives +25.26) and the author lists other explanations |
| [Student report](https://jwang44.github.io/assets/621_report.pdf) | 91.50% | IDMT-SMT-Guitar, MFCC statistics + SVM, one 80/20 note split; the author removed single-string pitches so the classifier cannot "just learn the pitch" | verified; non-peer-reviewed, ungrouped split |
| [Barbancho et al. 2012, TASLP](https://riuma.uma.es/entities/publication/a6596b84-8c45-4440-827c-d79247375685) | inharmonicity-based string/fret estimation | accuracy figures **not found**; paywalled | unverified |

- **Same-pitch evidence is the point, and it is thin.** Monophonic, clean,
  single-player results sit at 82–93%; the polyphonic figure is 82% on one
  electric dataset; the one result with a pitch detector in the loop is chance
  level.
- **Robustness to our pipeline is unmeasured.** No source measures separation,
  mp3 or distortion. The inference that spectral-envelope or MFCC cues survive
  better than inharmonicity is mine, not published.
  [Pedroza et al.](https://arxiv.org/abs/2405.14679) show a model trained on
  GuitarSet falls from TDR 0.899 to 0.695 on real amp-recorded electric guitar
  (EGSet12, Table 2); amp augmentation raises it to 0.755 or 0.819, and the
  paper marks 0.819 as not significant at p < 0.05. Augmentation did not improve
  GuitarSet itself (tab F1 0.746 and 0.743 against 0.748).
- **Playability on top of audio is worth testing first.** Bastas's +8 points
  from a playability search over an audio classifier is the closest published
  analogue of "audio emission cost + our Viterbi".
- **Fusion design (recommended, not published for our setup).** Per-note
  P(string | audio) as an emission cost, calibrated, down-weighted when the
  source is separated or compressed. Keeps the invariant and determinism, and
  degrades to today's behaviour without evidence. It needs the contract change
  in section 1 and a new ADR.
- **Training data.** GuitarSet's hexaphonic channels give per-string audio and
  labels ([Xi et al. 2018](https://archives.ismir.net/ismir2018/paper/000188.pdf)):
  seven channels, one per string plus a Neumann U87. Hold out by player.

### D. Learned symbolic models (pitches in, strings out)

| Model | Input → output | Result, as the paper reports it | Code / weights |
|---|---|---|---|
| [**Fretting-Transformer**](https://arxiv.org/abs/2506.14223) (Hamberger et al., ICMC 2025) | MIDI → `TAB<<s,f>>` tokens; T5-style, d_model 128, d_ff 1024, 3 layers, 4 heads, from scratch (§3.4); 20-note chunks; capo and tuning tokens | Table 5 tab accuracy, no capo: Leduc **72.19** (lowest-fret 58.11, A* 62.60, Guitar Pro 56.03, TuxGuitar 57.94); DadaGP **81.58** (79.21, 78.92, 76.58, 78.83); GuitarToday **98.41** (best baseline 98.30, lead 0.11). With capo/tuning conditioning: Leduc 73.02, DadaGP 79.89 against baseline 79.39 | none in the paper; no parameter count or inference time |
| [**MIDI-to-Tab**](https://arxiv.org/abs/2408.05024) (Edwards et al., 2024) | MIDI → string only, fret derived (standard tuning); BART-style, hidden 384, 6 layers, 6 heads (§4.1) | agreement 73.58% (Table 1) vs MuseScore 62.51, Guitar Pro 8 62.27, TuxGuitar 55.42; test is 9 pieces, 8,451 notes (§5.1) | none; paper licence CC BY-NC-SA, not code |
| [**Kaliakatsos-Papakostas et al.**](https://arxiv.org/abs/2510.10619) (2025) | MIDI frames + four previous tab frames → probabilistic tab; two transposed-conv layers; playability search (≤1 note per string, 6-fret window) | "62% vs 55%" and "55% vs 44%" partial-plus-absolute matches, on two different test sets, models trained on guitar-only vs augmented data; no external baseline | [code](https://github.com/maximoskp/midi2tab_Deconvolutions), no licence seen *(summary)* |
| [**TART**](https://arxiv.org/abs/2510.02597) (Gupta et al., 2025) | audio → MIDI → technique → Fretting-Transformer re-implementation on MIDI tokens; ASCII tab from a rule-based generator; the LSTM is work in progress | Table 6: pitch 94.9%, tab 42.1% on the DadaGP acoustic subset, no baselines; note F1 0.838 (GuitarSet), 0.808 (GuitarSet-EGDB), ±50 ms onset | none found |

What the evidence says:

- **The gain is large on messy human tabs and negligible on clean ones.**
  Fretting-Transformer leads by 14 points on Leduc, 2.4 on DadaGP, 0.11 on
  GuitarToday.
- **Capo conditioning changes the picture.** With capo and tuning tokens the
  DadaGP lead falls to 0.5 points, while Leduc stays +10.
- **MIDI-to-Tab's 73.6% is on a Leduc jazz split, not GuitarSet.** It
  fine-tunes on 281 tabs from the training splits of
  [Riley et al.](https://arxiv.org/abs/2402.15258) and GuitarSet and tests on
  Riley's 9 held-out pieces. That split is built from François Leduc recordings.
  The paper does not say whether any GuitarSet player is in training. It also
  contradicts itself: 73.58% in the table, 73.18% in the text; fine-tuned
  82.52% against 84.42% elsewhere; DadaGP counted as 25K, 26,181 and 27,619.
- **Pretraining.** Pretrained t5-small "converges significantly faster", and the
  custom model reaches "a 4% improvement in tab accuracy" (§4.3); the paper
  does not say absolute or relative and shows no table for it. The first
  draft's "pretrained language models did not help" is therefore unconfirmed.
- **Learned models break pitch, and are repaired.** Raw pitch accuracy 97.23%,
  99.92% after overlap correction, 100% with a neighbour search (±5 notes) and a
  first-viable fallback (Table 2, Leduc). Predicting only the string, as
  MIDI-to-Tab does, avoids the problem.
- **They match tabs, not playability.** On Leduc the Fretting-Transformer's
  difficulty score is 4.24 against A* 2.57 and lowest-fret 3.54 (Table 5);
  MIDI-to-Tab's own max stretch was 12 frets and 2.4% of chords exceeded a
  7-fret span. In its 15-guitarist study ratings were 7.45 (truth), 6.04 (model),
  4.67 / 4.69 / 3.32 (MuseScore / Guitar Pro 8 / TuxGuitar).
- **Label caveat.** MIDI-to-Tab's own example agreed with the reference on two
  notes (16.67%, §5.2). A tab is one valid fingering.
- **Metric mismatch with us.** These are agreement with one published tab.
  Ours is agreement with the string the player used on a hexaphonic recording.
- **Student evidence on GuitarSet.** The
  [Berkeley "Fretwork" capstone page](https://www.ischool.berkeley.edu/programs/mids/capstone/2026b-summer/fretwork-open-source-music-intelligence-platform-guitarists)
  reports F1 0.42 for a greedy baseline, 0.54 with a CAGED + voicing algorithm,
  0.72 with a DadaGP position prior and 0.77 with a transformer trained on
  DadaGP, where "a correct fret output is defined as the pitch, string, and fret
  all matching GuitarSet". It is not peer reviewed, does not say whether the
  figures are end-to-end or assignment only, and notes that "the 6 players
  tended to play low frets, which biased our algorithm". Its 0.78 is a
  lenient within-one-semitone figure, not a Viterbi decoder result.
- **A comparison I could not source.** The repository's research notes say TART
  reports 60.4 (Fretting-Transformer), 61.3 and 69.2 with audio on GuitarSet.
  Those numbers are **not in TART v1** (full PDF text searched). See section 7.

### E. Audio-to-tab models, as a benchmark or a second opinion

| Model | Result | Notes |
|---|---|---|
| [**Noise2Fret**](https://arxiv.org/abs/2608.30854) (Simionato & Bigo, 31 Aug 2026; [MIT code](https://github.com/RiccardoVib/Noise2Fret)) | Tab F: GuitarSet 0.841, **0.845 with the auxiliary losses**, FretNet 0.727, TabCNN 0.717 (Table 1); GOAT 0.740, **0.795 with auxiliary losses**, TabCNN 0.656, FretNet 0.662 (Table 2) | audio window 100 ms at 16 kHz; per-string fret logits; about 15M parameters and 341M FLOPs per pass against TabCNN's 834K and 3.4B (digits garbled in the fetch; probable reading); real-time factor 0.67 on an RTX 3090, no CPU figure; no weights in the README |
| [**TabCNN**](https://archives.ismir.net/ismir2019/paper/000033.pdf) (Wiggins & Kim 2019) | as re-measured by [Pedroza et al.](https://arxiv.org/abs/2405.14679): multi-pitch F1 0.826, tab F1 0.748, TDR 0.899 on GuitarSet (Table 1) | six folds, one player held out each (original paper §4); about 833,982 parameters per a third-party [model card](https://huggingface.co/cstr/tabcnn-GGUF) |
| [**Cascaded multi-task**](https://github.com/ErenReyhanlioglu/Guitar-Transcription) | tab F1 0.776 ± 0.034, leave-one-player-out on GuitarSet; TDR 0.943; the README says TPMNet scores 0.788 | MIT; checkpoints in a separate weights repo (not opened) *(summary)* |
| **FretNet** | tab F1 0.727 as re-adapted by Noise2Fret | baselines were re-implemented by the authors |

**Our metric is closer to TDR than the first draft said.**
TDR is "how often a correctly-identified pitch gets assigned to the correct
fret and string" ([Pedroza et al.](https://arxiv.org/abs/2405.14679) §2.4).
Noise2Fret computes it at note level by matching onsets (§3.5). Our full-mode
string accuracy is the share of onset-and-pitch-matched notes on the right
string, the same quantity. Against that, our 58.8% sits beside:

| Model, dataset | TDR |
|---|---|
| TabCNN, GuitarSet, frame-level ([Pedroza](https://arxiv.org/abs/2405.14679) T1) | 0.899 |
| TabCNN, GuitarSet, as re-implemented ([Noise2Fret](https://arxiv.org/abs/2608.30854)) | 0.860 |
| FretNet / Noise2Fret / +aux, GuitarSet (same paper) | 0.871 / 0.987 / 0.988 |
| all models, GOAT (same paper) | 0.987–0.993 |
| TabCNN, real amp-recorded electric EGSet12 ([Pedroza](https://arxiv.org/abs/2405.14679) T2) | 0.695 |
| cascaded multi-task, GuitarSet, leave-one-player-out | 0.943 *(summary)* |

Two TabCNN figures (0.899 and 0.860) disagree, and the baselines in the
Noise2Fret paper were re-implemented. Even so, the models' TDR on GuitarSet is
0.86–0.99 against our 0.588 on the same quantity. Explanations, not yet
separated:

1. **Audio resolves same-pitch ambiguity** (the lever C hypothesis).
2. **Different filters.** Their pitch-correct set may be easier than ours, and
   frame-level and note-level scores differ.
3. **Leakage across players.** In GuitarSet "6 players each plays the same 30
   lead sheets" ([project page](https://guitarset.weebly.com/)), so a
   leave-one-player-out fold trains on five players' playing of the very
   pieces and progressions in the test fold. A model can learn typical voicings
   for a piece. Whether this inflates the TDR is a hypothesis; none of the
   papers tests it, and Noise2Fret does not say how its six folds are formed
   (it follows the preprocessing of Cwitkowitz et al.).

**Concretely:** run a released audio-to-tab model on our player 05 mic audio
and score its string choices with our harness on the notes it detects and on
truth notes. That single experiment separates 1 from 3.

### F. LLMs

- **Evidence.** None found for GPT-, Claude-, Gemini- or Llama-class models
  assigning strings and frets, in six searches (terms including *LLM guitar
  tablature generation*, *GPT guitar fingering*, *ChatGPT guitar tab accuracy*).
  Informal blog posts say ChatGPT's tabs are unreliable, based on single tests
  ([PaidTabs](https://blog.paidtabs.com/can-chatgpt-write-guitar-tabs)); that is
  anecdote, not evidence. The adjacent studies:
  [Zhou et al. 2024](https://arxiv.org/abs/2407.21531) find GPT-4 "the only model
  which can actually perform the calculation but still unable to understand the
  musical notes in the ABC notation" (§4.2.1);
  [ABC-Eval](https://arxiv.org/abs/2509.23350) reports "notable limitations in
  existing models' symbolic music processing" across 1,086 samples and 7 LLMs.
  Both predate current models, and ABC-Eval does not state a "knowledge versus
  reasoning gap" as the first draft claimed.
- **As the assigner: not recommended.** My reasoning, not published: chunking
  1–5k notes loses consistency between chunks; output is non-deterministic
  unless pinned and cached; the invariant needs validation on every note;
  cost and latency are unmeasured (no prices were checked).
- **As a reranker over n-best paths: the only credible role.** Windows of 8–16
  notes, three to five valid candidates, answer by index; the invariant holds
  by construction. Untested; it would be an A/B in the eval harness against the
  Viterbi pick and a cheap learned reranker.
- **As a playability judge.** The one human study ([MIDI-to-Tab](https://arxiv.org/abs/2408.05024),
  15 guitarists) suggests the field has no trusted automatic substitute. LLM
  judge biases are general knowledge, not measured here.
- **Operational.** Calls belong in the worker, never `apps/api`. Only notes,
  timings and chords would be sent, never audio, but that is derived from user
  uploads. Reproducible evaluation needs cached responses keyed by (model id,
  prompt hash).

## 3. Training our own model

**Data, with what the sources say.**

| Source | Use | What the sources say |
|---|---|---|
| [GuitarSet](https://archives.ismir.net/ismir2018/paper/000188.pdf) (360 excerpts, six players, CC BY 4.0 on [Zenodo](https://zenodo.org/records/1492449)) | fine-tune and test | fret is derived: "since the tuning of the guitar is known at the time of data collection, fret positions can be determined simply by finding the difference in semitones" (§5.2.1). Capo is not mentioned anywhere I could find |
| [DadaGP](https://arxiv.org/abs/2107.14653) (26,181 songs, 739 genres) | symbolic pretraining | access by request for research (paper §7, README); **no dataset licence stated**; code MIT; the paper says the files come from Ultimate Guitar's catalogue of "over 200,000 user-submitted GuitarPro files", and asks, without answering, whether training on copyrighted music is wrong |
| [GOAT](https://arxiv.org/abs/2509.22655) (5.9 h real DI, 29.5 h with five amp renders) | second test set | **Zenodo record 15690894 licence is CC BY-NC 4.0**, files restricted by request form, 25.1 TB; the "CC BY 4.0" on the arXiv page covers the paper only. Commercial use is therefore not permitted. Tabs: creators' DAW covers plus community tabs linked to Songsterr, recorded as written |
| [SynthTab](https://arxiv.org/abs/2309.09085) | pretraining the audio side | [README](https://github.com/yongyizang/SynthTab) says CC BY-NC 4.0; the paper says about 13,113 h and 20,715 tracks, while synthtab.dev says about 6,700 h and 15,211 tracks |
| [Guitar-TECHS](https://arxiv.org/abs/2501.03720) (05:12:02, three players, CC BY 4.0) | second test set | six per-string MIDI tracks from a Fishman Triple Play; **no explicit fret or tab labels**, so fret must be derived from pitch and tuning |
| [GAPS](https://arxiv.org/abs/2408.08653) (14 h, 205 performers) | classical test set | fret comes "from the MusicXML tablature", presumed crowdsourced and partly algorithmic, and the authors "have not verified" that it matches the performers' choices; **no dataset licence found** |
| [EGDB](https://arxiv.org/abs/2202.09907) (118 min) | electric test set | five amplifiers rendered through Guitar Rig 5 plus DI; **no dataset licence found** |

So for commercial use, the only datasets whose terms I found permissive are
GuitarSet and Guitar-TECHS; GOAT and SynthTab are non-commercial, DadaGP is
undetermined. This is what the sources say, not legal advice.

**Label bias.** A human tab is one valid fingering. Report an "alternative but
playable" score beside exact agreement.

**Model families, small enough for CPU inference.**

1. A BiLSTM or small transformer predicting the string per note, as an emission
   cost in our Viterbi.
2. The MIDI-to-Tab recipe: pretrain on DadaGP, fine-tune on GuitarSet by player.
3. Learned cost weights (lever A) as the linear special case.

**Cost** (my estimates, unsourced): a 20–50M-parameter model on DadaGP is on the
order of 5–30 GPU-hours on one consumer-class GPU, tens of dollars; data
preparation (parse Guitar Pro files, keep standard-tuned six-string guitar,
deduplicate, convert to onset-pitch-string sequences, add transposition, tempo
jitter and **pitch errors that mimic the transcriber**) is the larger cost, on
the order of days.

**Leakage control.** Split GuitarSet by player; deduplicate DadaGP against
GuitarSet titles; keep the test player out of every tuning loop. Because all six
players play the same lead sheets, a split by player alone still shares pieces
and progressions; consider holding out by lead sheet as well.

**Risks.** Overfitting 3 h; acoustic-to-distorted-electric shift; the
transcriber's pitch errors differing from oracle pitches; DadaGP tab conventions
(drop tunings, power chords). Report oracle and transcribed-pitch results
separately.

## 4. Options, ranked

Ranked by expected gain per effort and by what each tells us for the next
decision. Gains are not measured.

| # | Option | Effort | Needs | Decision it unlocks |
|---|---|---|---|---|
| 0 | Score a released audio-to-tab model (and TabCNN) on player 05 with our harness, with and without lead-sheet overlap | days | weights; see 2.E | whether audio is the headroom, or the TDR gap is leakage or filtering |
| 1 | Learn or auto-tune `MapperCosts`; sweep `move_weight`; extend `gap_weight` | days | none | how much the cost *form* limits us |
| 2 | List-Viterbi n-best and a per-note ambiguity measure | days | none | where audio or a reranker would help |
| 3 | Chord-shape priors; hand-position forms; repetition consistency | 1–2 weeks each | chord estimate exists | comping and solo structure |
| 4 | Audio string evidence as a Viterbi cost (new ADR, contract change) | weeks | #0 result; labelled data | the largest potential gain |
| 5 | Small learned string-emission model (symbolic) fused with Viterbi | 1–2 weeks plus data prep | data licence decision | whether learned beats tuned on our metric |
| 6 | Pretrain on DadaGP, fine-tune on GuitarSet | weeks | DadaGP position cleared | upper bound of symbolic learning |
| 7 | LLM reranker on ambiguous windows | days to build, then an A/B | #2; cached, pinned model | whether an LLM adds anything over #1–#3 |
| 8 | LLM as assigner or judge | not recommended | | |

Suggested order: **0 and 2 first**, then 1, then 3. Choose between 4 and 5 using
#0, and do 6 only if the data position resolves. #7 only after #2 shows enough
close calls.

## 5. Experiments with decision gates

Each is measured on `dev` first, committed on `test` once, and read through the
per-note records from spec 015.

| Experiment | Done when | Gate |
|---|---|---|
| 0. Audio-to-tab model on player 05, our harness | its string accuracy on truth notes and on its own detections, per style; compared across lead-sheet-overlapping and held-out pieces | far above 66.8% on held-out pieces: do #4. Near it, or only high on shared lead sheets: the TDR gap was leakage |
| 1. Weight search by CMA-ES, player-split | tuned vs current, comp and solo | under ~2 points: stop; the form is the limit |
| 2. N-best | share of notes whose top-2 path costs are within a margin | how much a reranker or audio term can touch |
| 3. Oracle ceiling with audio | string accuracy when the true string is revealed for the ambiguous notes only | an upper bound for lever C |
| 4. Per-note string classifier on isolated onsets, session- and lead-sheet-held-out, within the same pitch | accuracy on same-pitch pairs, before and after simulated mp3 and separation | whether audio survives our pipeline |

## 6. Prerequisites and interactions

- **Evaluation first.** Spec 015 gives per-note records, strict tab F1 and
  intervals. Without them, a 2–3 point gain cannot be told from noise on a
  one-player test split.
- **A non-GuitarSet test set** (issue #40) matters more here than anywhere.
  GOAT and SynthTab are non-commercial; Guitar-TECHS is CC BY 4.0 but has no
  fret labels.
- **Decisions needed:** whether stage 4 may stop being deterministic code (ADR
  0003); whether audio may reach it, and by which of the three routes; the
  DadaGP data position; whether any model may ship under CC BY-NC data.
- **Capo.** [GuitarSet's fret labels assume a known tuning](https://archives.ismir.net/ismir2018/paper/000188.pdf)
  and say nothing about a capo; spec 015 Task 1 checks this before strict tab F1
  relies on it.

## 7. Corrections to the first draft and to repository notes

**First-draft claims that were wrong or unsupported, now fixed above.**

- GOAT licence: CC BY-NC 4.0 on Zenodo, not CC BY 4.0.
- "Pretrained language models did not help": unconfirmed (see 2.D).
- Noise2Fret headline numbers are the auxiliary-loss variant; TDR is note-level.
- TabCNN TDR: 0.899 (Pedroza) and 0.860 (Noise2Fret) disagree.
- "Learned models plausibly reach 72–78%": no source; withdrawn.
- "60–69 from TART" as a published GuitarSet comparison: not found.
- The kaliakatsos "55–62%" range mixed two test sets and a lenient metric.
- MIDI-to-Tab is tested on a Leduc jazz split, not GuitarSet.
- Guitar-TECHS has no fret labels; GAPS fret labels are not measured fretting.
- Bontempi et al. is a system paper, not a review.
- The "75% / 50–53% ceiling" was dev-sample, ghost-removed, spike-mapper data.
- The first draft cited "heuristic playability costs diverge from what players
  chose" and "transcription errors cost about 13 tab-F1 points" to TART; neither
  is in the paper.

**Errors in the repository's own notes, found in this pass.** Not edited here.

- [`010-tab-accuracy/research.md`](../specs/010-tab-accuracy/research.md) ("On
  GuitarSet, given correct notes, TART reports 60.4 …, 61.3 … and 69.2") and
  [`future.md`](../specs/010-tab-accuracy/future.md) ("About 61 → 69 tablature F1
  from adding audio"): none of these numbers appears in TART v1
  ([arXiv 2510.02597](https://arxiv.org/abs/2510.02597)). The source is
  unidentified; it may be another paper or a later version.
- `research.md` and `future.md` attribute TabCNN's electric-guitar 0.45 and the
  Zenodo weights to Cwitkowitz et al. ([2204.08094](https://arxiv.org/abs/2204.08094)).
  Those are Pedroza et al.'s ([2405.14679](https://arxiv.org/abs/2405.14679)): 0.447
  tab F1 on EGSet12, and [Zenodo 11406378](https://zenodo.org/records/11406378)
  (CC BY 4.0) holds EGSet12 and the weights of a model trained with Guitar Pro
  effects augmentation, not Wiggins & Kim's original. The original
  [repository](https://github.com/andywiggins/tab-cnn) has no licence file.
  Cwitkowitz et al.'s reproduction scores 0.742.

## 8. Still unverified

- Code or weights for Fretting-Transformer, MIDI-to-Tab, TART (none found).
- Noise2Fret: exact parameter and FLOP digits, whether weights exist, how its
  folds are formed.
- The cascaded model's weights repository and licence.
- Sayegh 1989, Tuohy & Potter 2005, Barbancho 2012 (paper not opened); Radicioni
  & Lombardo's venue.
- GOAT's "DadaGP tokens" naming; whether GOAT permits training under CC BY-NC.
- Whether the Berkeley capstone's figures are end-to-end.
- All gain, GPU-hour and LLM-cost estimates. The "10–15 points" gain from a
  learned model applies to Leduc, not to GuitarSet.
- Published TDR and tab-F1 figures are frame- or note-level depending on the
  paper; ours is note-level.

## Sources

Papers
- Fretting-Transformer: https://arxiv.org/abs/2506.14223
- MIDI-to-Tab: https://arxiv.org/abs/2408.05024
- Kaliakatsos-Papakostas et al.: https://arxiv.org/abs/2510.10619
- TART: https://arxiv.org/abs/2510.02597
- Noise2Fret: https://arxiv.org/abs/2608.30854 · https://github.com/RiccardoVib/Noise2Fret
- Pedroza et al. (TabCNN on real electric tones): https://arxiv.org/abs/2405.14679
- TabCNN: https://archives.ismir.net/ismir2019/paper/000033.pdf
- Cwitkowitz et al.: https://arxiv.org/abs/2204.08094
- Riley et al.: https://arxiv.org/abs/2402.15258
- Cascaded multi-task: https://github.com/ErenReyhanlioglu/Guitar-Transcription
- Fretiq: https://arxiv.org/abs/2607.18303
- Abeßer: https://link.springer.com/chapter/10.1007/978-3-642-41248-6_18
- Kehling et al.: https://www.dafx14.fau.de/papers/dafx14_christian_kehling_automatic_tablature_trans.pdf
- Bastas et al.: https://robotics.ntua.gr/wp-content/uploads/sites/2/BastasKoutoupis_TablatureTranscription_ICASSP22_Paper.pdf
- Hjerrild & Christensen: https://vbn.aau.dk/ws/files/333801680/icassp_plucking_position_estimation.pdf
- Geib et al.: https://dl.gi.de/items/21b202b4-9cab-4974-8f92-68a83b231d1b
- Barbancho et al.: https://riuma.uma.es/entities/publication/a6596b84-8c45-4440-827c-d79247375685
- Hori & Sagayama: https://archives.ismir.net/ismir2016/paper/000285.pdf
- Hori et al.: https://ipsj.ixsq.nii.ac.jp/records/91577
- Nakamura et al.: https://arxiv.org/abs/1904.10237
- Bontempi et al.: https://arxiv.org/abs/2407.09052
- Radicioni & Lombardo: https://escholarship.org/uc/item/7cp5z258
- Heijink & Meulenbroek: https://doi.org/10.1080/00222890209601952
- Zhou et al.: https://arxiv.org/abs/2407.21531 · ABC-Eval: https://arxiv.org/abs/2509.23350
Datasets
- GuitarSet: https://archives.ismir.net/ismir2018/paper/000188.pdf · https://zenodo.org/records/1492449
- DadaGP: https://arxiv.org/abs/2107.14653 · https://github.com/dada-bots/dadaGP
- GOAT: https://arxiv.org/abs/2509.22655 · https://zenodo.org/records/15690894
- SynthTab: https://arxiv.org/abs/2309.09085 · https://github.com/yongyizang/SynthTab
- Guitar-TECHS: https://arxiv.org/abs/2501.03720 · https://zenodo.org/records/14963133
- GAPS: https://arxiv.org/abs/2408.08653 · EGDB: https://arxiv.org/abs/2202.09907
Other
- Berkeley Fretwork capstone (student project): https://www.ischool.berkeley.edu/programs/mids/capstone/2026b-summer/fretwork-open-source-music-intelligence-platform-guitarists
- Student string-classification report: https://jwang44.github.io/assets/621_report.pdf
- In-repo: [004](../specs/004-fretboard-mapper/spec.md), [010 spec](../specs/010-tab-accuracy/spec.md), [010 research](../specs/010-tab-accuracy/research.md), [010 tuning](../specs/010-tab-accuracy/tuning.md), [010 future](../specs/010-tab-accuracy/future.md), [ADR 0003](../decisions/0003-deterministic-fretboard.md)
