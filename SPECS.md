# SPEC: Live MuseScore ↔ Claude bridge for big band arranging

## Goal

Build a tool that lets me keep a score open in MuseScore Studio and ask Claude
(in Claude Desktop or Claude Code) to read and write passages in it live —
primarily to harmonize a lead melody into 3–4 additional voices following jazz
big band arranging principles (four-way close, drop 2, drop 2&4, spreads,
approach-tone techniques, tension substitution, low-interval limits, ranges).

The model does the musical thinking. This project provides:
1. reliable tools to **read** and **write** passages in the open score,
2. a **validator** that checks a proposed voicing before it is written,
3. an **arranging-rules reference** the model consults at runtime.

## Architecture

```
Claude Desktop / Claude Code
        │  MCP (stdio)
        ▼
Python MCP server  ── validator (pure Python, unit-tested)
        │  WebSocket, localhost only
        ▼
QML plugin running inside MuseScore Studio 4.6.x or 4.7.x
        │  MuseScore Plugin API
        ▼
Open score
```

## Hard constraints

- **Target MuseScore Studio 4.6.x and 4.7.x** (D18). The
  WebSocket plugin API is present in both GUIs (it is absent in 4.7's
  `--extension` context). On startup the plugin must check for
  `api.websocketserver` and show a clear error message if it is missing,
  instead of failing silently. Version-specific action names (undo) are
  chosen by version.
- WebSocket server binds to **127.0.0.1 only**, default port 8765, configurable.
- **Every write is one undoable step** (wrap edits in `curScore.startCmd()` /
  `curScore.endCmd()` or whatever the 4.6 API requires — verify). A bad
  harmonization must be removable with a single Ctrl+Z.
- Never construct Tie objects by hand — this is reported to crash MuseScore
  with no crash report. Use MuseScore's own `tie` command/action instead.
- No calls to the Claude API or any network service besides localhost. Usage
  goes through my Claude subscription via the MCP client.

## Prior art — check first

Before writing code, study these and decide whether to fork or start fresh:
- `ghchen99/mcp-musescore` (QML WebSocket plugin + Python MCP server)
- `ivanlyf0712/mcp-musescore-extended` (fork with fixes, documents 4.7 breakage
  and the tie crash)

Check their licenses before reusing code. Verify every Plugin API call against the official
docs and these repos rather than from memory — the API differs between 3.x and
4.x and has undocumented quirks.

## Data model (JSON over the wire)

Use model-friendly representations; the Python side converts.

- **Pitch:** scientific pitch notation with correct spelling, e.g. `"Bb4"`,
  `"F#3"`, `"Ebb5"`. Python converts to MIDI pitch + MuseScore TPC (tonal pitch
  class) so enharmonic spelling is preserved. Implement and unit-test the
  conversion both ways.
- **Pitch level:** all pitches in tools are **concert pitch**. The plugin
  handles transposing instruments (trumpets, saxes) — verify how the API
  exposes concert vs written pitch (`pitch`, `tpc1`, `tpc2`) and test with a
  Bb trumpet and an Eb alto staff.
- **Duration:** fraction of a whole note as a string (`"1/4"`, `"3/8"`), plus
  `dots` if needed. Tuplets: `"tuplet": "3:2"` on each event inside one,
  with the written (nominal) value as `duration` (M12, D25).
- **Position:** measure number (1-based, as shown in MuseScore) + beat offset
  as a fraction of a whole note from the start of the measure.

Example event:
```json
{ "measure": 2, "offset": "1/4", "duration": "1/8",
  "pitches": ["Bb4"], "tied_from_previous": false }
```
`pitches: []` means a rest.

## MCP tools

1. **`ping`** — confirm plugin connection; return MuseScore version and score title.
2. **`get_score_info`** — parts/staves (name, instrument, transposition,
   index), key signature(s), time signature(s), measure count, tempo marks.
3. **`get_selection`** — what I currently have selected (staves + measure range),
   so I can say "harmonize the selection".
4. **`read_passage(staff, start_measure, end_measure, voice=null)`** — events
   as above, plus **chord symbols** in the range with their positions and raw
   text (e.g. `"Dm7"`, `"G7(b9)"`, `"Cmaj7#11"`). Parse chord symbols in Python
   into root + quality + extensions; keep the raw text too.
5. **`write_passage(staff, start_measure, end_measure, voice, events, mode)`** —
   `mode` = `"replace"` (clear range in that staff/voice, then write) or
   `"fail_if_not_empty"` (default). One undo step. Return what was actually
   written, read back from the score.
6. **`validate_voicings(proposal)`** — runs the validator (below) without
   touching the score. Input: for each vertical slice, the pitches from top to
   bottom with the instrument for each, plus the chord symbol in effect.
7. **`undo`** — trigger MuseScore's undo once.
8. **`write_chord_symbols(staff, start_measure, end_measure, symbols, mode)`**
   (M6) — `symbols`: `[{"measure", "offset", "text"}]`, text in **concert
   pitch** (`"Bbmaj9(#11)"`, `"Gm11"`, `"Bbmaj7/D"`). Each text is parsed in
   Python first and refused if unreadable. `mode` = `"replace"` (remove the
   chord symbols of that staff in the range, then write) or `"merge"`
   (default: add, replacing only a symbol at the same position). Optional
   `play: false` per symbol or per call, if the API allows it (verify). One
   undo step. Returns the symbols read back from the score.
9. **`write_dynamics(staves, start_measure, end_measure, marks, mode)`** (M6) —
   "nuances" asked for in the prompt (e.g. "trumpets 2–4 *p*, lead *mf*").
   `staves`: one or more staff indexes, all written in **one** undo step.
   `marks`: `[{"measure", "offset", "dynamic"}]` with `dynamic` one of
   `pppp`…`ffff`, `fp`, `sf`, `sfz`, `sffz`, `rfz`, `fz`. Hairpins:
   `{"measure", "offset", "hairpin": "cresc" | "dim", "end_measure",
   "end_offset"}`. `mode` = `"merge"` (default) or `"replace"` (remove the
   dynamics and hairpins of those staves in the range first). Returns the
   marks read back from the score.
