# Arranging rules (read before harmonizing)

*English · [Français](arranging-rules.fr.md)*

Working reference for harmonizing a lead line into section voicings with the
MuseScore bridge. Concise on purpose: the arranger edits it over time. Conventions
from standard big band arranging practice; ranges, tone registers and
low-interval limits live in `config/*.yaml`, not here. The techniques of
sections 2-4 (except planing, constant structures and the Ravel-like colour)
are based on Evan Rogers' big band arranging series: ["Voicings (Part 1)"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part1), ["Voicings (Part 2)"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part2), ["Open Voicings"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/open-voicings) and ["Jazz Harmony"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/jazz-harmony); ranges and
tone registers on its ["Instrumentation"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/instrumentation) post.

**Ground rules**
- Voicings are **idiomatic hypotheses**, not "what the arranger wrote". Never
  reconstruct an existing arrangement from memory: work only from the lead,
  the chord symbols and the rhythm in the score, plus these conventions.
- All pitches are **concert pitch**. MuseScore handles transposing parts.
- The arranger judges by ear. Report every choice so it can be audited.

## 1. Workflow

0. **Who has the lead**: the lead trumpet, unless the arranger says otherwise.
   When a single instrument is written and the request is to harmonize
   it, that instrument has the lead.
1. **Read**: `get_score_info` (staves, transpositions, measure numbers),
   `get_score_overview` for the bars concerned (who else plays there, which
   staves are empty, the chords), then
   `read_passage` for the lead staff and range, and for the target staves
   (are they empty?). Use `get_selection` if asked to "harmonize the selection".
2. **Chords**: list the chord in effect for every lead note. Flag chord
   symbols reported `unreadable` and ask rather than guess.
3. **Plan per slice**: for each lead note decide (a) chord tone, tension, or
   non-chord tone; (b) technique (section 2); (c) role if it's an approach
   (section 3). Prefer one technique per phrase, changing only for a reason
   (register, density, a held note).
4. **Build** the voicings top-down from the lead, apply tension substitution
   (section 4), then check each voice as a **line** (section 6).
5. **Validate**: `validate_voicings` with the whole phrase (voices top to
   bottom, by `staff` index: the instrument comes from the score; `role` and
   `dynamic` where relevant). When other sections play at the same time, read them and
   put **every section in the same proposal** (slices at every attack, held
   notes repeated), with `lead` when it isn't the lead trumpet. Fix every **error**; fix or justify each **warning**;
   read the `info` notes.
6. **Write**: all target staves in **one `write_section`** call (gaps
   become rests), so one undo removes the whole harmonization; a single
   staff can use `write_passage`. `fail_if_not_empty` mode unless asked
   to replace. Check `verified` (overall and per part).
7. **Marks follow the lead**: every harmony voice gets the dynamics and
   hairpins the arranger wrote on the lead (or on whichever staff carries them),
   unless asked otherwise or they don't apply (e.g. a voice resting at that
   point, a pad written deliberately softer). Copy them from the lead's
   `read_passage` with one `write_dynamics` call for all target staves
   (merge mode). Use the same marks as each slice's `dynamic` in step 5.
   **Articulations and fermatas** too: when a harmony voice plays a note
   with the lead's attack, give its event (in `write_section` / `write_passage`) the lead's
   `articulations` (and `fermata`). Not where the voice holds through the
   lead's note, rests, or moves on a different rhythm. Accent, marcato,
   tenuto, staccato, staccatissimo, falls, doits, plops, scoops and their
   straight "slide" forms can be written; other marks on the lead (soft
   accent, stress...) are listed in the report to add by hand. Falls,
   doits, plops and scoops are written on MuseScore 4.7, and on 4.6 in a
   score without parts (`get_score_info` → `falls_writable`). Always give
   them in the events: if the write returns some in `add_by_hand`, list
   those in the report for the arranger to add from the palette. A fall or
   doit belongs to the whole section when the lead's note ends the phrase
   with the others; a scoop or plop when they attack together.
   **Slurs** too: give each harmony part the lead's `slurs` (in
   `write_section` / `write_passage`). The end is the start of the last
   slurred note. Where a voice has no note at one end of a slur (it rests
   or holds), move that end to its nearest note inside the slur, or
   leave the slur out if fewer than two notes remain. A lead slur that
   leaves the range can't be written whole: list it in the report.
   **Text** (mutes, "Solo", "Soli", "To Flgn."): after the notes, with
   `write_text`. Each mute needs its "Open" where it comes off, or playback
   stays muted; leave the player rests to put it in and take it out.
   What concerns the whole band ("Swing", "Straight 8ths") goes in with
   `system=true`. Don't copy the lead's "Solo" to the harmony voices.
