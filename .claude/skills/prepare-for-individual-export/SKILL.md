---
name: prepare-for-individual-export
description: Prepare the score open in MuseScore for exporting the individual parts. Writes the slashes and chord symbols of fills in wind parts, hides chord symbols over rests, regroups rests, titles the sections, removes repeated texts, writes texts, mutes and chord symbols the same way everywhere, announces mutes on the rests before them ("To cup"), gives transposing instruments the key with the fewest sharps or flats and readable enharmonics, sets the fonts, puts texts below the staff, shows measure numbers in every part, numbers the repeated bars of the rhythm section parts, puts piano parts on one treble staff where the left hand has nothing written, sets line and page breaks in every part, gives the parts of a section similar pages, puts the section letters of a line at the same height, lays out the conductor's score (landscape, two-sided, title on page 1), checks chord symbols, time signatures and page turns, then says whether the parts can be exported. Use when the user says "prepare for individual export", "prepare the parts", "check the parts before export", "can I export the parts?", "prepare the conductor" or wants to export or print individual parts or the conductor's score.
---

# Prepare for individual export

Uses the musescore-bridge tools. The rules and their order are in SPECS.md,
"Part layout checker"; thresholds in config/layout.yaml. Don't re-judge the
rules here: the tools apply them.

## Steps

1. `ping`, `get_preferences()`, then `get_part_layout()`.
   - **First run** (`export_style_confirmed` false): show the style in effect,
     `guidelines.parts` under "Individual parts" and `guidelines.conductor`
     under "Conductor's score", one bullet each, then ask one question: keep
     this style, or change it. To change, ask in one round which settings,
     each with its current value first and marked "(current)", and the
     descriptions from `choices`: `fonts`, `chord_style`,
     `measure_numbers_every`, `steps_off` (several may be chosen; none runs
     them all), `conductor_paper`, `conductor_bars_per_page`,
     `conductor_chords`. Call `set_preferences(...)` with what changed and
     `export_style_confirmed=true` in the same call (with nothing changed,
     just `export_style_confirmed=true`), say where it is stored (`file`),
     and go on with the new style.
   - **Later runs**: one line, "Using your saved style (`file`); /setup
     changes it.", and go on without asking.
   - **Steps switched off** (`steps_off`): skip those rewrites below; the
     checker no longer asks for them. Name them once in the report.
   - A `note` saying it was read from a part's tab: ask the user to click the
     main score's tab (rewrites 1 to 10, 15, 18 and 19 change the main score). Stop.
     The other rewrites work from any tab.
   - A `note` saying there are no parts yet: ask the user to open Parts >
     Open all, then go back to the main score's tab. Stop.