10. **`read_passage`** (extended in M6) also returns the dynamics and hairpins
    of the staff in the range, so writes can be verified and the validator
    can take the `dynamic` of each slice from the score.
11. **`add_measures(count)`** (M9) — append `count` empty measures (1–200)
    at the end of the score, in the time signature in effect there, as one
    undo step. Returns the new measure numbers and the new measure count,
    read back from the score.
12. **`apply_structure(sections, labels=true)`** (M10) — lay out the form
    of a tune before writing music: `sections` = `[{"name": "Intro",
    "bars": 8}, {"name": "Verse 1", "bars": 9}, ...]` (`name` optional).
    Sections start at measure 1 (a pickup measure 0 is left alone). The
    score gets exactly that many bars: empty bars appended at the end, or
    removed from the end (refused, nothing changed, if a bar to remove
    holds notes or text). A double barline ends each section, a final
    barline ends the last one; other double/final barlines are reset to
    normal (repeats are left alone unless given, tool 19). With `labels`, every
    rehearsal mark in the score is replaced by one per section, with its
    name, or A, B, C... when it has none. One undo step. Returns each
    section's measure range, read back from the score.
13. **`get_score_info`** (extended in M10) also returns the non-normal end
    barlines and the rehearsal marks, so the structure can be read back.

Support both layouts:
- **one staff per instrument** (normal big band score), and
- **several voices in one staff** (sketch/piano-style reduction).

Planned (M11–M27, D20; each verified against the 4.6.5 and
4.7.7 sources before coding, and given its own decision entry when built):

14. **`write_section(start_measure, end_measure, parts, mode)`** (M11) —
    `parts`: `[{"staff", "voice", "events"}]`, same event format and
    semantics as `write_passage`, for several staves (or voices of one
    staff) at once. Everything is checked before the score is touched;
    all of it is **one** undo step. Returns the read-back per part.
15. **Tuplets in `write_passage` / `write_section`** (M12, D25) — an event
    may carry `"tuplet": "3:2"` like the read format, whose `duration` is
    the written value (three `1/8` with `"3:2"`, at offsets 1/12 apart, =
    one `1/4` triplet); consecutive events with the same tuplet in one bar
    are cut into whole tuplets that must fill their span exactly. Reading
    already reports them.
16. **`copy_passage(src_staff, dst_staves, start_measure, end_measure,
    interval, mode, voice=1, range_check="refuse")`** (M13, D26) — copy
    notes (with ties, articulations, tuplets, fermatas, and slurs since
    M14) to other staves,
    transposed by a spelled interval (`"P1"`, `"-P8"`, `"+M3"`), one undo
    step. Range-checked against the destination instrument
    (`config/instruments.yaml`); out of range refuses unless
    `range_check="warn"`.
17. **Slurs** (M14, D28) — `read_passage` reports slurs (`{"measure",
    "offset", "end_measure", "end_offset"}`, the end being the **start of
    the last slurred note**); `write_passage` (`slurs`) and each part of
    `write_section` accept them, so harmony voices take the lead's
    phrasing in the same undo step.
18. **`write_text(staves, start_measure, end_measure, marks, mode,
    system=false)`** (M15, D29) — staff/technique text: mutes ("Cup",
    "Harmon", "Straight", "Open"), "Solo", "Soli", "To Flgn."...; with
    `system`, text for the whole band ("Straight 8ths", "Swing"), shown
    once above the score and in every part. `read_passage` reports them.
    Playback: mutes and "Open" on brass; swing texts have no effect.
19. **`apply_structure`** extended (M16, D31) — sections may carry `repeat`
    (`{"times": 2, "endings": [[1], [2]], "ending_bars": 1}` → repeat
    barlines + voltas; `bars` counts the written bars, endings included)
    and `marks`: `"segno"`, `"coda"`, `"to_coda"`, `"fine"` and one jump
    (`"dc"`, `"ds"`, each also `_al_fine` / `_al_coda`), or
    `{"type": "to_coda", "bar": 6}` for a given bar of the section. Once a
    section has one of these fields, all the score's repeats, endings,
    markers and jumps are replaced; otherwise they are left alone.
    `get_score_info` reports them, with the playing time.
20. **`insert_measures(before_measure, count)`** (M17, D32) — insert empty
    bars (1–200) in the middle of the score, one undo step, parts included.
    Ties over the insertion point are removed; the reply gives the new
    measure numbers and says what happened to the signs found there.
21. **`get_part_layout(parts=null)`** (M18) — for each part (and the full
    score if asked): pages, systems (first/last measure, multi-measure
    rests), existing line/page breaks, and **layout findings** from a
    pure-Python checker (see "Part layout checker" below).
22. **`apply_part_layout(part, breaks="auto", mode="keep")`** (M19) — write
    line/page breaks in **one part** (not the full score), as one undo step:
    given ones, or `"auto"`: plan by the checker's rules, try the plan in
    MuseScore, learn what doesn't fit, plan again (bounded), and write the
    best layout found, or nothing if the part can't be improved. Centers the
    section bar numbers again. Returns the new layout and the remaining
    findings.
23. **Validator, across sections** (M20, D34) — slices may hold voices from
    several sections (saxes + brass), each checked as its own voicing; new
    checks: isolated unisons between sections (a doubled line or section
    is on purpose), a voice above the lead (the lead trumpet unless `lead`
    says otherwise), tensions doubled in octaves in the low register.
24. **Validator, rhythm alignment** (M21) — `validate_passage(lead_staff,
    staves, start, end)` reads the score and warns when harmony attacks
    don't match the lead's where the passage is meant to be homophonic.
25. **Instrument mapping** (M22, D38) — `get_score_info` returns, per staff,
    the `config/ranges.yaml` instrument it maps to (`range_instrument`, from
    `config/instruments.yaml`); `validate_voicings` accepts staff indexes
    instead of names and instruments, for the voices and the lead.
26. **`get_score_overview(start_measure=null, end_measure=null)`** (M23, D37)
    — who plays where: per section, the staves with nothing to play; per
    staff, the bars with notes, slashes or repeat signs and the empty ones;
    chord symbols per bar (concert pitch); time, key and tempo changes.
    Compact, so the model finds empty backgrounds without reading every
    staff. From a part's tab it is put together from the parts: names
    instead of staff indexes, instruments without a part missing.