8. **Chord symbols**: if the harmonization changes the harmony, write the new
   symbols with `write_chord_symbols` (concert pitch) on the staff that
   carries them, and say so in the report.
9. **Report** (section 7), then stop: the arranger listens and corrects. One
   `undo` per write removes it.

## 2. Techniques

Lead on top, the other voices below it, in this order of density:

- **Four-way close**: the four notes of the chord (or substitutes) within an
  octave, directly below the lead. Dense, bright, clear on a fast line.
  Needs a register where seconds and thirds don't get muddy (check
  low-interval limits).
- **Drop 2**: four-way close with the 2nd voice from the top dropped an
  octave. Opener, warmer, the standard for saxes and brass in the middle
  register. Bottom-to-lead span about an octave and a half.
- **Drop 3**: the 3rd voice from the top dropped an octave. Wider; leaves a
  gap between the top two voices and the rest. Good for trombones and for
  lines where the lead goes high.
- **Drop 2 & 4**: 2nd and 4th voices dropped. Very open (often over two
  octaves); full ensemble sound, needs a low enough bottom instrument.
- **5-way with doubled lead**: four-way close (or drop 2) plus the lead an
  octave lower in the 5th voice (classic sax section: bari doubles alto 1
  8vb). Strong, unified; the doubling is allowed by the validator.
- **Spreads**: wide voicings for ensemble hits and pads: bass note (root or
  5th) low, guide tones (3rd, 7th) in the middle, tensions on top. Declare
  `technique: "spread"` so the spacing check doesn't fire. Keep wide
  intervals at the bottom, close ones at the top.
- **Constant structures**: the same voicing shape moved in parallel
  (e.g. the same four-note structure under every lead note). Modern, planing
  sound; chord membership is secondary, the structure is the point.
- **Clusters**: seconds stacked under the lead (e.g. 9, 3 next to R...).
  Only in a register above the low-interval limits; striking, use sparingly.
- **Unison / octaves**: the section on the lead (role `unison` / `octaves`)
  for lines too fast or too chromatic to harmonize, and for contrast.

### Quartal voicings and parallel 4ths

The modal-jazz sound: open, ambiguous, modern. Voices evenly spaced, every
part a simple line, and the perfect 4th's low-interval limit (A2) leaves
room down low.

- **Stacked 4ths** (`technique: "quartal"`): perfect 4ths under the lead
  (e.g. D5 / A4 / E4 / B3 over Em7 = b7 / 11 / R / 5). No 3rd, so the chord
  is "suspended": natural on m7, m11, sus and modal passages. Over a plain
  major or dominant chord it loses the 3rd's colour and usually contains
  the natural 11: only on purpose.
- **"So What" voicing** (`technique: "so what"`): three 4ths with a major
  3rd on top (e.g. B4 / G4 / D4 / A3 / E3 over Em7). The 3rd on top anchors
  the harmony, the 4ths below keep it open. Five-voice classic.
- **Parallel 4ths under a melody** (planing):
  - *diatonic planing* (`"diatonic planing"`): the stack follows the scale,
    so a perfect 4th sometimes becomes a tritone. Smooth, modal.
  - *chromatic planing* (`"chromatic planing"`): exact perfect 4ths moved
    in parallel, leaving the key. Hard, "outside"; short passages, fills,
    transitions.
- **When**: modal sections, m7/sus harmony, transitions and fills, and as
  contrast with drop 2 sections. Mixing quartal stacks and tertian voicings
  inside one phrase works if the lead and the bottom voice stay smooth.
- **Pitfalls**: spelling (a stack of 4ths quickly produces double flats or
  sharps: respell per line, see section 6); a quartal stack whose bottom
  note isn't a chord tone needs the bass to define the chord.
- **Validator**: quartal and So What stacks are detected and named.
  Declaring `quartal`, `so what` or a planing technique turns harmonic
  findings into `info` (the structure is the point); consecutive planed
  slices are checked to keep their structure (exactly for chromatic
  planing, within a semitone per interval for diatonic planing).

### Ravel-like colour (impressionist voicings in a jazz context)

Traits commonly attributed to Ravel's harmonic writing that sit well in a
big band. A colour, not a system: use it for ballads, intros, codas, soft
backgrounds and sax/muted-brass sections. Hypotheses to refine by ear;
describe the traits, never quote or reconstruct a specific piece.