2. Rewrites, in this order: each changes how much room the next one has.
   Invoking this skill is the go-ahead for all of them; don't ask again.
   1. `write_fills()` (main score: "fill" in a wind part is a short
      improvisation, so its chord symbols are shown and its empty beats get
      slashes; "fill" to the end of the bar, "fills" to the next note or
      the end of the section)
   2. `hide_chords_on_rests()` (main score)
   3. `regroup_rests()` (main score)
   4. `title_sections()` (main score: a boxed letter on each section's first
      barline, its title beside it; names found in the boxes become titles)
   5. `remove_repeated_texts()` (main score: "Swing, congas" beside "Swing, laid
      back" becomes "congas")
   6. `unify_notation()` (main score: capitals and mute names in texts, C-7, C07,
      Co7 and C^ for minor, half-diminished, diminished and major seventh chords, b9, #9, #11 and b13 in
      parentheses, G7sus4(b9) not stacked, "+" and "o" stacked on a
      note joined as "+/o" or "o/+" (`mute_signs="+/o"` only if the user says all are meant that way); "Saxophone" becomes "Sax." in the
      names at the top of the parts)
   7. `announce_mutes()` (main score: brass players get "To cup", "To Harmon"... on the
      first rest after their last notes without that mute). `no_rest` and `to_check` are for
      the user to correct: report them, they don't block
   8. `simplify_keys()` (main score's tab; the concert score doesn't change. Parts of
      transposing instruments: no double sharps or flats, and E7 with A B C, not Fb7 with
      Bbb Cb Dbb, where the written key is an enharmonic one. Always after `unify_notation`,
      which rewrites the chord symbols of the parts). `keys`: a part still has 7 sharps
      or flats. Give the user `keys_fix`, count it as blocking, and go on
   9. `place_chord_symbols()` (main score's tab: the conductor's score shows chord symbols on the piano
      and the lead sax only, wind parts only over slashes: solos and fills. Always after
      `unify_notation` and `simplify_keys`). `no_chord_at_start` is for the user: report it, it
      doesn't block
   10. `use_fonts()` (main score and parts: the fonts of config/layout.yaml,
      Petaluma by default; takes 20 s or so). `font_missing`: the user
      installs it (README.md, "Fonts") and restarts MuseScore; count it as
      blocking, and go on
   11. `hide_texts_on_rests()` (every part: system texts like "to Latin" over
      its rests are hidden, except on the first bar of a section, and the
      rests regroup)
   12. `texts_below_staff()` (every part: style, mutes and other texts below the
      staff; section titles stay on top. In the drum kit only system texts like
      "Latin" move: a staff text above it may point at a line, like "cowbell")
   13. `number_measures()` (every part: section starts, every 4 bars, entries)
   14. `number_section_bars()` (rhythm section parts: repeated and slash bars
      numbered just ABOVE the staff, under the chord symbols, centered on the
      sign or the slashes)
   15. `piano_staves()` (main score's tab: piano parts show the treble staff alone, and the
      bass staff only on lines where the left hand is written. The same slashes in both
      staves become rests in the bass staff, in the score too). `by_hand`: give the
      user its instructions, count it as blocking, and go on
   16. `get_part_layout()`, then `apply_part_layout(part)` for each part that
      has `proposed` breaks, with the defaults ("auto", "keep"). Parts
      without `proposed` are fine as they are. The tool lays parts out for
      single-sided printing with two pages on the stand (sheets change after
      pages 2, 4...): as few pages as possible, none nearly empty, 8 light
      bars (slashes, repeats) to a line, a second ending on its own line.
   17. `match_section_pages()` (saxes, trumpets, trombones: the same pages and
      lines in a section where it works; one undo per part, `undos`). It
      replaces the breaks of the parts it changes: name them in the report.
      `different` is not a fault
   18. `align_sections()` (score and parts, main score's tab: the section
      letters of a line at the same height; rests under long titles are
      widened). For each title in `too_long`:
      - only one or two parts: first put fewer sections on that line with
        `apply_part_layout(part, breaks, mode="replace")`, giving ALL the line
        and page ends of the part, without one more page. A rest that
        ends a page before a solo is good;
      - else shorten it with `title_sections`, no more than needed, the same way
        in titles that go together: "Chorus piano / trombone", "Chorus piano /
        tb", "Chorus Pn / Tb", "Chor. P/Tb".
      Then `align_sections()` again. Report the shortened titles.
   19. `prepare_conductor()` (A3; `paper="A4"` only if the user asked for A4. Main score only: landscape, two-sided, title
      alone on page 1, one system per page, turns at section ends, every bar numbered
      above the top staff and the piano; texts dragged by hand get their normal distance
      from the staff, `dragged_texts_reset`). Always last. It replaces the
      breaks of the main score. `parts_relaid`: those parts' texts moved with the
      reset; `apply_part_layout(part)` for each (one undo each), then
      `align_sections()`. Asked for the conductor alone: run 1 to 10, 15, 18 and 19
   Each call that changes something is one undo step (`match_section_pages`: one per part): count them. If one
   returns `verified: false`, call `undo` once, say what failed, count it as
   blocking, and go on to the next. Don't retry with other tools.
3. `get_part_layout()` again. Everything reported comes from this reading.
4. Report (below). Change nothing else:
   - chord symbols that differ are for the user to correct, and so are time
     signatures that don't match the tempo or the bars;
   - `suggestions` (C for 4/4, a barred C for 2/2): end the report by asking
     whether to change them. Only on a yes, `use_common_time()` from the main
     score's tab (one more undo), then `prepare_conductor()` and step 3 again: the width changes. On a
     no, don't ask again in this conversation;
   - when a part still has break problems and had breaks before this run,
     those breaks were kept and may be the cause. Offer
     `apply_part_layout(part, mode="replace")`, say that it removes the
     breaks made by hand in that part, and wait for the answer.
5. When the user says the corrections are made, start again from step 1. If
   notes or bars changed since the last run, the breaks written then are kept
   like any other: offer "replace" for the parts that got worse.

Never export, save or print anything.

## Report

First line, from `export.ready` of the last reading and the blocking failures
of step 2, nothing else:
- **Ready: the individual parts can be exported.**
- **Not ready: N points to fix before exporting.**

Then, leaving out what is empty:
- **To fix**, by part, in the order of the rules: the bars and the problem.
  Parts with the same problem go on one line. A text drawn across the staff lines
  (`texts_on_staff`, in a part or in the conductor's score) is always here, with its
  bars and words: the user moves it.
- **Chord symbols that differ**: bar, beat, what each staff or part shows.
- **Changed in the score**: fills, each with its instrument and bars, so that the
  user can correct a length (`undo` back to it, then `write_fills(lengths=...)`,
  then the following steps again); chord symbols hidden and rests rewritten, by
  instrument and bars; new letters and titles (point out a title that holds a
  style, like "Latin - Chorus congas"); repeated texts, before and after; chord symbols hidden in the conductor's score, by instrument; mutes announced, by instrument: the text, its bar and the bar of the entry; notation, one line per kind with a few examples; fonts; slashes of the piano's bass staff turned into rests.
- **Changed in the parts**: chord symbols hidden over written notes, by part and bars; enharmonics, by instrument and bars, with the written notes or chord symbols before and after; system texts hidden over rests; texts moved below the staff; measure numbers; repeated bars numbered; parts with new breaks and their
  number of pages; sections whose parts turn at the same bar, and who differs.
- **Conductor**: pages, paper, `staff_space` (in A4 below 0.9 mm, say that A3 would be easier
  to read), `turns_inside_a_section`, `numbers_hidden_by_hand`, `dragged_texts_reset` (bar,
  instrument, text: a drag the user meant can be done again) and `parts_relaid`. To print:
  two-sided, flipped on the short edge, page 1 included.
- How many undos take it all back, from the main score's tab.
- **Worth a look** (doesn't block): sheet changes (`page_turn`) without a rest, by part; mutes with `no_rest` to put them in, and `to_check` (a "To ..." that names another mute or comes too early);
  `typed_by_hand_and_wrong`, `missed` (a style text hidden over a rest that nothing replaces before the next entry), `hidden_over_music`, `left_alone`,
  `still_visible_in_parts`, `still_shown` (an empty bass staff kept by a text or a mark); `no_chord_at_start` (a solo whose first slash has no chord symbol); then other `info` findings in a few words.

Not checked, so say it in one line when ready: collisions between symbols,
text size, and anything else only visible on the page.