27. **Audit log** (M24) — every write appends its report (and the
    voicing summary the model gives, if passed in `note`) to a log file
    next to the score (`<score>.claude-log.md`).
28. **`render_passage(start, end, part=null)`** (M25) — PNG of the
    passage via the MuseScore command line (local, no network), returned
    as an image so the model can check engraving.
29. **`import_midi(path, staff, start_measure, quantize)`** (M27) — write
    a MIDI fragment (e.g. from an audio-to-MIDI tool) into a staff,
    quantized to a grid, through the `write_passage` path.

30. **`analyze_hits(start, end, wind_staves=null)`** (M28, pure Python
    on read data) — find the ensemble figures a drummer must catch: attacks
    shared by enough winds (thresholds in `config/drums.yaml`), classified
    as kicks (short/accented), long hits, set-up candidates (a hit after
    rests, or on an anticipation), section-wide unisons; plus dynamics and
    style changes. Returns a per-bar plan for the drum part.
31. **`write_drum_part(staff, start, end, plan, mode)`** (M29) — write a
    readable big band drum chart (or other percussion staff) from that
    plan, one undo step: time slashes in bars without figures, made by
    MuseScore's own Tools → Fill with slashes (`slash-fill`); ensemble
    figures as rhythmic slashes with accents/staccato/marcato, written
    above the staff, the rest of the bar in slashes; style text
    ("Swing", "Latin", "Shuffle", "Ballad — brushes", "Time"), "Fill" in
    the bar(s) before a section, "Setup" before big hits; the winds'
    dynamics and hairpins; rehearsal marks come from the score. The plan
    can be edited by the model or me before writing. Percussion staves
    other than drum set (congas, aux) get the same figures-and-slashes
    treatment when asked.
32. **`regroup_rests(staves=null, start=null, end=null)`** (M18) — rewrite
    badly grouped rests by the rule "Rests inside a bar" below, and turn
    silent bars into one full-measure rest, in the main score, one undo
    step, read back. Never touches notes, chord symbols or texts. (Replaces
    the `clean_rests` planned for M19.)
33. **`number_section_bars(parts=null, start=null, end=null)`** (M19) —
    write the bar numbers within each section above repeated bars (measure
    repeats, slashes) of the rhythm section parts, one undo step. They exist
    only in the parts, not in the main score, so the tool takes part titles
    rather than staves. Running it again replaces its own numbers instead of
    adding a second set; numbers typed by hand are left alone, and reported
    when wrong.
34. **`hide_chords_on_rests(staves=null, start=null, end=null)`** (M18) —
    make chord symbols over rests invisible by the rule in "Part layout
    checker", one undo step, read back. May edit the main score. Hidden
    symbols stay in the score and `read_passage` still returns them. It
    lists what it hid, and any symbol already hidden where the player now
    has notes or slashes (reported, not shown again automatically).
35. **`number_measures(parts=null)`** (M19) — show measure numbers in every
    part by the rule "Measure numbers" below and hide the others, one undo
    step, read back. MuseScore's own numbers; the main score is unchanged.
36. **`texts_below_staff(parts=null)`** (M19) — move the texts for the player
    below the staff in the parts by the rule "Texts" below, one undo step,
    read back. The main score is unchanged.
37. **`hide_texts_on_rests(parts=null)`** (M19) — make system texts over a
    part's rests invisible in that part by the rule "System texts over rests"
    below, one undo step, read back. The main score is unchanged.
38. **`title_sections(titles=null)`** (M19) — a boxed letter and a title beside
    it at each section start, in the score and the parts, one undo step, read
    back. Names found in the boxes become titles, and letters A, B, C... take
    their place. `titles` sets or changes titles by measure.
39. **`remove_repeated_texts()`** (M19) — take out of the staff texts what the
    system text or the title at the same place already says, by the rule
    "Repeated texts" below, one undo step, read back. Edits the main score.
40. **`use_fonts()`** (M19) — put the score and all its parts in the fonts of
    `config/layout.yaml` by the rule "Fonts" below, one undo step, read back.
    Refused, with nothing changed, when a font isn't installed.
41. **`unify_notation()`** (M19) — write texts, chord symbols and +/o signs the
    same way in the score and all its parts, by the rule "Notation" below, one
    undo step, read back.
42. **`use_common_time()`** (M19) — draw 4/4 as C and 2/2 as a barred C in the
    score and all its parts, one undo step, read back. Only after the user
    agrees to the suggestion.
43. **`write_fills(lengths?)`** (M19) — slashes and chord symbols for the fills
    of wind parts, in the score and the parts, one undo step (rules below).
44. **`proofread_score(start_measure=null, end_measure=null, staves=null, comments="warnings")`**
    (M30, D35, D39) — one pass over the main score that lists likely mistakes
    for me to check, each with bar, beat, staff, severity and a one-line
    reason, and writes them as short red comments under the notes concerned
    ("Clash with G4, Trumpet 2?"): `comments` = `warnings`, `all` or `none`.
    One undo step; a new pass replaces the comments of the bars and staves it
    covers. Comments are in the main score only, never in the parts, and no
    other tool sees them. Never fixes anything. Trumpets, saxes and trombones.
    Checks:
    - **suspect notes:** foreign to the chord symbol and not explained as
      an approach or passing tone, or a lone clash with a section that
      otherwise agrees, or a semitone off a player who doubles the line
      before and after;
    - **section mismatch:** players attacking together with different
      articulations, dynamics, hairpins or slurs;
    - **mutes and doubles:** a mute never opened, or too little rest to
      put it in, take it out or change instrument;
    - **breath:** wind phrases too long without a rest, at the tempo in
      effect;
    - **range:** notes outside `config/ranges.yaml`.

    Thresholds and severities in `config/proofread.yaml`, mine to correct.
45. **`write_rhythm_hits(staves, start, end, plan, mode)`** (M31, D35) —
    the plan of `analyze_hits` (tool 30) for piano, guitar and bass: the key
    brass section hits as rhythmic slashes with their articulations and
    dynamics, the rest of the bar in slashes, chord symbols kept. Proposed
    first, written only once I agree, one undo step. Bars where the player
    already has written notes are left alone and reported.