- **Extended chords as stable sounds**: maj9, maj7(#11), 6/9, m9, m11,
  sus chords are resting points, not tensions waiting to resolve. Let them
  sit; resolve less, colour more.
- **The major 7th against the root**: voice the maj7 a **half step below
  the root** in the upper voices (e.g. B4 under C5): a soft, bell-like rub.
  Keep it in the upper register, above the low-interval limits. Never the
  other way round (root a minor 9th above the 7th): that's harsh, and the
  validator flags it.
- **Open bottom, rich top**: root and 5th (or root and 9th) wide apart at
  the bottom (bari, bass trombone), an empty middle, then the colour tones
  (9, maj7, #11, 13) close together on top. Declare `technique: "spread"`.
- **Planing**: the whole voicing moved in parallel under a stepwise melody.
  *Diatonic planing* (chord qualities follow the scale) sounds smooth;
  *chromatic planing* (same quality, exact transposition) sounds more
  exotic. Same as constant structures; report it as "planing".
- **Pedal points**: one voice (bari, bass trombone, or an inner voice)
  holds a note while the chords move above it; tonic or dominant pedal.
- **Appoggiaturas**: a non-chord tone **on the strong beat** that resolves
  down by step, often voiced as part of the chord (role `"appoggiatura"`:
  the validator then checks the step resolution instead of membership).
- **Modal colour over functional cadences**: plagal motion (IV-I, iv-I),
  modal mixture (minor iv in major), chords a third apart, lydian (#11)
  and dorian colours rather than strong V7-I. Parallel 4ths or 5ths in the
  upper voices are welcome as colour.
- **Orchestration**: saxes (and doubles, if the band has flutes or
  clarinets), muted brass (cup, Harmon), soft dynamics, middle-upper
  register; avoid thick low voicings. Mark slices `"dynamic": "p"` so the
  validator applies the soft-register checks.
- **Report**: name the colour in the technique ("spread, Ravel colour",
  "diatonic planing") and expect harmonic warnings on purposeful colour
  tones: justify each one in the report.

**Choosing between them**
- *Register*: close voicings in the middle/upper register; open (drop 2,
  drop 2 & 4, spreads) when the lead sits low, so lower voices don't fall
  below the low-interval limits.
- *Instrumentation*: saxes blend well in close and drop 2; trumpets close or
  drop 2 under a high lead; trombones often drop 2 or drop 3, rarely close
  in the low register; full ensemble: spreads and drop 2 & 4.
- *Tempo and line*: fast, busy lines: close, or unison for the fastest
  passages; slow or sustained notes: open voicings, richer tensions.
- *Density*: four parts on a held note, unison on the pickup, back to
  voicings on the strong beat is a normal contrast.

## 3. Non-chord tones in the lead

Harmonize them as **approaches** to the next (target) chord tone, and declare
the `role` so the validator checks coherence instead of chord membership:

- **Chromatic approach** (`role: "chromatic approach"`): the lead is a half
  step from its target; voice the approach note with the target's voicing
  moved by the same half step (all voices parallel).
- **Diatonic approach** (`"diatonic approach"`): the lead is a scale step
  from its target; each voice moves to the next scale note of the target's
  voicing (same shape, scale-wise).
- **Dominant approach** (`"dominant approach"`): voice the approach note as
  part of the dominant of the target chord (V7 of the target, with tensions).
- **Parallel approach** (`"parallel approach"`): same structure as the
  target voicing, moved by whatever interval the lead moves.
- **Passing / neighbour** (`"passing"`, `"neighbor"`): weak-beat notes left
  as is when the voicing reads well; or the section in unison for that note.
- **Appoggiatura** (`"appoggiatura"`): a non-chord tone on the strong beat
  resolving down by step; voice it as part of the chord (see Ravel-like
  colour). The validator checks the step resolution.

Short approach notes resolving by step are recognised even without a role,
but declare it anyway: it makes the report and the intent explicit.

## 4. Tension substitution

Replace a doubled or weak chord tone with a tension, keeping the guide tones
(3rd and 7th) unless the lead has them:

- **9 for 1**: the root is usually in the bass; in the section, play the 9th.
- **13 for 5**: on dominant (and major 6) chords.
- **11 for 3 on minor chords** (m7, m9): the 3rd can go if the 7th stays.
- On dominants, alterations follow the symbol or the context: b9/#9, #11,
  b13 for altered dominants resolving to minor or for tension; 9, 13 for
  plain dominants. Don't mix natural and altered of the same degree.
- **Avoid notes** held against the chord: natural 11 over major and
  dominant (unless sus), b9 over major/minor chords, b13 over m7 (dorian),
  b9 over a half-diminished chord. Fine as short passing notes.
- **Minor 9th** between two voices: avoid when the lower note is a chord
  tone (R, 3, 5, 7), except b9 over the root of a dominant.

## 5. Register and instruments

- Ranges and tone registers: `config/ranges.yaml` (concert pitch, written in
  comments). Keep inner voices in the core register; the lead may go into
  the brilliant register. Avoid sax bottom notes in soft passages; trombones
  below bass-staff C only for the bottom voice.
- Low-interval limits (`config/low_interval_limits.yaml`) matter most for
  trombones, bari and close voicings in the low register.
- Section layout: trumpets in block above, trombones below them (often a
  drop voicing of the same chord, or guide tones); saxes as a section of
  their own (2 altos, 2 tenors, bari) or doubling inside the brass.
- Bari: doubles the lead 8vb in 5-way writing, or takes the root / a low
  guide tone under the section.
- **Exact doublings and unisons** (bari = alto 1 8vb once alto 1 is
  written, tenors on the trumpets' line, a unison soli): `copy_passage`
  with a spelled interval (`"-P8"`), one undo step, range-checked. It
  copies notes and marks, not dynamics: add those with `write_dynamics`.
  Inside a voicing, where the doubling is one voice among others, write
  it with the rest in `write_section`.
- **Trombone 4 is always a bass trombone**, whatever instrument the score
  staff says: validate it as `bass_trombone`, and use its low register
  (roots and bass lines down to Bb1) so trombones 1-3 can stay above
  bass-staff C.
- **Sections together** (tutti, backgrounds):
  - Double on purpose or not at all: a whole section or a whole line may
    double another (unison or octave), bari and bass trombone may share the
    bass note. One voice landing on another section's note for a single
    chord thins the voicing: move it.
  - Nobody above the lead, whatever the section, except on the melody an
    octave up (see also the wide-melody exception below).
  - Tensions can be doubled in octaves, but not low: keep 9, 11, 13 and
    alterations out of the bottom of the trombones and the bari (about E3
    and below) when another section already has them. Half steps inside a
    closed voicing are fine, often unavoidable.
- Don't let 2nd trumpet go as high as lead, 3rd as high as 2nd, etc.
- **Exception, wide melodies**: when the lead spans a large range (about
  an octave and a half or more) and dips below where the section can
  voice under it, a voice may go briefly **above the lead** instead of
  dropping out or falling below its range. Only with the dynamics to
  match: mark the crossing voices softer than the lead (e.g. lead *mf*,
  others *p*) so the melody still comes through. Report each crossing and
  its dynamics; the validator's `crossing` warning is then justified.

## 6. Horizontal coherence (each part must read well)

- Inner voices move mostly by step or common tone; a leap above a 5th
  needs a reason. Prefer keeping common tones over re-voicing, except
  where that repeats a note in jazz (see repeated notes below).
- Spell each line for the player: sharps going up, flats going down, no
  augmented 2nds or diminished 4ths in a part when a respelling avoids them;
  don't respell the same note in a row.
- Avoid two large leaps in the same direction; follow a leap by a step back.
- Avoid voice crossing and overlaps between adjacent parts (see the
  wide-melody exception in section 5).
- Repeated notes depend on the style (ask if the style isn't clear):
  - **Jazz** (swing, ballad, bebop, Latin jazz): avoid repeated notes in
    a part whenever possible. Move the voice to another chord tone or
    tension (re-voice, swap degrees between voices) so every part keeps
    moving like a line. When the lead moves, the inner voices move too;
    keeping a common tone is a last resort here, not the default.
  - **Funk / pop**: repeated notes are acceptable, especially where the
    lead itself repeats a note (rhythmic unison hits, riffs).
- Ties across beats only where the lead ties.
- Follow the lead's rhythm (soli) unless the texture is deliberately
  different (pads, backgrounds).

## 7. Report format

After writing, one line per slice, then a short list of uncertain spots:

```
m.1 beat 1: Dm9 drop 2 — F5 / C5 / A4 / E4 (m3 / b7 / 5 / 9)
m.1 beat 2.5: chromatic approach to G13 — ...
```

- Beats from offsets: in x/4, beat = offset × 4 + 1 (offset "3/8" = beat 2.5).
- Name the technique and the role; give the degrees (the validator's
  `degrees` field) so choices can be checked at a glance.
- List the validator warnings kept on purpose and why.
- End with "to check by ear first": the 2-4 places where the hypothesis is
  most uncertain (dense clusters, low register, unusual tensions).