46. **`align_sections()`** (M19) — section letters and titles of a line at the
    same height in the score and all the parts, by the rule "Section letters
    on one line" below, one undo step, read back. Returns the titles that are
    still too long.
47. **`match_section_pages()`** (M19) — the parts of a section get the same pages
    and lines where it works, by the rule "Same pages in a section" below, one
    undo step per part, read back. Returns where the pages still differ.
48. **`write_comments(comments, clear=false)`** (M30, D39) — red comments of
    Claude's own at given notes, or remove all of them; one undo step. Only
    comments written by tools 44 and 48 are ever removed.
49. **`prepare_conductor(paper=null)`** (M33, D40) — the main score laid out for the conductor,
    by the rules of "Conductor's score" below, one undo step, read back. The parts
    don't change, except where a dragged text's copy moves (`parts_relaid`). Replaces
    the line and page breaks of the main score. Staff and system texts with a
    negative minimum distance (left by a drag, which lets them into the staff) get
    the style's: `dragged_texts_reset` (D47).
50. **`piano_staves()`** (M34, D41) — piano parts on one treble staff, by the rule "Piano on
    one staff" below, one undo step, read back. Returns the slashes turned into rests and
    the lines that still show an empty bass staff.
51. **`simplify_keys()`** (M35, D42) — readable spellings in the parts of transposing
    instruments, by the rule "Written keys" below, one undo step, read back. Concert pitch never
    changes. Returns the notes and chord symbols before and after (written pitch), and the parts
    whose key has to be changed by hand.
52. **`announce_mutes()`** (M36, D43) — "To cup", "To Harmon"... on the rests before a
    muted entry, by the rule "Mutes announced" below. Main score and parts, one undo step.
53. **`place_chord_symbols()`** (M37, D44) — chord symbols only where they are read, by the rule
    "Where chord symbols are shown" below: the main score and each part separately, one undo
    step, read back.
54. **`get_preferences()`** (M38, D48) — the user's preferences, the file they are stored
    in, what is in effect and every choice. No MuseScore needed.
55. **`set_preferences(fonts, chord_style, conductor_paper, conductor_chords,
    conductor_bars_per_page, measure_numbers_every, steps_off, style, export_style_confirmed, clear)`**
    (M38, D48) — stores preferences outside the repository
    (`~/.musescore-bridge/preferences.yaml`), laid over `config/layout.yaml` at every
    call: fonts (petaluma, musejazz, leland), chord-symbol style (jazz, standard,
    as_typed), the conductor's paper and the staves with chord symbols there, and a
    target music style added to the arranging rules. The score doesn't change.
    Added by M39 (D49): the conductor's bars per page (4-12), measure numbers in the
    parts every 2, 4 or 8 bars, `steps_off` (export steps the user skips: write_fills,
    place_chord_symbols, announce_mutes, texts_below_staff, number_section_bars,
    piano_staves; `get_part_layout` then no longer blocks on what they would fix), and
    `export_style_confirmed`. `get_preferences` also returns `guidelines`: the style of
    the parts and of the conductor's score in plain words.

Tools that only change parts (22, 33, 35, 36, 37, 47) and `get_part_layout` work
whichever tab is in front. Tools that change the main score (32, 34, 38, 39, 40, 41, 42, 43, 46, 49, 50, 51, 52, 53) need its
tab in front.

## Conductor's score (M33)

Settings in `config/layout.yaml`, `conductor`. Same fonts, texts, titles and chord
symbols as the parts (the other tools write them in the main score).

- **Page:** A3 landscape (A4 when I ask for it), printed two-sided and bound on the left. The title and
  authors are alone on page 1 (blank without them), so all pages of music have the same room,
  pages 2-3 are the first opening and pages turn after 3, 5, 7...
- **One system per page**, 8 bars or so, up to 12 to keep a section on one opening.
- **Page turns** at the end of a section; else 8, then 4 bars into one. A solo may be
  cut: the conductor doesn't play it.
- **Size:** the largest staves with which every page fits, the same on all pages. Empty staves
  are shown too, so every page has the same staves.
- **Every bar is numbered**, above the top staff and above the piano only, in small figures
  (6 pt). A number is never on or above a chord symbol: it stays near the staff, and the chord
  symbols of the main score rise if they must. It is at the start of its bar in page view and
  in continuous view.

## Part layout checker (M18–M19, pure Python)

Input: a part's layout read from MuseScore (pages → systems → measure
ranges, multi-measure rests, breaks) plus the score's structure (rehearsal
marks, double barlines, sections) and per-bar content of that part (notes,
rests, slash notation, chord symbols). Output: findings (severity, where,
message) and proposed breaks. Rules, thresholds in `config/layout.yaml`
(mine to edit):

Rules 1–5 are in order of preference: when two conflict, the lower number
wins.

1. **An instrument's chorus stays on one page.** A chorus ("Tb chorus"
   or similar text, with slashes and the chord progression) is never split
   across pages, even if that leaves white space on the page before →
   warning, with a proposed page break before it. If it cannot fit on one
   page: two facing pages, with no turn inside.
2. **Section starts near a line end:** a section (rehearsal mark / double
   barline) never starts with fewer than 2 bars left in the system →
   warning, with a proposed line break before the section. Exactly 2 bars
   left is allowed.
3. **Page turns and sheet changes:** the player needs rests there. The
   parts are printed single-sided and the stand holds two pages side by
   side: sheets change after pages 2, 4... (configurable, for double-sided
   printing). In these rules "turn" means either. A turn needs 2 bars
   of rest in a row (configurable) before it, after it or across it;
   otherwise → warning, and the page break moves to such a rest, ending a
   line early if needed. When no rest can take the turn without leaving a
   nearly empty page (a drum part that always plays) → info only.
4. **Bars per line:** as much as possible, a multiple of 4 bars per
   system, counted from the section start (sections are typically a
   multiple of 8 bars). Exceptions: an anacrusis, or a section with an odd
   number of bars. A 9-bar section is 5 + 4 by default, or a single line
   when its bars are light (slashes, rests, long notes). Light bars go 8 to
   a line, one written bar in four allowed, counted from the section start;
   the line is locked when MuseScore would wrap it. Light bars spread over
   two lines → info. The last 2 or 3 bars of a section after full lines (a
   second ending) have their own line. Multi-measure
   rests count as their real number of bars (8 bars' rest + 4 written
   bars = 12).
5. **Other preferences:**
   - keep any other section together when it fits on one page (or one
     spread with no turn inside) → warning if a turn splits it;
   - start sections at the beginning of a system when that does not leave
     the previous one too sparse → info, with a proposed break;
   - avoid sparse systems: a last system with fewer than N bars, or a
     system stretched with 1 bar while others have 4+ → info;
   - no nearly empty page (fewer than 5 lines, configurable) except before a
     chorus that must stay on one page, and no single line on the last page
     → info; otherwise as few pages as possible, evenly filled.

Breaks and locked lines already in the part are kept unless `mode` =
`"replace"`.

**Verdict:** `get_part_layout` returns `export.ready`: true when no warning
is left (`info` findings don't block), and what blocks otherwise. The skill
**prepare-for-individual-export** (`.claude/skills/`) runs the rewrites
(`write_fills`, `hide_chords_on_rests`, `regroup_rests`, `title_sections`,
`remove_repeated_texts`, `unify_notation`, `announce_mutes`, `simplify_keys`, `use_fonts`, `hide_texts_on_rests`, `texts_below_staff`,
`number_measures`, `number_section_bars`, `piano_staves`, then `apply_part_layout` on each part that needs it, keeping existing breaks, `match_section_pages`, `align_sections` and `prepare_conductor`),
reads again, and says whether the individual parts can be exported. It never
exports.

These content checks run **before** the break rules, in this order, because
they change how much room the bars take:

- **Chord symbols over rests:** they are hidden (made invisible, never
  deleted), in the main score if needed. Symbols that should be hidden →
  warning; `hide_chords_on_rests` fixes them.
  - Rhythm section: hidden over a rest of more than 4 consecutive silent
    bars, for the whole rest. Over 4 bars or fewer they stay visible, and
    those bars may then stay ungrouped.
  - Winds: never visible over silent bars, whatever the length. Slash bars
    (a chorus) are not rests and keep their symbols, and so does a bar
    that has both notes and rests.
- **Fills (winds):** a text that starts with "fill" or "fills" in a wind part is
  a short improvisation. The player sees the chord symbols (the one already
  sounding at the start, then each change), taken from the rhythm section
  when the staff has none, and slashes on the whole beats left empty.
  Written notes stay. "fill" goes to the end of its bar; "fills" to the
  player's next note or the end of the section; a fill that already has slashes
  keeps its length. Missing → warning; `write_fills` fixes it.
- **Chord symbols agree, winds:** a wind only needs the symbols on its slashes,
  so none over written notes is not a difference; nor is the chord already
  sounding written again.
- **Where chord symbols are shown:** in the conductor's score, on the piano and the lead sax (the
  first sax) only, solos of the others included. In a wind part, only over slashes: solos and
  fills. Rhythm section parts keep theirs. Over written notes in a wind part → warning;
  `place_chord_symbols` fixes it. Symbols hidden by hand are not shown again.
- **Rest bars regroup:** consecutive empty bars of a part must show as one
  multi-measure rest. Duplicating or editing bars in the main score can
  leave bars that are silent but do not regroup (e.g. separate rests
  instead of a full-measure rest, leftover rests in another voice) →
  warning, giving the bars and what prevents the grouping; `regroup_rests`
  fixes them. Groups still split where the player needs it: section
  starts, endings, time, key or tempo changes, and text or cues meant for
  that part.
- **Rests inside a bar:** grouped by beat or by several beats. A rest that
  starts off the beat stops at the next beat: an eighth note is never
  followed by a half rest, nor a sixteenth by a quarter rest. An eighth note
  alone on beat 1 is followed by an eighth rest, then quarter + half, or
  dotted half. Two quarter rests on the first or last two beats are a half
  rest; a half rest on beats 2-3 is not used in a 4-beat bar, and is accepted
  in bars of 5 beats or more. A silent bar is one full-measure rest. The
  write tools fill gaps by the same rule.
- **Section letters and titles:** each section has a boxed letter exactly on
  its first barline and, to its right, its title without a box. A name in the
  box → warning; `title_sections` fixes it. The title says who or what
  (Intro, Congas chorus); the style (Latin, Swing) is a system text.
- **Repeated texts:** a staff text doesn't repeat the system text or the title
  at the same place. Beside "Swing, laid back", "Swing, congas" becomes
  "congas" and "Swing" is hidden, never deleted. Only whole phrases count, so
  "Swing feel" stays → warning; `remove_repeated_texts` fixes it.
- **Tempo:** given in the beat of the meter: a half note in 2/2, a quarter in
  4/4, a dotted quarter in 6/8 or 12/8 → warning, corrected by hand.
- **Time signatures:** the sign shown says the real meter (C only for 4/4,
  barred C only for 2/2, custom numbers that match), each change is shown, the
  staves agree, and each bar is as long as its time signature says, except a
  pickup, the last bar that completes it, and a bar split in two → warning,
  corrected by hand. 4/4 written in numbers → `suggestions` proposes C, and a
  barred C for 2/2: never blocks, and `use_common_time` runs only on a yes.
- **Notation:** the same thing is written the same way everywhere
  (`texts` and `chords` in `config/layout.yaml`) → warning; `unify_notation`
  fixes it.
  - Texts start with a capital, except cresc., rall. and the like. A mute is
    its name alone ("Harmon", not "harmon." or "Harmon mute"). Texts that
    differ only by case, spaces or punctuation take the most frequent form.
  - Minor chords are C-7, not Cm7. Half-diminished chords are C07 (barred circle), diminished ones Co7
    (circle), and alterations go from the highest to the lowest, without
    commas, "7(b13b9)": MuseScore stacks the first one on top. Major
    sevenths are C^ (a triangle alone) and C^9. Also when `write_chord_symbols` writes
    them.
  - Altered 9ths, 11ths and 13ths (b9, #9, #11, b13) are always in parentheses, at the
    end: G7b9sus4 is G7sus4(b9), C13#11 is C13(#11). An altered 5th outside them stays
    (C7#5(b9)); C07 keeps its b5 inside the sign.
  - A sus chord with alterations is not stacked (the symbol's "do not stack
    modifiers"): MuseScore stacks every modifier, so the 4 of sus4 would be drawn
    small, on top of the (b9). G7sus4(b9) reads on one line (D46).
  - "Saxophone" is "Sax." in the instrument name at the top of a part
    (`part_names`). The main score keeps its names.
  - "+" and "o" stacked on one note become one sign, bottom first: "o" over
    "+" → "+/o", "+" over "o" → "o/+". The "o" may be MuseScore's Open or Harmonic
    symbol. When the user says that all the pairs of a score are meant one way,
    `unify_notation(mute_signs="+/o")` turns the others around.
- **Mutes announced (brass):** wherever a player has a mute, "To cup" (its name, or "To mute") stands
  earlier, on the first rest after the last notes played without it. From one mute to
  another too, and from bar 1 when the first entry is muted, unless it is in the first bar. Missing → warning;
  `announce_mutes` fixes it.
  - Enough already: a "To ..." anywhere on those rests, or the mute itself written over the rests in a bar
    before the entry. The same mute written again is a reminder.
  - Existing texts don't move. Reported by `announce_mutes`, never a warning: no rest of at least a quarter (`mute_notice`)
    before the mute, a "To ..." that names another mute or comes before the last notes without it.
- **Written keys (transposing instruments):** the part is in the key with the fewest
  sharps or flats: concert F# is Ab for a trumpet (4 flats), not G# (8 sharps). 6 sharps or 6 flats:
  as MuseScore has it. The concert score keeps its key and its spellings.
  - A key of 7 → warning, corrected by hand: staff/part properties, "Prefer sharps or flats
    for transposed key signatures", Auto.
  - No written note has a double sharp or flat → warning; `simplify_keys` fixes it.
  - Where the written key is not the plain transposition but its enharmonic, notes
    follow the chord symbol in effect, whose root is the key's own note, else not Fb, Cb, E# or B#,
    else the closest to the key: E7 with A B C, not Fb7 with Bbb Cb Dbb. The chord symbols of the
    part too → warning; `simplify_keys` fixes it.
  - A tied note keeps the spelling of the first one. Other spellings stay as written.
- **Same pages in a section:** saxes, trumpets and trombones (configurable)
  usually play together, so their parts look roughly the same: same page starts first,
  then same lines. Never at the cost of one more page, a split
  chorus, a section start, a page turn or a nearly empty page (unless a chorus
  follows it). A soloist may follow the others on the first pages only. Not
  always possible: never a warning.
- **Section letters on one line** are always at the same height, with their
  titles. A title that runs into the next letter pushes it up: the
  multi-measure rest under it is widened if no line changes; else fewer
  sections go on that line, or the title is shortened (the same in all
  parts), no more than needed. Different heights → warning; `align_sections`.
- **Fonts:** one family in the score and all its parts, for the music, the
  titles, instrument names, texts, section letters, numbers and chord
  symbols; a text's own font is replaced, its size, bold and italics stay.
  Default: Petaluma, with Petaluma Script for the letters and
  Bandstand Text (`fonts/`) for the signs in texts and chord symbols. Alterations in chord symbols are stacked, and the
  bass of a slash chord is set lower, to the right. Roman numerals,
  figured bass, tablature and fretboard digits keep their special fonts.
  Not read by `get_part_layout`: `use_fonts` checks and fixes it.
- **System texts over rests (every part):** a system text ("to Latin") over
  a bar where the part is silent is pointless, and splits the rest. It is
  hidden in that part, never deleted, and the silent bars regroup. On the
  first bar of a section it stays. Visible → warning; `hide_texts_on_rests`
  fixes them, and reports a hidden text that nothing replaces before the
  player's next entry. The main score keeps them.
- **Texts (every part):** style changes, mutes, playing
  techniques and other staff or system texts are below the staff. Section
  titles (rehearsal marks) stay above, and so do tempo marks, chord symbols
  and bar numbers. In the drum kit, system texts (Latin, Swing) go below too, but its
  own staff texts are left alone (configurable): one above the staff may
  point at a line, like "cowbell". Above → warning;
  `texts_below_staff` fixes them. The main score keeps its own placement.
  A text below the staff with a negative minimum distance (left by a drag in
  the main score) is drawn on the lines: same warning, and `texts_below_staff`
  gives it the style's distance and height (D45).
- **No text on the staff lines (every part and the conductor's score):** a
  visible staff, system, technique or expression text, rehearsal mark, tempo
  mark or chord symbol drawn at least 0.4 sp into the band between the top and
  bottom lines → warning (`texts_on_staff`), whatever the cause. Measured on the
  layout. The tools fix a text dragged there (`texts_below_staff` in the parts,
  `prepare_conductor` in the conductor's score); any other one is moved by hand (D47).
- **Measure numbers (every part):** shown at section starts, every 4 bars
  from there (configurable; the user's `measure_numbers_every` preference: 2, 4
  or 8), and at each entry after a rest; nowhere else.
  Bars inside a multi-measure rest have none. Missing → warning, others
  shown → info; `number_measures` fixes both.
- **Bar numbers within the section (rhythm section parts):** these parts
  are sparse, so every repeated bar (measure repeat or slashes) has its
  number within the section above it, restarting at 1 at each section.
  The number is always just above the staff (or above a note or stem that
  sticks out there) and under the chord symbols, even when the score's style
  puts staff texts below, and centered horizontally on the repeat sign or the
  slashes (not at the barline or over the first beat).
  A repeated bar that also has markings (hits, text, dynamics, chord
  symbols) is still numbered. Fully written-out bars are counted but not
  numbered. In a 2- or 4-bar repeat each bar has its number, centered in
  that bar. Missing, wrong or off-center numbers, or numbers below the
  staff → warning;
  `number_section_bars` writes them.
- **Piano on one staff:** a piano part (`one_staff_piano`) shows the treble staff alone, and the bass
  staff only on lines where the left hand is written. Slashes that are the same in
  both staves stay in the treble; those of the bass staff become rests, in the main score
  too. Notes never move to the other staff. The main score keeps both staves. An
  empty bass staff, or doubled slashes → warning; `piano_staves` fixes them. An empty bass
  staff kept by a text or another mark → info.

One more check runs before export, and only reports (I correct by hand):

- **Chord symbols agree:** wherever chord symbols are visible (main score
  and every part), they must be identical: same chords, same positions,
  same way of writing them ("D-7" vs "Dm7" is a difference). Compared in
  concert pitch, so transposing parts are not false alarms. A staff is
  compared only in the sections where it shows chord symbols (e.g. a
  soloist's chorus); a symbol missing inside such a section is a
  difference, except over rests where the rule above hides it.
  Each difference → warning with the bar, the beat and what
  each staff or part shows. Never fixed automatically.

## Validator (pure Python, no MuseScore needed)

Return a list of issues, each with severity (`error` / `warning`), slice
position, voice(s) involved and a one-line explanation. Checks:

- **Range:** per-instrument practical and extreme ranges in concert pitch,
  stored in `config/ranges.yaml`, editable by me. Seed with standard values for
  trumpet, trombone, bass trombone, alto, tenor, baritone sax and mark them
  "verify".
- **Low-interval limits:** interval between adjacent voices vs. the lowest
  acceptable pitch for that interval, stored in `config/low_interval_limits.yaml`.
  Seed with the commonly cited table (minor 2nd ≈ E3, major 2nd ≈ Eb3,
  minor 3rd ≈ C3, major 3rd ≈ Bb2, perfect 4th ≈ A2, tritone ≈ B2,
  perfect 5th ≈ Bb1, 6ths and 7ths ≈ F2) and mark it **"verify against my
  textbook"** — I will correct it.
- **Voice crossing** between adjacent voices (warning, since sometimes intended).
- **Spacing:** gap larger than an octave between adjacent upper voices
  (warning, outside spread voicings).
- **Avoid notes vs. the chord symbol:** e.g. natural 11 against a major or
  dominant chord, b9 directly above the root, a sounding note a minor 9th above
  another chord tone in the voicing.
- **Doubling:** unintended doubled tones in a 4-voice texture (warning), with an
  exception for an intentional octave-doubled lead in 5-way writing.
- **Voice leading:** leaps larger than a configurable size in inner voices
  (warning).

The validator must be fully unit-tested with hand-written examples, including
known-good textbook voicings that must produce zero errors.

## Arranging-rules reference (runtime)

Create `docs/arranging-rules.md` and expose it as an **MCP resource** (and/or
MCP prompt) so the model reads it before harmonizing. Contents:
- workflow: read passage + chords → choose technique per slice → build
  voicings → call `validate_voicings` → fix errors → write → report choices;
- technique definitions: four-way close, drop 2, drop 3, drop 2&4, spreads,
  5-way with doubled lead, constant structures, clusters;
- non-chord-tone melody handling: chromatic, diatonic, dominant and parallel
  approach;
- tension substitution: 9 for 1, 13 for 5, 11 for 3 on minor chords;
- when to prefer close vs. drop voicings (register, instrumentation, tempo);
- output convention: after writing, summarize each slice as
  `m.1 beat 1: Dm9 drop 2 — F5 / C5 / A4 / E4` so I can audit it.

Keep it concise and editable — I will refine it over time.

## Milestones

Work through these in order. Stop after each one, tell me what to test by
hand in MuseScore, and wait for my confirmation.

- **M0 — Spike:** minimal QML plugin on 4.6.x that opens the WebSocket server
  and answers `ping`; minimal Python MCP server that calls it. Include install
  instructions for my OS (plugin folder path, enabling it in the plugin
  manager, MCP config for Claude Desktop and for Claude Code).
- **M1 — Read:** `get_score_info`, `get_selection`, `read_passage` including
  chord symbols and transposing instruments.
- **M2 — Write:** `write_passage` with single-step undo, chords (several notes
  per voice), rests, ties via MuseScore's tie command, read-back verification.
- **M3 — Validator:** all checks above + unit tests + config files.
- **M4 — Rules resource:** `docs/arranging-rules.md` exposed via MCP.
- **M5 — End-to-end test:** a 4-bar test score (lead trumpet melody + 3 empty
  trumpet staves, chord symbols over a ii–V–I–VI), harmonized in drop 2 through
  the full pipeline. Include the test score file in `tests/fixtures/`.
- **M6 — Chord symbols and dynamics (done 2026-10-30, see D14):**
  `write_chord_symbols`, `write_dynamics` (with hairpins), dynamics in
  `read_passage`. Verify every Plugin API call first (creating Harmony,
  Dynamic and Hairpin elements, their placement, chord-symbol text on
  transposing staves, removal). Manual checks in `TESTING.md`: a chord
  symbol written on a Bb trumpet staff shows correctly with Concert Pitch
  on and off; "trumpets 2–4 *p*" is one Ctrl+Z; written dynamics change
  playback velocity; replace mode removes only what is in the range.
- **M7 — Articulations follow the lead (done 2026-10-30, see D15):**
  `read_passage` reports articulations per event (staccato, staccatissimo,
  tenuto, accent, marcato, plus fermata), `write_passage` accepts them per
  event, so harmony voices can take the lead's articulations in the same
  undo step as their notes. Verify the 4.6 API first (reading
  `Chord.articulations` and the symbol of each; first look: `Cursor.add`
  and `Chord.add` both go through `Chord::addInternal` →
  `undoAddElement`, so undoable — confirm live).
- **M8 — Jazz articulations: falls, doits, plops, scoops (done
  2026-12-04, see D16):** same contract as M7. They go in the event's
  `articulations` list next to accents: `fall`, `doit`, `plop`, `scoop`
  (curved, the jazz standard), `slide out down`, `slide out up`, `slide in
  above`, `slide in below` (straight), each straight one also as
  `... (rough)` (wavy). At most one before the note (plop, scoop, slide
  in) and one after it (fall, doit, slide out). Harmony voices take the
  lead's on shared attacks.
- **M9 — Add measures (done 2026-12-06, see D17):** `add_measures`
  appends empty measures at the end of the score, one undo step, read
  back. Inserting in the middle of the score is out of scope (the 4.6
  Plugin API has no insert call).
- **M10 — Apply a tune structure (done 2026-12-06, see D19):** `apply_structure` fits the
  bar count to the sections, puts double barlines at section ends and a
  final barline at the end, writes rehearsal marks (given names or A, B,
  C...), one undo step, read back. Repeats and voltas stay manual.

Roadmap requested 2026-12-06 (D20, D21). Same rule: stop
after each, manual checks in `TESTING.md`, wait for confirmation.

- **M11 — Write a section at once (done 2026-12-06, live on 4.7.7):**
  `write_section` (tool 14).
- **M12 — Tuplets (done 2026-12-06, see D25; go-ahead 2026-12-08, the
  4.6.5/Windows hand checks not reported):** write triplets and other
  tuplets (tool 15).
- **M13 — Copy and double (done 2026-12-08, see D26; go-ahead 2026-12-10,
  the hand checks not reported):** `copy_passage` (tool 16).
- **M14 — Slurs (done 2026-12-10, see D28, confirmed):** read
  and write (tool 17).
- **M15 — Staff and technique text (done 2026-12-10, see D29, confirmed):**
  `write_text` (tool 18).
- **M16 — Repeats, voltas, jumps (done 2026-12-10, see D31, all tests
  confirmed)** in `apply_structure` (tool 19).
- **M17 — Insert bars mid-score (done 2026-12-10, see D32, all tests
  confirmed):** `insert_measures` (tool 20).
- **M18 — Part layout, read and check (built 2026-12-10, to confirm):**
  `get_part_layout` + checker (breaks, rests, section bar numbers, chord
  symbols, export verdict), `hide_chords_on_rests` and `regroup_rests`
  (tools 34 and 32), skill prepare-for-individual-export.
- **M19 — Part layout, fix (built 2026-12-10, to confirm):**
  `match_section_pages` (tool 47), `align_sections` (tool 46), `write_fills` (tool 43), `use_common_time` (tool 42), `unify_notation` (tool 41), `use_fonts` (tool 40), `title_sections` (tool 38), `remove_repeated_texts` (tool 39), `hide_texts_on_rests` (tool 37), `texts_below_staff` (tool 36), `number_measures` (tool 35),
  `number_section_bars` (tool 33), `apply_part_layout` (tool 22, manual and
  auto), all in the skill prepare-for-individual-export.
- **M20 — Validator across sections (built 2026-12-10, see D34; waiting for
  confirmation)** (tool 23).
- **M21 — Rhythm alignment check** (tool 24).
- **M22 — Instrument mapping (built 2026-12-10, see D38, to confirm)** (tool 25). The "verify" checklist is no longer
  needed: values confirmed 2026-12-10.
- **M23 — Score overview (built 2026-12-10, see D37, to confirm)** (tool 26).
- **M24 — Audit log** (tool 27).
- **M25 — Render a passage to PNG** (tool 28).
- **M26 — CI:** GitHub Actions running `pytest` on every push (private
  repo; no MuseScore in CI).
- **M27 — MIDI import** (tool 29).
- **M28 — Ensemble hits analysis** for the drum part (tool 30, D22).
- **M29 — Write the drum/percussion part** (tool 31, D22).

Added 2026-12-10 (D35):

- **M30 — Proofread the score (built 2026-12-10, see D39, to confirm)**
  (tools 44 and 48).
- **M31 — Section hits in the piano, guitar and bass parts** (tool 45),
  after M28–M29. In M28, hits of the brass section alone count as key hits,
  not only those of the whole band; for drums too, the markings are
  proposed before they are written.
- **M32 — Falls, doits, plops, scoops on 4.7 (built 2026-12-10, see D36, to
  confirm):** `write_passage`, `write_section` and `copy_passage` write them,
  with or without linked parts, in the same undo step. If MuseScore doesn't
  accept them, everything else is written and they go to `add_by_hand`.

- **M33 — Conductor's score (built 2026-12-10, see D40, to confirm):**
  `prepare_conductor` (tool 49), last step of the skill
  prepare-for-individual-export.
- **M34 — Piano on one staff (built 2026-12-10, see D41, to confirm):**
  `piano_staves` (tool 50), a step of the skill before the breaks.
- **M35 — Written keys of transposing parts (built 2026-12-10, see D42, to confirm):**
  `simplify_keys` (tool 51), a step of the skill after `unify_notation`, and its check in
  `get_part_layout`.
- **M36 — Mutes announced (built 2026-12-10, see D43, to confirm):** `announce_mutes` (tool 52),
  a step of the skill after `unify_notation`, and its check in `get_part_layout`.
- **M37 — Where chord symbols are shown (built 2026-12-10, see D44, to confirm):** `place_chord_symbols`
  (tool 53), its rule in `get_part_layout`, its step in the export skill. Plugin 0.34.0.
- **M38 — Setup and personal preferences (built 2026-12-11, see D48, to confirm):**
  `get_preferences`, `set_preferences` (tools 54, 55), the `setup` skill, and the export
  skill pointing to it when nothing is set. No plugin change.
- **M39 — Confirm the export style on first use (built 2026-12-11, see D49, to confirm):**
  the first run of the export skill shows the style in effect for the parts and the
  conductor's score (`get_preferences` → `guidelines`), asks to keep or change it, and
  records the answer (`export_style_confirmed`, and any changed setting) in the
  preferences file; later runs use it without asking. New settings: conductor's bars per
  page, measure-number interval, steps to skip. No plugin change.

## Testing

- Python: `pytest` for pitch/TPC conversion, chord-symbol parsing, the
  validator, and the WebSocket protocol (against a mock server).
- Plugin: a manual test checklist in `TESTING.md` — the plugin can't be tested
  headless, so make each check quick for me to run.
- Log every WebSocket message in debug mode; document how to start MuseScore
  from a terminal to see plugin console output.

## Deliverables

```
plugin/musescore-bridge.qml
server/                # Python MCP server (pyproject.toml, uv or venv)
server/validator/
config/ranges.yaml
config/low_interval_limits.yaml
docs/arranging-rules.md
tests/
README.md              # overview (landing page)
docs/getting-started.md  # install + first use
TESTING.md
```
